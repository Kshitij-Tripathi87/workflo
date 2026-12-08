"""Run the M1 integration checks against a disposable Windows PostgreSQL instance."""
import asyncio
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT.parent / ".cache-m1"
BIN = CACHE / "qualification-postgres/node_modules/@embedded-postgres/windows-x64/native/bin"
PATHS = [ROOT / "apps/control-plane", ROOT / "worker/src", ROOT / "apps/sandbox-executor/src"]
PATHS.extend(sorted(ROOT.glob("packages/*/src")))
BOOT = "import sys; sys.path[:0] = " + repr([str(path) for path in PATHS]) + "; "


def run(binary, *args, cwd=ROOT, env=None):
    subprocess.run([str(binary), *args], cwd=cwd, env=env, check=True)


async def grant(port, owner_secret, runtime_secret):
    db = await asyncpg.connect(host="127.0.0.1", port=port, user="workflo_schema", password=owner_secret,
                              database="postgres")
    try:
        await db.execute(f"CREATE ROLE workflo_runtime LOGIN PASSWORD '{runtime_secret}' NOSUPERUSER NOBYPASSRLS")
        await db.execute("GRANT USAGE ON SCHEMA public TO workflo_runtime")
        await db.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO workflo_runtime")
        await db.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO workflo_runtime")
    finally:
        await db.close()


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    owner_secret, runtime_secret = secrets.token_hex(24), secrets.token_hex(24)
    with tempfile.TemporaryDirectory(dir=CACHE, prefix="qa-pg-") as directory:
        scratch = Path(directory)
        pwfile = scratch / "password"
        pwfile.write_text(owner_secret + "\n", encoding="ascii")
        data = scratch / "data"
        run(BIN / "initdb.exe", "-D", str(data), "-U", "workflo_schema", "-A", "scram-sha-256",
            "--encoding=UTF8", "--locale=C", "--pwfile", str(pwfile))
        pwfile.unlink()
        ctl = BIN / "pg_ctl.exe"
        run(ctl, "start", "-D", str(data), "-l", str(scratch / "postgres.log"),
            "-o", f"-h 127.0.0.1 -p {port}", "-w")
        try:
            owner_url = f"postgresql+asyncpg://workflo_schema:{owner_secret}@127.0.0.1:{port}/postgres"
            run(sys.executable, "-I", "-c", BOOT +
                'import runpy; runpy.run_module("app.db.bootstrap_schema", run_name="__main__")',
                cwd=ROOT / "apps/control-plane", env={**os.environ, "DATABASE_URL": owner_url})
            asyncio.run(grant(port, owner_secret, runtime_secret))
            runtime_url = f"postgresql+asyncpg://workflo_runtime:{runtime_secret}@127.0.0.1:{port}/postgres"
            pytest_args = [
                "apps/control-plane/tests/test_deployment_assurance_postgres.py",
                "apps/control-plane/tests/test_m1_verified_evidence_postgres.py",
                "apps/control-plane/tests/test_postgres_rls_integration.py",
                "apps/control-plane/tests/test_deployment_assurance_api.py",
                "apps/control-plane/tests/test_identity_binding.py",
                "--basetemp=" + str(scratch / "pytest"), "-ra",
                "--junitxml=docs/deployment-assurance/m1-qualification-postgres.xml",
            ]
            run(sys.executable, "-I", "-c", BOOT +
                "import pytest; raise SystemExit(pytest.main(" + repr(pytest_args) + "))",
                env={**os.environ, "WORKFLO_TEST_POSTGRES_URL": runtime_url,
                     "WORKFLO_QUALIFICATION_BROWSER_FIXTURE": str(CACHE / "qualification-browser/action.json")})
        finally:
            run(ctl, "stop", "-D", str(data), "-m", "fast", "-w")


if __name__ == "__main__":
    main()
