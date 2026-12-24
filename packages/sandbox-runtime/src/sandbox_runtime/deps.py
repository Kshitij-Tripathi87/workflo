"""Dependency resolution modes for sealed execution."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

from sandbox_runtime.config import DepConfig, DepResult, DepMode


def resolve_dependencies(config: DepConfig) -> DepResult:
    """Use vendored material until isolated dependency preparation is available.

    Package-manager lifecycle and build scripts can execute arbitrary code.
    Consent to fetch dependencies does not authorize running repository code
    on the host. Block the three host-executing modes before reading files,
    creating a cache or spawning any installer.
    """
    if config.mode != DepMode.VENDOR_CACHE:
        if config.mode not in (DepMode.PREFLIGHT_CACHE, DepMode.FIXTURE_MIRROR, DepMode.USER_APPROVED):
            raise ValueError(f"Unknown dep mode: {config.mode}")
        raise RuntimeError(
            f"{config.mode.value} is unavailable: isolated dependency preparation "
            "is not implemented. Use a pre-vendored cache without dependency installation."
        )
    return _vendor_cache(config, _find_lockfile(config.repo_path, config.lockfile))


def _vendor_cache(config: DepConfig, lockfile: Optional[Path]) -> DepResult:
    """Use committed vendor/cache directory (no network).

    A repo with no lockfile AND no vendor/ directory has no dependencies
    to vendor — that resolves trivially (nothing to install, network
    policy none). Only a repo WITH a lockfile but WITHOUT a vendored
    cache is an error: its deps are missing for a sealed run.
    """
    lockfile_sha = _hash_file(lockfile) if lockfile else None

    vendor_dir = None
    for candidate in [config.repo_path / "vendor",
                      config.repo_path / ".vendor",
                      config.repo_path / "node_modules",
                      config.repo_path / "vendor" / "cache"]:
        if candidate.exists():
            vendor_dir = candidate
            break

    if vendor_dir is None:
        declarations = (
            "package.json", "pyproject.toml", "setup.py", "setup.cfg",
            "Pipfile", "go.mod", "Cargo.toml",
        )
        declared = any((config.repo_path / name).exists() for name in declarations)
        if lockfile is None and not declared:
            # No dependencies declared and none vendored: sealed run is
            # self-contained by definition.
            return DepResult(
                mode=DepMode.VENDOR_CACHE,
                network_policy="none",
                lockfile_sha256=None,
                cache_manifest_sha256=None,
                resolved=True,
            )
        raise RuntimeError(
            f"dependency declaration {lockfile.name if lockfile else 'present'} but no vendor/ directory — "
            "run the vendor step first or use --dependency-install"
        )

    cache_manifest = _generate_cache_manifest(vendor_dir)

    return DepResult(
        mode=DepMode.VENDOR_CACHE,
        network_policy="none",
        lockfile_sha256=lockfile_sha,
        cache_manifest_sha256=cache_manifest,
        resolved=True,
    )


def _generate_cache_manifest(cache_dir: Path) -> str:
    """SHA-256 of all cached artifacts."""
    hasher = hashlib.sha256()
    for f in sorted(cache_dir.rglob("*")):
        if f.is_file():
            hasher.update(f.read_bytes())
    return hasher.hexdigest()


def _find_lockfile(repo: Path, explicit: Optional[str]) -> Optional[Path]:
    if explicit and (repo / explicit).exists():
        return repo / explicit
    for name in ["requirements.txt", "package-lock.json", "yarn.lock", 
                 "pnpm-lock.yaml", "go.sum", "Cargo.lock"]:
        p = repo / name
        if p.exists():
            return p
    return None


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()