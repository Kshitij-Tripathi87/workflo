"""Read all resilience receipts through the real API after customer publication."""

import asyncio
import hashlib
import importlib.util
import json
import os
import pwd
import signal
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path("/var/lib/workflo-m1-rehearsal")
RUN = os.environ.get('WORKFLO_RESILIENCE_RUN','resilience03')
if not RUN.isalnum() or not RUN.startswith('resilience'):
    raise ValueError('Invalid run identifier')
PRIVATE = ROOT / (RUN + "-private")
OUTPUT = Path(__file__).parent / ("evidence/customer-" + RUN)
PYTHON = "/srv/workflo-m1-sandbox/venv/bin/python"


async def main():
    os.umask(0o077)
    summary = json.loads((OUTPUT / "summary.json").read_text())
    partial_names={'repeat-1','repeat-2','repeat-3','crash-after-patch','crash-before-patch','observer-recovery','observer-cutoff'}
    if not summary["completed"] and {item['scenario'] for item in summary['scenarios']}!=partial_names:
        raise RuntimeError("Campaign incomplete; cannot qualify receipt readback")
    runtime = json.loads((PRIVATE / "runtime.json").read_text())
    code_checks = []
    source = Path("/srv/workflo-m1-sandbox/repair-source")
    for module, relative in [
        (
            "workflo_worker_host.deployment_adapter",
            "worker/src/workflo_worker_host/deployment_adapter.py",
        ),
        (
            "workflo_worker_host.deployment_observer",
            "worker/src/workflo_worker_host/deployment_observer.py",
        ),
        (
            "workflo_worker_host.deployment_qa",
            "worker/src/workflo_worker_host/deployment_qa.py",
        ),
        (
            "sandbox_isolation.deployment_receipt",
            "packages/sandbox-isolation/src/sandbox_isolation/deployment_receipt.py",
        ),
        (
            "workflo_schema.contracts.assurance",
            "packages/workflo-schema/src/workflo_schema/contracts/assurance.py",
        ),
    ]:
        installed = Path(importlib.util.find_spec(module).origin)
        if installed.read_bytes() != (source / relative).read_bytes():
            raise RuntimeError(
                "Installed runtime differs from verified frozen source: " + module
            )
        code_checks.append(
            {
                "module": module,
                "sha256": hashlib.sha256(installed.read_bytes()).hexdigest(),
                "matches_frozen_source": True,
            }
        )
    (OUTPUT / "runtime-code.json").write_text(json.dumps(code_checks, indent=2))
    publication = PRIVATE / "m1-control/receipt-api-publication"
    publication.mkdir(mode=0o700, exist_ok=False)
    uid = pwd.getpwnam("m1-control").pw_uid
    os.chown(publication, uid, uid)
    env = {
        **runtime["env"],
        "DEPLOYMENT_RECEIPT_DIR": str(publication),
        "DEPLOYMENT_RECEIPT_TRUST_PATH": str(publication / "trust.json"),
        "DEPLOYMENT_RECEIPT_PUBLIC_KEY_PATH": str(publication / "public.pem"),
    }
    await asyncio.to_thread(
        subprocess.run,
        ["docker", "start", "workflo-postgres-" + RUN],
        check=True,
        capture_output=True,
    )
    port = urlsplit(runtime["api"]).port
    report = []
    process = None
    try:
        with (PRIVATE / "receipt-api.log").open("wb") as log:
            process = await asyncio.to_thread(
                subprocess.Popen,
                [
                    "runuser",
                    "-u",
                    "m1-control",
                    "--",
                    PYTHON,
                    "-m",
                    "uvicorn",
                    "app.main:create_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--ssl-keyfile",
                    str(PRIVATE / "m1-control/api-key.pem"),
                    "--ssl-certfile",
                    str(PRIVATE / "m1-control/api.pem"),
                ],
                env=env,
                cwd="/srv/workflo-m1-sandbox/repair-source/apps/control-plane",
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        async with httpx.AsyncClient(
            base_url=runtime["api"],
            verify=str(PRIVATE / "m1-control/api.pem"),
            trust_env=False,
            timeout=20,
        ) as client:
            for attempt in range(40):
                try:
                    if (await client.get("/v1/health")).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if process.poll() is not None or attempt == 39:
                    raise RuntimeError("Receipt readback API did not become ready")
                await asyncio.sleep(0.5)
            for item in summary["scenarios"]:
                case = OUTPUT / item["scenario"]
                if item["receipt"]["issued"]:
                    for source, name in [
                        (case / "trust.json", "trust.json"),
                        (
                            OUTPUT.parent / "customer-repair905/receipt-public.pem",
                            "public.pem",
                        ),
                        (
                            case / "published" / (item["action_id"] + ".json"),
                            item["action_id"] + ".json",
                        ),
                    ]:
                        target = publication / name
                        target.write_bytes(source.read_bytes())
                        os.chown(target, uid, uid)
                        target.chmod(0o400)
                response = await client.get(
                    "/v2/assurance/actions/" + item["action_id"] + "/receipt",
                    headers=runtime["headers"],
                )
                expected = 200 if item["receipt"]["issued"] else 404
                if response.status_code != expected:
                    raise RuntimeError(
                        "Unexpected receipt HTTP status for "
                        + item["scenario"]
                        + ": "
                        + str(response.status_code)
                    )
                action = await client.get(
                    "/v2/assurance/actions/" + item["action_id"],
                    headers=runtime["headers"],
                )
                action.raise_for_status()
                if action.json()["decision"] != item["decision"]:
                    raise RuntimeError(
                        "Persisted reconciliation changed during receipt readback"
                    )
                if expected == 200:
                    if response.json() != json.loads(
                        (case / "published" / (item["action_id"] + ".json")).read_text()
                    ):
                        raise RuntimeError(
                            "Published receipt differs from customer packet"
                        )
                    (case / "api-receipt.json").write_bytes(response.content)
                report.append(
                    {
                        "scenario": item["scenario"],
                        "action_id": item["action_id"],
                        "receipt_http": response.status_code,
                        "persisted_decision_unchanged": True,
                        "receipt_response_sha256": hashlib.sha256(
                            response.content
                        ).hexdigest(),
                    }
                )
        (OUTPUT / "receipt-api-readback.json").write_text(
            json.dumps({"intercepted": False, 'source_campaign_completed':summary['completed'], "checks": report}, indent=2)
        )
        print('Actual API receipt readback passed for '+str(len(report))+' persisted scenarios.')
    finally:
        if process is not None and process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            await asyncio.to_thread(process.wait, timeout=15)
        await asyncio.to_thread(
            subprocess.run,
            ["docker", "stop", "workflo-postgres-" + RUN],
            check=True,
            capture_output=True,
            timeout=60,
        )
        states = {}
        for name in [
            "workflo-postgres-" + RUN,
            "workflo-m1-local-control-plane",
            "workflo-customer-vault",
        ]:
            info = json.loads(
                (
                    await asyncio.to_thread(
                        subprocess.run,
                        ["docker", "inspect", name],
                        check=True,
                        capture_output=True,
                    )
                ).stdout
            )[0]
            if (
                info["State"]["Running"]
                or info["HostConfig"]["RestartPolicy"]["Name"] != "no"
            ):
                raise RuntimeError("Final retained service state is incorrect: " + name)
            states[name] = {"running": False, "restart_policy": "no", "id": info["Id"]}
        (OUTPUT / "final-readback-cleanup.json").write_text(
            json.dumps(
                {
                    "containers": states,
                    "api_process_stopped": True,
                    "no_new_signatures_requested": True,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    asyncio.run(main())
