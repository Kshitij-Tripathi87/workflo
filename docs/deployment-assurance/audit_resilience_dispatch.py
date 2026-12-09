"""Read fenced dispatch facts from the retained local runtime databases only."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

SOURCE = Path("/srv/workflo-m1-sandbox/repair-source")
sys.path.insert(0, str(SOURCE / "apps/control-plane"))
os.environ["RLS_ENABLED"] = "true"
from app.db.deployment import DeploymentDispatch
from app.services.deployment_assurance import project_context

ROOT = Path("/var/lib/workflo-m1-rehearsal")


async def audit(run):
    output = Path(__file__).parent / ("evidence/customer-" + run)
    summary = json.loads((output / "summary.json").read_text())
    runtime = json.loads((ROOT / (run + "-private") / "runtime.json").read_text())
    name = "workflo-postgres-" + run
    await asyncio.to_thread(
        subprocess.run, ["docker", "start", name], check=True, capture_output=True
    )
    engine = create_async_engine(runtime["env"]["DATABASE_URL"], hide_parameters=True)
    try:
        for attempt in range(30):
            try:
                async with engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
                break
            except OSError:
                if attempt == 29:
                    raise
                await asyncio.sleep(0.5)
        async with async_sessionmaker(engine)() as db:
            role = (
                (
                    await db.execute(
                        text(
                            "SELECT current_user AS role,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
                        )
                    )
                )
                .mappings()
                .one()
            )
            if role["rolsuper"] or role["rolbypassrls"]:
                raise RuntimeError("Runtime role bypasses RLS")
            await project_context(db, runtime["project_id"])
            rows = {
                row.action_id: row
                for row in (await db.scalars(select(DeploymentDispatch))).all()
            }
            facts = []
            for case in summary["scenarios"]:
                row = rows[case["action_id"]]
                expected = (
                    2
                    if case["scenario"] in ["crash-after-patch", "crash-before-patch"]
                    else 1
                )
                if row.generation != expected or row.state != "done":
                    raise RuntimeError("Unexpected fenced dispatch state")
                facts.append(
                    {
                        "scenario": case["scenario"],
                        "action_id": row.action_id,
                        "generation": row.generation,
                        "state": row.state,
                        "worker_id": row.worker_id,
                    }
                )
        (output / "dispatch-facts.json").write_text(
            json.dumps(
                {
                    "read_only_audit": True,
                    "runtime_role": dict(role),
                    "forced_rls_project_context_verified": True,
                    "dispatches": facts,
                },
                indent=2,
            )
        )
        print(
            run
            + ": verified "
            + str(len(facts))
            + " fenced dispatches with non-bypass runtime role."
        )
    finally:
        await engine.dispose()
        await asyncio.to_thread(
            subprocess.run,
            ["docker", "stop", name],
            check=True,
            capture_output=True,
            timeout=60,
        )


async def main():
    for run in ["resilience03", "resilience04"]:
        await audit(run)


if __name__ == "__main__":
    asyncio.run(main())
