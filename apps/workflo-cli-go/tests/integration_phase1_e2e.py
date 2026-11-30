"""End-to-end Go CLI authentication and /v2 run-admission acceptance.

Starts an isolated SQLite-backed Control Plane, creates a real test account,
performs password login to establish an authenticated browser session, then
drives the Go CLI through RFC 8628 device approval, credential persistence,
run submission, idempotent replay, conflict reporting, and status retrieval.

No runner, dispatcher, sandbox, Firecracker, or receipt is started.
"""

from __future__ import annotations

import json
import os
import queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

binary = str(Path(sys.argv[1]).resolve())
saved_path = os.environ.get("PATH", "")

with tempfile.TemporaryDirectory(prefix="workflo-phase1-e2e-") as tmp:
    root = Path(tmp)
    database_path = root / "control-plane.sqlite3"
    credentials_home = root / "cli-home"

    # Configure before importing the application: Settings is instantiated
    # during app import and must never read an operator's real .env or DB.
    os.environ.clear()
    os.environ.update(
        {
            "PATH": saved_path,
            "HOME": tmp,
            "DATABASE_URL": f"sqlite+aiosqlite:///{database_path}",
            "REDIS_URL": "",
            "ENVIRONMENT": "development",
            "PRODUCTION": "false",
            "RLS_ENABLED": "false",
            "MASTER_KEK_HEX": "",
            "JWT_SECRET": "phase1-e2e-only-secret-not-for-deployment",
            "WORKFLO_HOME": str(credentials_home),
            "WORKFLO_API_URL": "http://127.0.0.1",
        }
    )

    repo = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(repo / "apps" / "control-plane"))

    import asyncio
    import uvicorn
    from app.db.base import Base
    from app.db import database
    import app.db.models  # Register all ORM models with Base.metadata.
    from app.main import create_app

    async def initialize_database() -> None:
        async with database.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(initialize_database())

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
    os.environ["WORKFLO_API_URL"] = origin
    server = uvicorn.Server(
        uvicorn.Config(create_app(), log_level="error", lifespan="off")
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()

    def wait_for_server() -> None:
        deadline = time.monotonic() + 15
        last_error = None
        while time.monotonic() < deadline:
            try:
                response = httpx.get(origin + "/v1/health", timeout=1, trust_env=False)
                if response.status_code == 200:
                    return
                last_error = f"health returned HTTP {response.status_code}"
            except Exception as exc:  # Server is still starting.
                last_error = str(exc)
            time.sleep(0.1)
        raise RuntimeError(f"Control Plane did not become healthy: {last_error}")

    def run_cli(*args: str, expect_success: bool = True) -> subprocess.CompletedProcess[str]:
        child_env = {
            "PATH": saved_path,
            "HOME": tmp,
            "WORKFLO_HOME": str(credentials_home),
            "WORKFLO_API_URL": origin,
        }
        result = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=25,
            env=child_env,
            check=False,
        )
        if expect_success and result.returncode != 0:
            raise AssertionError(
                f"CLI command failed ({result.returncode}): {args}\n"
                f"stdout={result.stdout}\nstderr={result.stderr}"
            )
        if not expect_success and result.returncode == 0:
            raise AssertionError(f"CLI command unexpectedly succeeded: {args}")
        return result

    try:
        wait_for_server()

        email = "phase1-cli-e2e@example.invalid"
        password = "Phase1-test-password-2026!"
        with httpx.Client(base_url=origin, timeout=10, trust_env=False) as browser:
            signup = browser.post(
                "/v1/auth/signup",
                data={"email": email, "password": password},
            )
            assert signup.status_code == 200, signup.text
            identity = signup.json()
            organization_id = identity["org_id"]
            project_id = identity["project_id"]

            login = browser.post(
                "/v1/auth/login",
                data={"email": email, "password": password},
            )
            assert login.status_code == 200, login.text
            browser_access_token = login.json()["access_token"]

        # Run the actual native CLI device grant. Drain stderr concurrently
        # because the user code is a diagnostic while the process keeps polling.
        login_process = subprocess.Popen(
            [
                binary, "auth", "login",
                "--api-url", origin,
                "--no-browser",
                "--json",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={
                "PATH": saved_path,
                "HOME": tmp,
                "WORKFLO_HOME": str(credentials_home),
                "WORKFLO_API_URL": origin,
            },
        )
        stderr_lines: list[str] = []

        def drain_stderr() -> None:
            assert login_process.stderr is not None
            for line in login_process.stderr:
                stderr_lines.append(line)

        reader = threading.Thread(target=drain_stderr, daemon=True)
        reader.start()
        user_code = None
        code_pattern = re.compile(r"enter the code:\s*([A-Z0-9-]+)", re.IGNORECASE)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and login_process.poll() is None:
            for line in stderr_lines:
                match = code_pattern.search(line)
                if match:
                    user_code = match.group(1)
                    break
            if user_code:
                break
            time.sleep(0.05)

        if not user_code:
            login_process.kill()
            login_process.wait(timeout=5)
            reader.join(timeout=2)
            raise AssertionError(
                "CLI did not print an RFC 8628 user code. stderr="
                + "".join(stderr_lines)
            )

        with httpx.Client(base_url=origin, timeout=10, trust_env=False) as browser:
            approval = browser.post(
                "/device",
                data={
                    "user_code": user_code,
                    "action": "allow",
                    "access_token": browser_access_token,
                },
            )
            assert approval.status_code == 200, approval.text
            assert "Authorization successful" in approval.text, approval.text

        try:
            login_return = login_process.wait(timeout=25)
        except subprocess.TimeoutExpired:
            login_process.kill()
            login_process.wait(timeout=5)
            raise AssertionError(
                "CLI device authorization did not complete. stderr="
                + "".join(stderr_lines)
            )
        reader.join(timeout=2)
        login_stdout = login_process.stdout.read() if login_process.stdout else ""
        login_stderr = "".join(stderr_lines)
        assert login_return == 0, (
            f"CLI auth login exit={login_return}\n"
            f"stdout={login_stdout}\nstderr={login_stderr}"
        )
        login_document = json.loads(login_stdout)
        assert login_document["authenticated"] is True
        assert login_document["has_refresh_token"] is True
        assert email == login_document["email"]

        auth_status = run_cli("auth", "status", "--json")
        auth_document = json.loads(auth_status.stdout)
        assert auth_document["authenticated"] is True
        assert auth_document["email"] == email

        commit = "0123456789abcdef0123456789abcdef01234567"
        common = (
            "run",
            "--organization", organization_id,
            "--project", project_id,
            "--repo", "workflo/phase1-e2e",
            "--ref", commit,
            "--idempotency-key", "phase1-cli-e2e-idempotency",
            "--json",
        )

        first = run_cli(*common)
        first_document = json.loads(first.stdout)
        assert first_document["run_id"]
        assert first_document["status"] == "queued"
        assert first_document.get("attempt_id") in (None, "")
        assert first_document.get("replayed") is not True

        replay = run_cli(*common)
        replay_document = json.loads(replay.stdout)
        assert replay_document["run_id"] == first_document["run_id"]
        assert replay_document["status"] == "queued"
        assert replay_document["replayed"] is True

        conflicting = list(common)
        ref_index = conflicting.index("--ref") + 1
        conflicting[ref_index] = "1123456789abcdef0123456789abcdef01234567"
        conflict_result = run_cli(*conflicting, expect_success=False)
        assert "IDEMPOTENCY_CONFLICT" in conflict_result.stderr, (
            conflict_result.stderr or conflict_result.stdout
        )

        status = run_cli(
            "run", "status", first_document["run_id"],
            "--organization", organization_id,
            "--project", project_id,
            "--json",
        )
        status_document = json.loads(status.stdout)
        assert status_document["run_id"] == first_document["run_id"]
        assert status_document["status"] == "queued"
        assert status_document.get("attempt_id") in (None, "")

        async def verify_admission_only() -> None:
            from sqlalchemy import func, select
            from app.db.models import DispatchOutbox, RunAttempt, TestRun

            async with database.async_session_factory() as session:
                runs = await session.scalar(
                    select(func.count()).select_from(TestRun).where(
                        TestRun.project_id == project_id
                    )
                )
                outbox = await session.scalar(
                    select(func.count()).select_from(DispatchOutbox)
                )
                attempts = await session.scalar(
                    select(func.count()).select_from(RunAttempt)
                )
                assert runs == 1, f"expected one admitted run, found {runs}"
                assert outbox == 0, f"Phase 1 unexpectedly created {outbox} outbox rows"
                assert attempts == 0, f"Phase 1 unexpectedly created {attempts} attempts"

        asyncio.run(verify_admission_only())
        print(
            "PASS: real Go CLI device login, credential persistence, /v2 run admission, "
            "idempotent replay/conflict, status retrieval, and no execution work"
        )
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
        asyncio.run(database.engine.dispose())
        if thread.is_alive():
            raise RuntimeError("integration Control Plane failed to shut down")
