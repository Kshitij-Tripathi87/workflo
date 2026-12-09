"""Read-only KVM prerequisite facts; this command never qualifies Gate B.

Run through the prepared worker Python environment as the intended service user.
Exit 2 means blocked prerequisites; exit 0 only means prerequisites were observed.
No guest starts, firewall/cgroup changes, key reads, or cloud API calls occur.
"""

import argparse
import hashlib
import inspect
import json
import os
import platform
import shutil
from dataclasses import asdict
from pathlib import Path

from workflo_worker_host.admission import probe_capabilities


def binary_pin(path, expected):
    if not path or not expected:
        return {
            "verified": False,
            "reason": "independently approved binary digest not supplied",
        }
    candidate = Path(path)
    if not candidate.is_absolute() or not candidate.is_file() or candidate.is_symlink():
        return {"verified": False, "reason": "expected absolute regular binary path"}
    digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
    return {"verified": digest == expected, "sha256": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--firecracker-sha256")
    parser.add_argument("--jailer-sha256")
    args = parser.parse_args()
    caps = probe_capabilities()
    implementation=Path(inspect.getsourcefile(probe_capabilities))
    blockers = []
    if caps.platform != "Linux" or caps.machine != "x86_64":
        blockers.append("requires dedicated Linux x86_64 host")
    if any(word in caps.kernel_release.casefold() for word in ["microsoft", "wsl"]):
        blockers.append(
            "nested WSL is excluded by the production KVM host acceptance policy"
        )
    if not caps.kvm_available:
        blockers.append(caps.kvm_unavailable_reason)
    if os.geteuid() == 0:
        blockers.append("probe must also run as the dedicated non-root runner identity")
    pins = {
        "firecracker": binary_pin(caps.firecracker_path, args.firecracker_sha256),
        "jailer": binary_pin(caps.jailer_path, args.jailer_sha256),
    }
    for name, pin in pins.items():
        if not pin["verified"]:
            blockers.append(name + " binary provenance not verified")
    controls = {
        "cgroups_v2": Path("/sys/fs/cgroup/cgroup.controllers").is_file(),
        "vhost_vsock": Path("/dev/vhost-vsock").exists(),
        "nft": shutil.which("nft") is not None,
        "ip": shutil.which("ip") is not None,
    }
    for name, present in controls.items():
        if not present:
            blockers.append("missing host prerequisite: " + name)
    # Presence of executables/control files is never enforcement evidence.
    result = {
        'admission_implementation_sha256':hashlib.sha256(implementation.read_bytes()).hexdigest(),
        "platform": platform.platform(),
        "euid": os.geteuid(),
        "capabilities": asdict(caps),
        "binary_pins": pins,
        "control_presence_only": controls,
        "blockers": blockers,
        "preflight": "BLOCKED" if blockers else "PREREQUISITES_PRESENT_UNVERIFIED",
        "gate_b": "NOT_RUN",
        "production_qualified": False,
        "not_established": [
            "approved dedicated host",
            "signed guest artifact provenance",
            "authenticated real guest boot",
            "cgroup enforcement",
            "network namespace and default-deny egress enforcement",
            "cross-VM isolation",
            "adversarial matrix",
            "independent teardown",
            "human security review",
        ],
        "cloud_resources_created": 0,
        "signing_credentials_accessed": False,
    }
    print(json.dumps(result, indent=2))
    return 2 if blockers else 0


if __name__ == "__main__":
    raise SystemExit(main())
