"""Prevent retained kind auto-restart and verify the final disposable resource state."""

import json
import subprocess
from pathlib import Path

NODE = "workflo-m1-local-control-plane"
EXPECTED = "d9d6588c2679ef040b721fc00099d0ce99d9c19e292f7a392ad9f2eb721dfba4"


def run(*args, check=True):
    return subprocess.run(args, check=check, capture_output=True, timeout=120)


def main():
    before = json.loads(run("docker", "inspect", NODE).stdout)[0]
    assert before["Id"] == EXPECTED
    absence = run(
        "docker",
        "exec",
        NODE,
        "kubectl",
        "--kubeconfig=/etc/kubernetes/admin.conf",
        "get",
        "namespace",
        "workflo-m1-demo",
        check=False,
    )
    assert absence.returncode != 0 and b"NotFound" in absence.stderr
    run("docker", "update", "--restart=no", NODE)
    run("docker", "stop", NODE)
    states = {}
    for name in [
        NODE,
        "workflo-customer-vault",
        "workflo-postgres-repair905",
        "workflo-enterprise-postgres",
    ]:
        info = json.loads(run("docker", "inspect", name).stdout)[0]
        assert (
            not info["State"]["Running"]
            and info["HostConfig"]["RestartPolicy"]["Name"] == "no"
        )
        states[name] = {"running": False, "restart_policy": "no", "id": info["Id"]}
    assert not Path("/etc/sudoers.d/workflo-m1-qa").exists()
    assert not Path(
        "/var/lib/workflo-m1-rehearsal/customer-signer/private/signer-token"
    ).exists()
    output = Path(
        "/mnt/c/Users/21330/OneDrive/Documents/Workflo/org-workflo/docs/deployment-assurance/evidence/customer-repair905/final-state.json"
    )
    output.write_text(
        json.dumps(
            {
                "node_identity_preserved": True,
                "namespace_absent_on_recheck": True,
                "observed_reactivation": {
                    "node_running": before["State"]["Running"],
                    "restart_policy": before["HostConfig"]["RestartPolicy"],
                },
                "final_containers": states,
                "qa_sudo_rule_absent": True,
                "signer_token_file_absent": True,
            },
            indent=2,
        )
    )
    print(
        "Namespace remains absent. All four retained containers stopped with restart=no; node identity preserved."
    )


if __name__ == "__main__":
    main()
