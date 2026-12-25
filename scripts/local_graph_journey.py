"""Loopback-only synthetic enrollment and continuous worker acceptance."""

import hashlib
import json
import os
import ssl
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from local_workflo import STATE
from playwright.sync_api import expect


def exercise(page, owner, org, record, cert, query, request):
    api = "https://127.0.0.1:8247"
    policy = record["policy"]
    key = Ed25519PrivateKey.generate()
    transport = httpx.HTTPTransport(
        local_address="127.0.0.3", verify=ssl.create_default_context(cafile=str(cert))
    )
    with httpx.Client(transport=transport, trust_env=False) as client:
        login = client.post(
            api + "/v1/auth/login", data={k: owner[k] for k in ("email", "password")}
        )
        login.raise_for_status()

        def enroll(key):
            register = client.post(
                api + "/v2/runners/registrations" + query,
                headers={
                    "Authorization": "Bearer " + login.json()["access_token"],
                    "Idempotency-Key": str(uuid4()),
                },
                json={
                    "schema_version": "2",
                    "pool": policy["pool"],
                    "capacity": 1,
                    "host_key": Ed25519PrivateKey.generate()
                    .public_key()
                    .public_bytes_raw()
                    .hex(),
                },
            )
            register.raise_for_status()
            rid = register.json()["runner_id"]
            client.post(
                api + "/v2/runners/enroll",
                params={"project": record["project_id"]},
                json={
                    "schema_version": "2",
                    "token": register.json()["token"],
                    "image": policy["image"],
                    "profile": policy["profile"],
                    "public_key": key.public_key().public_bytes_raw().hex(),
                },
            ).raise_for_status()
            return rid

        primary = enroll(Ed25519PrivateKey.generate())
        rid = enroll(key)
    local = json.loads((STATE / "local-assignment.json").read_text())
    pub = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(local["key"])).public_key()
    with TemporaryDirectory() as root:
        private = Path(root) / "runner.key"
        private.write_text(key.private_bytes_raw().hex())
        private.chmod(0o600)
        staging = Path(root) / "inputs"
        staging.mkdir()
        data = b'{"name":"demo"}'
        digest = hashlib.sha256(data).hexdigest()
        (staging / digest).write_bytes(data)
        env = {
            "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
            "WORKFLO_CONTROL_ORIGIN": api,
            "WORKFLO_CONTROL_CA_FILE": str(cert),
            "WORKFLO_ORG_ID": org,
            "WORKFLO_PROJECT_ID": record["project_id"],
            "WORKFLO_POLICY_DIGEST": record["policy_digest"],
            "WORKFLO_RUNNER_ID": rid,
            "WORKFLO_RUNNER_KEY_FILE": str(private),
            "WORKFLO_GRAPH_INPUT_DIR": str(staging),
            "WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON": json.dumps(
                {local["id"]: pub.public_bytes_raw().hex()}
            ),
        }
        worker = subprocess.Popen(
            [sys.executable, "-m", "workflo_worker_host.agent_graph", "--watch"],
            env=env,
            stdout=subprocess.DEVNULL,
        )
        try:
            page.get_by_label("Primary runner UUID").fill(primary)
            page.get_by_label("Standby runner UUID").fill(rid)
            page.get_by_label("Staged JSON digest").fill("sha256:" + digest)
            page.get_by_role("button", name="Schedule graph").click()
            expect(page.get_by_text("Graph completed", exact=True)).to_be_visible(
                timeout=95000
            )
            assert worker.poll() is None
            page.set_viewport_size({"width": 390, "height": 850})
            page.locator("summary", has_text="manifest · completed").click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width": 1280, "height": 900})
            path = "/v2/runs/" + record["run_id"] + "/agent-graphs" + query
            status, graphs = request(page, {"method": "GET", "path": path})
            assert status == 200 and len(graphs["items"]) == 1
            graph = graphs["items"][0]
            assert graph["standby"] == rid and all(
                t["result"]["runner_id"] == rid for t in graph["tasks"]
            )
            assert len(graph["tasks"]) == 4 and all(
                t["result"]["consistent"] for t in graph["tasks"]
            )
            assert (
                request(page, {"method": "POST", "path": "/v2/agent-graphs/discover"})[
                    0
                ]
                == 403
            )
            print(
                "PASS web scheduled four tasks, offline primary, unattended standby joined results, mobile detail and runner-only boundary"
            )
            return graph
        finally:
            worker.terminate()
            worker.wait(timeout=10)
