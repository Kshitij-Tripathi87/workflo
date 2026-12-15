"""One-time enrollment helper for the opt-in Docker development runner.

The workspace owner/admin token is prompted interactively and is never stored.
Runner and host private keys are written once to an owner-only directory.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shlex
import ssl
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Policy

_KEY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_HEX_KEY = re.compile(r"[0-9a-f]{64}")
_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def _public_hex(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    ).hex()


def _write_private(path: Path, key: Ed25519PrivateKey) -> None:
    """Create a new owner-only file without following links or overwriting."""

    data = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    ).hex().encode("ascii") + b"\n"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)


def _write_env(path: Path, values: dict[str, str]) -> None:
    """Write a shell-sourceable environment file with no embedded secrets."""

    content = "".join(f"{key}={shlex.quote(value)}\n" for key, value in values.items())
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", closefd=False) as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)


def _origin(value: str) -> str:
    parsed = urlsplit(value)
    try:
        parsed.port
    except ValueError:
        raise ValueError("Control origin has an invalid port") from None
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Control origin must be a credential-free HTTPS origin")
    return value.rstrip("/")


def _directory(path: Path, label: str, *, create: bool) -> Path:
    if not path.is_absolute():
        raise ValueError(f"{label} must be an absolute path")
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.mkdir(mode=0o700)
    if path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path:
        raise ValueError(f"{label} must be a real directory without symlinked parents")
    if os.name == "posix":
        stat = path.stat()
        if stat.st_uid != os.getuid():
            raise ValueError(f"{label} must be owned by the current user")
        if label == "state directory" and stat.st_mode & 0o077:
            raise ValueError("state directory permissions must be owner-only (0700)")
    return path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Enroll one development-only Docker runner for a pinned Workflo project policy."
    )
    parser.add_argument("--origin", required=True, help="Control-plane HTTPS origin")
    parser.add_argument("--org", required=True, help="Organization UUID")
    parser.add_argument("--project", required=True, help="Project UUID")
    parser.add_argument("--state-dir", required=True, type=Path, help="New private directory for runner keys and configuration")
    parser.add_argument("--checkout-root", required=True, type=Path, help="Existing local checkout for the policy repository")
    parser.add_argument("--scratch", required=True, type=Path, help="Private scratch directory outside the checkout")
    parser.add_argument("--image-ref", required=True, help="Already-present local Docker image reference")
    parser.add_argument("--assignment-key-id", required=True, help="Control-plane assignment signing key ID")
    parser.add_argument("--assignment-public-key-hex", required=True, help="Pinned Ed25519 assignment verification public key (64 lowercase hex)")
    parser.add_argument("--ca", type=Path, help="Optional CA PEM file for a private control-plane certificate")
    parser.add_argument("--capacity", type=int, default=1, choices=range(1, 9))
    return parser


def enroll(args: argparse.Namespace, token: str) -> tuple[str, Path]:
    """Enroll the runner through the existing owner-authorized v2 API."""

    try:
        import httpx
    except ImportError:
        raise RuntimeError("Install the worker host development extra: pip install -e './worker[dev-docker]'") from None

    origin = _origin(args.origin)
    org = str(UUID(args.org))
    project = str(UUID(args.project))
    if org != args.org.lower() or project != args.project.lower():
        raise ValueError("Organization and project IDs must be UUIDs")
    if not token or not token.isascii() or not token.isprintable() or any(ch.isspace() for ch in token):
        raise ValueError("A valid owner/admin access token is required")
    if not _KEY_ID.fullmatch(args.assignment_key_id):
        raise ValueError("Assignment key ID is invalid")
    if not _HEX_KEY.fullmatch(args.assignment_public_key_hex):
        raise ValueError("Assignment public key must be 32-byte lowercase hex")
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(args.assignment_public_key_hex))

    checkout = _directory(args.checkout_root, "checkout root", create=False)
    scratch = args.scratch.expanduser()
    if not scratch.is_absolute():
        raise ValueError("scratch path must be absolute")
    if scratch.resolve(strict=False) != scratch:
        raise ValueError("scratch path must not traverse symlinked parents")
    if scratch.exists() and (scratch.is_symlink() or not scratch.is_dir()):
        raise ValueError("scratch path must be a real directory")
    scratch_resolved = scratch.resolve(strict=False)
    if checkout == scratch_resolved or checkout in scratch_resolved.parents or scratch_resolved in checkout.parents:
        raise ValueError("scratch directory must be separate from the checkout")
    if not args.image_ref.strip():
        raise ValueError("a local Docker image reference is required")

    ca_file = args.ca.expanduser() if args.ca else None
    if ca_file is not None:
        if not ca_file.is_absolute() or ca_file.is_symlink() or not ca_file.is_file():
            raise ValueError("CA file must be an existing absolute regular file")

    state_dir = args.state_dir.expanduser()
    _directory(state_dir, "state directory", create=True)
    runner_key = Ed25519PrivateKey.generate()
    host_key = Ed25519PrivateKey.generate()
    if _public_hex(runner_key) == _public_hex(host_key):
        raise RuntimeError("Independent runner and host key generation unexpectedly collided")

    runner_key_file = state_dir / "runner.key"
    host_key_file = state_dir / "host.key"
    _write_private(runner_key_file, runner_key)
    _write_private(host_key_file, host_key)

    tls = ssl.create_default_context(cafile=str(ca_file) if ca_file else None)
    headers = {"Authorization": "Bearer " + token}
    timeout = httpx.Timeout(20.0, connect=10.0)
    with httpx.Client(
        base_url=origin,
        headers=headers,
        verify=tls,
        trust_env=False,
        follow_redirects=False,
        timeout=timeout,
    ) as client:
        pin_response = client.get(
            f"/v2/projects/{project}/policy",
            params={"org": org},
        )
        if not pin_response.is_success:
            raise RuntimeError(f"Could not read project policy (HTTP {pin_response.status_code})")
        try:
            pin = pin_response.json()
            policy = Policy.model_validate(pin["policy"])
            policy_digest = str(pin["digest"])
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("Control plane returned an invalid policy response") from None
        if digest_of(policy.model_dump(mode="json")) != policy_digest:
            raise RuntimeError("Control-plane policy digest does not match the policy body")
        if policy.profile != "python-pytest@1.0.0":
            raise RuntimeError("This development runner only supports python-pytest@1.0.0")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", policy.image):
            raise RuntimeError("The pinned project policy does not contain a valid image digest")
        if not _REPOSITORY.fullmatch(policy.repository):
            raise RuntimeError("The pinned project policy repository is not a valid owner/repository slug")

        registration = client.post(
            "/v2/runners/registrations",
            params={"org": org, "project": project},
            headers={"Idempotency-Key": uuid4().hex},
            json={
                "schema_version": "2",
                "pool": str(policy.pool),
                "host_key": _public_hex(host_key),
                "capacity": args.capacity,
            },
        )
        if not registration.is_success:
            raise RuntimeError(f"Runner registration failed (HTTP {registration.status_code})")
        try:
            pending = registration.json()
            runner_id = str(UUID(str(pending["runner_id"])))
            enrollment_token = pending["token"]
            if not isinstance(enrollment_token, str) or not re.fullmatch(r"[0-9a-f]{64}", enrollment_token):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("Control plane returned an invalid one-time enrollment response") from None

        enrolled = client.post(
            "/v2/runners/enroll",
            params={"project": project},
            json={
                "schema_version": "2",
                "token": enrollment_token,
                "public_key": _public_hex(runner_key),
                "image": policy.image,
                "profile": policy.profile,
            },
        )
        if not enrolled.is_success:
            raise RuntimeError(f"Runner enrollment failed (HTTP {enrolled.status_code})")
        try:
            result = enrolled.json()
            if str(UUID(str(result["runner_id"]))) != runner_id or result.get("strict_eligible") is not False:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("Control plane returned an unexpected enrollment result") from None

    env = {
        "ENVIRONMENT": "development",
        "WORKFLO_ALLOW_DEVELOPMENT_DOCKER": "1",
        "WORKFLO_CONTROL_ORIGIN": origin,
        "WORKFLO_RUNNER_ID": runner_id,
        "WORKFLO_PROJECT_ID": project,
        "WORKFLO_ORG_ID": org,
        "WORKFLO_POLICY_DIGEST": policy_digest,
        "WORKFLO_DEV_REPOSITORY": policy.repository,
        "WORKFLO_DEV_CHECKOUT_ROOT": str(checkout),
        "WORKFLO_DEV_SCRATCH": str(scratch),
        "WORKFLO_DEV_DOCKER_IMAGE_REF": args.image_ref,
        "WORKFLO_DEV_DOCKER_IMAGE_DIGEST": policy.image,
        "WORKFLO_RUNNER_KEY_FILE": str(runner_key_file),
        "WORKFLO_HOST_KEY_FILE": str(host_key_file),
        "WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON": json.dumps(
            {args.assignment_key_id: args.assignment_public_key_hex},
            separators=(",", ":"),
        ),
    }
    if ca_file is not None:
        env["WORKFLO_CONTROL_CA_FILE"] = str(ca_file)
    env_file = state_dir / "runner.env"
    _write_env(env_file, env)
    return runner_id, env_file


def main() -> int:
    parser = _parser()
    args = parser.parse_args()
    try:
        token = getpass.getpass("Workflo owner/admin access token: ")
        runner_id, env_file = enroll(args, token)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"workflo development runner enrollment: {exc}", file=sys.stderr)
        return 2
    print(f"Enrolled development-only runner: {runner_id}")
    print("Strict eligibility: false (Docker is development/CI only)")
    print(f"Private runner configuration: {env_file}")
    print(
        "Start it with: set -a; . "
        + shlex.quote(str(env_file))
        + "; set +a; workflo-dev-docker-runner"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
