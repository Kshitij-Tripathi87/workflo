#!/usr/bin/env python3
"""Run host B's continuous standby graph worker for a bounded qualification window."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "workflo-schema" / "src"))

from workflo_worker_host.agent_graph import consume


def machine_fingerprint() -> str:
    for path in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
        try:
            raw = path.read_text(encoding="ascii").strip()
        except OSError:
            continue
        if re.fullmatch(r"[0-9a-fA-F]{32}", raw):
            return hashlib.sha256(b"workflo-two-host-v1:" + raw.lower().encode()).hexdigest()
    raise RuntimeError("Linux machine-id is unavailable; host identity cannot be qualified")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def main_async(seconds: int) -> dict:
    env = dict(os.environ)
    actual_host = machine_fingerprint()
    configured_host = env.get("WORKFLO_HOST_ID", "").strip()
    primary_host = env.get("WORKFLO_PRIMARY_HOST_ID", "").strip()
    runner_id = env.get("WORKFLO_RUNNER_ID", "").strip().lower()
    primary_runner = env.get("WORKFLO_PRIMARY_RUNNER_ID", "").strip().lower()
    commit_sha = env.get("WORKFLO_QUALIFICATION_CHECKOUT_SHA", "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", commit_sha) or commit_sha == "0" * 40:
        raise RuntimeError("WORKFLO_QUALIFICATION_CHECKOUT_SHA must be a full non-zero Git SHA")
    if not configured_host or actual_host != configured_host:
        raise RuntimeError("WORKFLO_HOST_ID does not match this standby host's machine-id fingerprint")
    if not primary_host or primary_host == actual_host:
        raise RuntimeError("Primary and standby machine fingerprints must differ")
    if not runner_id or not primary_runner or runner_id == primary_runner:
        raise RuntimeError("Primary and standby runner IDs must differ")
    from uuid import UUID
    UUID(runner_id)
    UUID(primary_runner)
    started = now()
    started_monotonic = time.monotonic()
    try:
        await asyncio.wait_for(consume(None, env, continuous=True), timeout=seconds)
    except asyncio.TimeoutError:
        pass
    measured_duration_seconds = int(time.monotonic() - started_monotonic)
    return {
        "schema_version": "workflo.two-host-standby-window.v1",
        "standby_worker_window": "completed",
        "commit_sha": commit_sha,
        "started_at": started,
        "completed_at": now(),
        "duration_seconds": seconds,
        "measured_duration_seconds": measured_duration_seconds,
        "standby_host_id": actual_host,
        "standby_runner_name": env.get("WORKFLO_ACTION_RUNNER_NAME", ""),
        "standby_runner_id": runner_id,
        "primary_host_id": primary_host,
        "primary_runner_id": primary_runner,
        "machine_hostname": platform.node(),
        "worker_mode": "continuous graph watch",
        "qualification_boundary": (
            "The local machine-id hash detects an OS machine identity. "
            "Operators must bind the host-A and host-B labels to separate physical machines."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Bounded standby worker window for physical failover qualification")
    parser.add_argument("--seconds", type=int, default=420)
    parser.add_argument("--output", type=Path, default=Path("standby-host-report.json"))
    args = parser.parse_args()
    if not 300 <= args.seconds <= 600:
        parser.error("--seconds must be between 300 and 600")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = asyncio.run(main_async(args.seconds))
    except Exception as exc:
        report = {
            "schema_version": "workflo.two-host-standby-window.v1",
            "standby_worker_window": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "completed_at": now(),
        }
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, sort_keys=True), file=sys.stderr)
        return 1
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
