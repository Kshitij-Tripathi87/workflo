"""Record actual host/runner preflight; no VM guest or signing service starts."""

import json
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUTPUT = REPO / "docs/deployment-assurance/evidence/production-kvm-20261209"
PYTHON = "/srv/workflo-m1-sandbox/venv/bin/python"


def main():
    OUTPUT.mkdir(exist_ok=True)
    for user in ["root", "m1-worker"]:
        output = OUTPUT / (user + "-preflight.json")
        if output.exists():
            raise RuntimeError(
                "Existing preflight evidence retained; use a fresh record directory"
            )
        result = subprocess.run(
            [
                "runuser",
                "-u",
                user,
                "--",
                "env",
                "PYTHONPATH=" + str(REPO / "worker/src"),
                PYTHON,
                str(REPO / "scripts/linux/kvm_host_preflight.py"),
            ],
            capture_output=True,
            check=False,
            timeout=60,
        )
        body = json.loads(result.stdout)
        if (
            result.returncode != 2
            or body["production_qualified"]
            or body["gate_b"] != "NOT_RUN"
        ):
            raise RuntimeError("Unexpected production acceptance on this WSL host")
        output.write_text(
            json.dumps(
                {"exit_code": result.returncode, "identity": user, "report": body},
                indent=2,
            )
            + "\n"
        )
        print(
            user
            + ": actual preflight BLOCKED; KVM usable="
            + str(body["capabilities"]["kvm_available"])
        )


if __name__ == "__main__":
    main()
