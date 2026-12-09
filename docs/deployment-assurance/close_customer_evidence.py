"""Collect database facts and offline negative checks for the real repaired action."""

import asyncio
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import asyncpg
import httpx

BASE = Path("/var/lib/workflo-m1-rehearsal")
EVIDENCE = BASE / "repair905-evidence"
PRIVATE = BASE / "repair905-private"
PYTHON = "/srv/workflo-m1-sandbox/venv/bin/python"


async def main():
    os.umask(0o077)
    session = json.loads((PRIVATE / "m1-control/session.json").read_text())
    runtime = json.loads((PRIVATE / "api-runtime.json").read_text())["env"]
    os.environ.update(runtime)
    connection = await asyncpg.connect(
        runtime["DATABASE_URL"].replace("postgresql+asyncpg:", "postgresql:")
    )
    try:
        role = dict(
            await connection.fetchrow(
                "SELECT current_user AS role, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user"
            )
        )
        version = await connection.fetchval("SHOW server_version")
        rls = [
            dict(row)
            for row in await connection.fetch(
                "SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname IN ('deployment_actions','deployment_dispatch','deployment_events') ORDER BY relname"
            )
        ]
        hidden = await connection.fetchval("SELECT count(*) FROM deployment_actions")
        await connection.execute(
            "SELECT set_config('app.current_project', $1, false)", session["project_id"]
        )
        # The production project_context function owns the actual setting name.
        import sys

        sys.path.insert(0, "/srv/workflo-m1-sandbox/repair-source/apps/control-plane")
        from app.services.deployment_assurance import project_context
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        engine = create_async_engine(runtime["DATABASE_URL"], hide_parameters=True)
        async with async_sessionmaker(engine)() as db:
            await project_context(db, session["project_id"])
            row = (
                (
                    await db.execute(
                        text(
                            "SELECT a.id,a.phase,d.state,d.generation,d.worker_id FROM deployment_actions a JOIN deployment_dispatch d ON a.project_id=d.project_id AND a.id=d.action_id WHERE a.id=:id"
                        ),
                        {"id": session["action_id"]},
                    )
                )
                .mappings()
                .one()
            )
            action_dispatch = dict(row)
        await engine.dispose()
        assert hidden == 0 and not role["rolsuper"] and not role["rolbypassrls"]
        assert len(rls) == 3 and all(
            r["relrowsecurity"] and r["relforcerowsecurity"] for r in rls
        )
        assert action_dispatch["state"] == "done" and action_dispatch["generation"] >= 1
        (EVIDENCE / "database-facts.json").write_text(
            json.dumps(
                {
                    "version": version,
                    "runtime": role,
                    "tables": rls,
                    "without_project_visible_actions": hidden,
                    "persisted_action_dispatch": action_dispatch,
                },
                indent=2,
            )
        )
    finally:
        await connection.close()
    spec = importlib.util.spec_from_file_location(
        "finish", Path(__file__).with_name("finish_customer_sandbox.py")
    )
    finish = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(finish)
    common = [
        "--evidence",
        str(EVIDENCE / "signing-evidence.json"),
        "--trust",
        str(EVIDENCE / "trust.json"),
        "--public-key",
        str(BASE / "private/public.pem"),
        "--receipt",
        str(EVIDENCE / "published" / (session["action_id"] + ".json")),
        "--qa-report",
        str(EVIDENCE / "qa-report.json"),
    ]
    negatives = {}
    for name, original, value in [
        (
            "tampered-report",
            str(EVIDENCE / "qa-report.json"),
            (EVIDENCE / "qa-report.json").read_bytes() + b" ",
        ),
        ("wrong-image", str(EVIDENCE / "signing-evidence.json"), None),
    ]:
        changed = EVIDENCE / (name + ".json")
        if value is None:
            body = json.loads((EVIDENCE / "signing-evidence.json").read_text())
            body["qa_evidence"]["evidence"]["image_digest"] = "sha256:" + "f" * 64
            value = json.dumps(body).encode()
        changed.write_bytes(value)
        result = finish.service(
            ["verify", *[str(changed) if arg == original else arg for arg in common]],
            "workflo-m1-negative-" + name,
            True,
        )
        assert result.returncode != 0
        negatives[name] = {"exit": result.returncode, "network_disabled": True}
    async with httpx.AsyncClient(
        base_url=session["api"],
        verify=str(PRIVATE / "m1-control/api.pem"),
        trust_env=False,
    ) as client:
        url = "/v2/assurance/actions/" + session["action_id"]
        response = await client.get(url + "/receipt", headers=session["headers"])
        assert response.status_code == 200
        published = PRIVATE / "m1-control/published" / (session["action_id"] + ".json")
        original = published.read_bytes()
        try:
            published.chmod(0o600)
            packet = json.loads(original)
            packet["payload"] = "AAAA"
            published.write_text(json.dumps(packet))
            rejected = await client.get(url + "/receipt", headers=session["headers"])
            action = await client.get(url, headers=session["headers"])
            assert (
                rejected.status_code == 503
                and action.json()["decision"]["result"] == "consistent"
            )
            negatives["tampered-published-receipt"] = {
                "http_status": 503,
                "decision_preserved": True,
            }
        finally:
            published.write_bytes(original)
            published.chmod(0o400)
        assert (
            await client.get(url + "/receipt", headers=session["headers"])
        ).status_code == 200
        (EVIDENCE / "api-final-action.json").write_text(
            json.dumps(
                (await client.get(url, headers=session["headers"])).json(), indent=2
            )
        )
        (EVIDENCE / "api-final-receipt.json").write_bytes(response.content)
    (EVIDENCE / "negative-checks.json").write_text(json.dumps(negatives, indent=2))
    env = {**runtime, "WORKFLO_TEST_POSTGRES_URL": runtime["DATABASE_URL"]}
    result = await asyncio.to_thread(
        subprocess.run,
        [
            PYTHON,
            "-m",
            "pytest",
            "-q",
            "tests/test_deployment_assurance_postgres.py",
            "--junitxml=" + str(EVIDENCE / "postgres-lease.xml"),
        ],
        cwd="/srv/workflo-m1-sandbox/repair-source/apps/control-plane",
        env=env,
        capture_output=True,
        timeout=180,
        check=False,
    )
    (EVIDENCE / "postgres-lease.txt").write_bytes(result.stdout + result.stderr)
    print(
        "Database facts and live/offline tamper checks passed. PostgreSQL security test exit:",
        result.returncode,
    )
    if result.returncode:
        raise RuntimeError("PostgreSQL lease security test failed; inspect private log")


if __name__ == "__main__":
    asyncio.run(main())
