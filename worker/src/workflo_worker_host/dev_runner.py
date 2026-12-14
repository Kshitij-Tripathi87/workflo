"""Opt-in development runner wiring shared dispatch to the Docker pytest adapter.

This entrypoint is intentionally not a production runner. It refuses production
posture, requires explicit local Docker opt-in, reads private keys only from
owner-only files, pins the assignment signer keyring and runs one dispatch slot.
Strict production execution remains the Firecracker/KVM host path.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import ssl
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

_KEY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class DevelopmentRunnerConfig:
    """Validated local configuration. Private keys are never logged or serialized."""

    control_origin: str
    runner_id: str
    project_id: str
    org_id: str
    policy_digest: str
    repository: str
    checkout_root: Path
    scratch: Path
    worker_image_ref: str
    worker_image_digest: str
    runner_key: Ed25519PrivateKey
    host_key: Ed25519PrivateKey
    assignment_public_keys: dict[str, Ed25519PublicKey]
    ca_file: Path | None


def _required(env: dict[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is required")
    return value


def _uuid(env: dict[str, str], name: str) -> str:
    value = _required(env, name)
    try:
        canonical = str(UUID(value))
    except ValueError:
        raise ValueError(f"{name} must be a UUID") from None
    if canonical != value.lower():
        raise ValueError(f"{name} must use canonical UUID form")
    return canonical


def _absolute_path(env: dict[str, str], name: str) -> Path:
    raw = _required(env, name)
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ValueError(f"{name} must be an absolute path")
    return path


def _secure_file(
    path: Path, label: str, *, max_bytes: int = 16384, owner_only: bool = True
) -> bytes:
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"{label} must be a regular, non-symlink file")
        resolved = path.resolve(strict=True)
        if resolved != path:
            raise ValueError(f"{label} must not traverse symlinked parent paths")
        stat = path.stat()
        if stat.st_size < 1 or stat.st_size > max_bytes:
            raise ValueError(f"{label} has an invalid size")
        if os.name == "posix" and owner_only:
            if stat.st_uid != os.getuid():
                raise ValueError(f"{label} must be owned by the runner service user")
            if stat.st_mode & 0o077:
                raise ValueError(f"{label} permissions must be owner-only (0600)")
        return path.read_bytes()
    except OSError:
        raise ValueError(f"{label} cannot be read") from None


def _private_key(env: dict[str, str], name: str) -> Ed25519PrivateKey:
    path = _absolute_path(env, name)
    raw = _secure_file(path, name, max_bytes=256).strip()
    try:
        value = raw.decode("ascii")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
            raise ValueError
        return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(value))
    except (UnicodeDecodeError, ValueError):
        raise ValueError(f"{name} must contain one 32-byte Ed25519 private key in hex") from None


def _assignment_keyring(raw: str) -> dict[str, Ed25519PublicKey]:
    if len(raw.encode("utf-8")) > 16384:
        raise ValueError("WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON is too large")

    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate assignment key ID")
            result[key] = value
        return result

    try:
        values = json.loads(raw, object_pairs_hook=unique_pairs)
    except (json.JSONDecodeError, TypeError):
        raise ValueError("WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON must be a JSON object") from None
    if not isinstance(values, dict) or not values:
        raise ValueError("at least one pinned assignment verification key is required")

    keys: dict[str, Ed25519PublicKey] = {}
    for key_id, encoded in values.items():
        if not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id):
            raise ValueError("assignment key IDs must be short stable identifiers")
        if not isinstance(encoded, str) or not re.fullmatch(r"[0-9a-f]{64}", encoded):
            raise ValueError(f"assignment key {key_id!r} must be a 32-byte lowercase hex public key")
        try:
            keys[key_id] = Ed25519PublicKey.from_public_bytes(bytes.fromhex(encoded))
        except ValueError:
            raise ValueError(f"assignment key {key_id!r} is invalid") from None
    return keys


def load_config(env: dict[str, str] | None = None) -> DevelopmentRunnerConfig:
    """Load and fail-closed validate the dedicated development runner environment."""

    values = dict(os.environ if env is None else env)
    production = values.get("PRODUCTION", "").strip().lower() in {"1", "true", "yes"}
    environment = values.get("ENVIRONMENT", "development").strip().lower()
    if production or environment in {"prod", "production"}:
        raise ValueError("the Docker development runner cannot start in production")
    if values.get("WORKFLO_ALLOW_DEVELOPMENT_DOCKER", "").strip().lower() not in {
        "1",
        "true",
    }:
        raise ValueError("set WORKFLO_ALLOW_DEVELOPMENT_DOCKER=1 to explicitly enable development Docker")

    origin = _required(values, "WORKFLO_CONTROL_ORIGIN")
    parsed = urlsplit(origin)
    try:
        parsed.port
    except ValueError:
        raise ValueError("WORKFLO_CONTROL_ORIGIN has an invalid port") from None
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("WORKFLO_CONTROL_ORIGIN must be a credential-free HTTPS origin")

    policy_digest = _required(values, "WORKFLO_POLICY_DIGEST")
    image_digest = _required(values, "WORKFLO_DEV_DOCKER_IMAGE_DIGEST")
    if not _SHA256.fullmatch(policy_digest):
        raise ValueError("WORKFLO_POLICY_DIGEST must be a lowercase SHA-256 digest")
    if not _SHA256.fullmatch(image_digest):
        raise ValueError("WORKFLO_DEV_DOCKER_IMAGE_DIGEST must be a lowercase SHA-256 image ID")

    repository = _required(values, "WORKFLO_DEV_REPOSITORY")
    if not _REPOSITORY.fullmatch(repository) or ".." in repository.split("/"):
        raise ValueError("WORKFLO_DEV_REPOSITORY must be an explicit owner/repository slug")

    checkout = _absolute_path(values, "WORKFLO_DEV_CHECKOUT_ROOT")
    scratch = _absolute_path(values, "WORKFLO_DEV_SCRATCH")
    if checkout.is_symlink() or not checkout.is_dir():
        raise ValueError("WORKFLO_DEV_CHECKOUT_ROOT must be an existing real directory")
    if checkout.resolve(strict=True) != checkout:
        raise ValueError("WORKFLO_DEV_CHECKOUT_ROOT must not traverse symlinked parent paths")
    if scratch.resolve(strict=False) != scratch:
        raise ValueError("WORKFLO_DEV_SCRATCH must not traverse symlinked parent paths")
    if scratch.exists() and (scratch.is_symlink() or not scratch.is_dir()):
        raise ValueError("WORKFLO_DEV_SCRATCH must be a directory, not a symlink or file")
    scratch_parent = scratch.resolve(strict=False)
    if scratch_parent == checkout or checkout in scratch_parent.parents or scratch_parent in checkout.parents:
        raise ValueError("WORKFLO_DEV_SCRATCH must be separate from the customer checkout")
    if os.name == "posix":
        if checkout.stat().st_uid != os.getuid():
            raise ValueError("WORKFLO_DEV_CHECKOUT_ROOT must be owned by the runner service user")
        scratch.mkdir(parents=True, exist_ok=True, mode=0o700)
        scratch.chmod(0o700)
        scratch_stat = scratch.stat()
        if scratch_stat.st_uid != os.getuid() or scratch_stat.st_mode & 0o077:
            raise ValueError("WORKFLO_DEV_SCRATCH must be owner-only (0700)")

    ca_value = values.get("WORKFLO_CONTROL_CA_FILE", "").strip()
    ca_file = _absolute_path(values, "WORKFLO_CONTROL_CA_FILE") if ca_value else None
    if ca_file is not None:
        _secure_file(ca_file, "WORKFLO_CONTROL_CA_FILE", owner_only=False)

    runner_key = _private_key(values, "WORKFLO_RUNNER_KEY_FILE")
    host_key = _private_key(values, "WORKFLO_HOST_KEY_FILE")
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    runner_public = runner_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    host_public = host_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    if runner_public == host_public:
        raise ValueError("runner and host teardown keys must be different keypairs")

    image_ref = _required(values, "WORKFLO_DEV_DOCKER_IMAGE_REF")
    return DevelopmentRunnerConfig(
        control_origin=origin.rstrip("/"),
        runner_id=_uuid(values, "WORKFLO_RUNNER_ID"),
        project_id=_uuid(values, "WORKFLO_PROJECT_ID"),
        org_id=_uuid(values, "WORKFLO_ORG_ID"),
        policy_digest=policy_digest,
        repository=repository,
        checkout_root=checkout,
        scratch=scratch,
        worker_image_ref=image_ref,
        worker_image_digest=image_digest,
        runner_key=runner_key,
        host_key=host_key,
        assignment_public_keys=_assignment_keyring(
            _required(values, "WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON")
        ),
        ca_file=ca_file,
    )


async def serve(config: DevelopmentRunnerConfig) -> None:
    """Run the opt-in Docker adapter against the existing shared dispatch API."""

    try:
        import httpx
    except ImportError:
        raise RuntimeError("Install the worker host's development HTTP dependency (httpx)") from None

    from workflo_worker_host.control import ControlClient
    from workflo_worker_host.pytest_handler import DockerPytestHandler

    tls = ssl.create_default_context(cafile=str(config.ca_file) if config.ca_file else None)
    timeout = httpx.Timeout(30.0, connect=10.0)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop.set)
        except NotImplementedError:
            # Windows event loops do not expose add_signal_handler.
            signal.signal(signum, lambda *_: loop.call_soon_threadsafe(stop.set))

    async with httpx.AsyncClient(
        base_url=config.control_origin,
        verify=tls,
        trust_env=False,
        follow_redirects=False,
        timeout=timeout,
    ) as http:
        runner = ControlClient(
            http,
            config.runner_id,
            config.project_id,
            config.runner_key,
            assignment_public_keys=config.assignment_public_keys,
        )
        host = ControlClient(
            http,
            config.runner_id,
            config.project_id,
            config.host_key,
            assignment_public_keys=config.assignment_public_keys,
        )
        handler = DockerPytestHandler(
            host_control=host,
            org_id=config.org_id,
            policy_digest=config.policy_digest,
            repository_roots={config.repository: config.checkout_root},
            scratch=config.scratch,
            worker_image_ref=config.worker_image_ref,
            worker_image_digest=config.worker_image_digest,
            allow_development_docker=True,
        )
        await runner.serve(
            handler,
            stop,
            org_id=config.org_id,
            policy_digest=config.policy_digest,
        )


def main() -> int:
    """Console entry point for the explicitly development-only runner."""

    try:
        config = load_config()
        asyncio.run(serve(config))
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"workflo development runner: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
