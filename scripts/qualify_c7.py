"""Disposable local C7 rehearsal. All processes bind loopback. Never target an existing service."""

import asyncio
import hashlib
import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import httpx
import redis as redis_lib

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "apps/dashboard"
CP = ROOT / "apps/control-plane"
LOCAL = "127.0.0.1"
SID = "__Host-workflo"


def port():
    with socket.socket() as s:
        s.bind((LOCAL, 0))
        return s.getsockname()[1]


def run(*args, cwd=ROOT, **extra):
    return subprocess.check_output(
        args, cwd=cwd, env=dict(base, **extra), text=True
    ).strip()


@contextmanager
def service(args, cwd, env, url=None, reject=False):
    proc = subprocess.Popen(
        args, cwd=cwd, env=dict(base, **env), stdout=subprocess.DEVNULL
    )
    try:
        if reject:
            assert proc.wait(timeout=25) != 0
        elif url:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("Service failed before readiness")
                try:
                    if (
                        httpx.get(
                            url, verify=tls, trust_env=False, timeout=1
                        ).status_code
                        == 200
                    ):
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Service readiness timeout")
        yield proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=20)


def api(i, db="control", reject=False):
    return service(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--no-proxy-headers",
            "--no-access-log",
            "--host",
            LOCAL,
            "--port",
            str(ports[i]),
            "--ssl-keyfile",
            key,
            "--ssl-certfile",
            cert,
        ],
        CP,
        dict(config, DATABASE_URL=dsn("workflo_runtime", db)),
        apis[i] + "/v1/health",
        reject,
    )


def dashboard(i, db="sessions", secret=None, reject=False):
    env = {
        "WORKFLO_BIND": LOCAL,
        "WORKFLO_DASHBOARD_ORIGIN": fronts[i],
        "WORKFLO_CONTROL_ORIGIN": apis[i],
        "WORKFLO_SESSION_DATABASE": dsn("wf_dashboard", db).replace("+asyncpg", ""),
        "WORKFLO_SESSION_KEY_HEX": secret or session_key,
        "LOGIN_PROXY_KEY_HEX": config["LOGIN_PROXY_KEY_HEX"],
        "NODE_EXTRA_CA_CERTS": cert,
        "WORKFLO_TLS_KEY_FILE": key,
        "WORKFLO_TLS_CERT_FILE": cert,
    }
    result = subprocess.run(
        ["node", "probe.mjs"],
        cwd=DASH,
        env=dict(base, **env),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    status = json.loads(result.stdout)
    assert result.returncode == int(reject) and status["ready"] == (not reject)
    if reject:
        assert status["failed"] == "session_store_or_configuration"
    return service(
        ["node", "ingress.mjs"],
        DASH,
        env,
        fronts[i],
        reject,
    )


def dsn(user, db):
    return f"postgresql+asyncpg://{user}@{LOCAL}:{base['PGPORT']}/{db}"


def sql(db, statement):
    return run("psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-d", db, "-c", statement)


def inventory(db):
    # Compare every user table, including duplicates, and all sequence positions.

    names = sql(
        db,
        """SELECT format('%I.%I',schemaname,tablename) FROM pg_tables
    WHERE schemaname NOT IN ('pg_catalog','information_schema') ORDER BY 1""",
    ).splitlines()
    out = {}
    for name in names:
        data = sql(db, f"SELECT to_jsonb(t)::text FROM {name} AS t ORDER BY 1")
        out[name] = hashlib.sha256(data.encode()).hexdigest()
    out["sequences"] = sql(
        db, "SELECT schemaname,sequencename,last_value FROM pg_sequences ORDER BY 1,2"
    )
    return len(names), hashlib.sha256(
        json.dumps(out, sort_keys=True).encode()
    ).hexdigest()


def restore(db):
    archive = tmp / (db + ".dump")
    target = db + "_copy"
    run("pg_dump", "-Fc", "-f", archive, db)
    run("createdb", "-O", "wf_owner", target)
    run("pg_restore", "--exit-on-error", "-d", target, archive)
    original = inventory(db)
    assert original == inventory(target)
    print(
        "PASS restore",
        db,
        "tables",
        original[0],
        "table and sequence digest",
        original[1],
    )


def headers(i):
    return {"Origin": fronts[i], "X-Workflo": "workspace"}


def read(i, sid):
    return httpx.post(
        fronts[i] + "/api/workspace",
        headers={**headers(i), "Cookie": SID + "=" + sid},
        json={"method": "GET", "path": "/v1/workspaces"},
        verify=tls,
        trust_env=False,
    )


async def burst(count, same=False):
    gate = asyncio.Barrier(count)

    async def login(n):
        i = n % 2
        source = "127.0.0.40" if same else f"127.0.0.{n + 10}"
        transport = httpx.AsyncHTTPTransport(
            local_address=source, verify=tls, trust_env=False
        )
        async with httpx.AsyncClient(
            transport=transport, timeout=30, trust_env=False
        ) as client:
            await gate.wait()
            result = await client.post(
                fronts[i] + "/api/workspace",
                headers={
                    **headers(i),
                    "X-Forwarded-For": f"192.0.2.{n + 1}",
                    "X-Workflo-Login": "spoofed",
                },
                json={"path": "login", "body": accounts[n]},
            )
            return result.status_code, result.cookies.get(SID)

    return await asyncio.gather(*(login(n) for n in range(count)))


def probe_control(healthy):
    result = subprocess.run(
        [sys.executable, "-m", "app.qualification_probe"],
        cwd=CP,
        env=dict(base, **config, DATABASE_URL=dsn("workflo_runtime", "control")),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    expected = {"ready": True} if healthy else {"ready": False, "failed": "quota"}
    assert (
        result.returncode == int(not healthy) and json.loads(result.stdout) == expected
    )
    print("PASS control readiness", expected)


def qualify():
    redis_port = port()
    config["REDIS_URL"] = f"redis://{LOCAL}:{redis_port}/0"
    with service(
        [
            "redis-server",
            "--bind",
            LOCAL,
            "--port",
            str(redis_port),
            "--save",
            "",
            "--appendonly",
            "no",
        ],
        tmp,
        {},
    ) as redis:
        with redis_lib.Redis(host=LOCAL, port=redis_port, socket_timeout=1) as probe:
            for _ in range(50):
                if redis.poll() is not None:
                    raise RuntimeError("Local Redis failed to bind")
                try:
                    if probe.info("server")["process_id"] != redis.pid:
                        raise RuntimeError("Unexpected Redis process")
                    break
                except redis_lib.ConnectionError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Redis readiness timeout")
        sql("postgres", "GRANT pg_read_all_data TO wf_dashboard")
        with dashboard(0, reject=True):
            print("PASS unexpected dashboard role membership blocks startup")
        sql("postgres", "REVOKE pg_read_all_data FROM wf_dashboard")
        probe_control(True)
        with ExitStack() as stack:
            for i in range(2):
                stack.enter_context(api(i))
                stack.enter_context(dashboard(i))
            for _ in range(12):
                data = {
                    "email": secrets.token_hex(10) + "@example.invalid",
                    "password": secrets.token_hex(24),
                }
                response = httpx.post(
                    apis[0] + "/v1/auth/signup", data=data, verify=tls, trust_env=False
                )
                response.raise_for_status()
                accounts.append(data)
                users.append(response.json()["user_id"])
            results = asyncio.run(burst(12))
            assert [code for code, _ in results] == [200] * 12, [
                code for code, _ in results
            ]
            for n, (_, sid) in enumerate(results):
                assert read(1 - n % 2, sid).json()[0]["user_id"] == users[n]
            print(
                "PASS 12 distinct TLS logins across two API and two dashboard processes"
            )
            codes = sorted(code for code, _ in asyncio.run(burst(6, True)))
            assert codes == [200] * 5 + [429], codes
            print("PASS shared quota with forged headers", codes)
            retained = results[0][1]
        print(
            "PASS dashboard readiness distinguishes healthy and rejected configurations"
        )
        restore("control")
        restore("sessions")
        with api(0, "control_copy"):
            for db, secret in [
                ("control_copy", session_key),
                ("sessions_copy", secrets.token_hex(32)),
            ]:
                with dashboard(0, db, secret, reject=True):
                    pass
            print("PASS wrong session database and wrong key block startup")
            with dashboard(0, "sessions_copy"):
                assert read(0, retained).json()[0]["user_id"] == users[0]
                print("PASS isolated key recovery and restored identity lookup")
            # Quarantine restored handles. Never publish a recovered session.
            sql("sessions_copy", "TRUNCATE dashboard.sessions")
            rotated = secrets.token_hex(32)
            with dashboard(0, "sessions_copy", rotated):
                assert read(0, retained).status_code == 401
                [(status, new)] = asyncio.run(burst(1))
                assert status == 200 and read(0, new).json()[0]["user_id"] == users[0]
                print(
                    "PASS cold key rotation rejects old cookie and accepts fresh login"
                )
                redis.terminate()
                redis.wait(timeout=10)
                [(status, _)] = asyncio.run(burst(1))
                assert status == 503, status
                print("PASS Redis outage denies authentication")
        probe_control(False)
        with api(0, "control_copy", reject=True):
            print("PASS Redis outage prevents API startup")


if __name__ == "__main__":
    if any(f.is_file() for directory in (CP, DASH) for f in directory.glob(".env*")):
        raise RuntimeError("Rehearsal requires clean app directories without env files")
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        base = {
            "PATH": os.environ["PATH"],
            "HOME": work,
            "PYTHONUSERBASE": str(Path.home() / ".local"),
            "PGUSER": "postgres",
            "PGDATABASE": "postgres",
            "PGHOST": LOCAL,
            "PGPORT": str(port()),
            "PYTHONPATH": os.pathsep.join(
                str(ROOT / p)
                for p in [
                    "worker/src",
                    "packages/workflo-schema/src",
                    "packages/workflo-utils/src",
                    "packages/sandbox-isolation/src",
                    "apps/sandbox-executor/src",
                    "apps/control-plane",
                ]
            ),
        }
        cert = str(tmp / "tls.crt")
        key = str(tmp / "tls.key")
        run(
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "ed25519",
            "-nodes",
            "-keyout",
            key,
            "-out",
            cert,
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
        )
        tls = ssl.create_default_context(cafile=cert)
        config = {
            "PRODUCTION": "true",
            "REDIS_URL": "",
            "RLS_ENABLED": "true",
            "DISPATCHER_ENABLED": "true",
            "REQUIRE_IDEMPOTENCY_KEY": "true",
            "LOGIN_PROXY_PEERS": LOCAL,
            "LOGIN_PROXY_KEY_HEX": secrets.token_hex(32),
            "MASTER_KEK_HEX": secrets.token_hex(32),
            "TOKEN_LOOKUP_KEYS": "1:" + secrets.token_hex(32),
            "JWT_SECRET": secrets.token_hex(32),
        }
        session_key = secrets.token_hex(32)
        accounts, users = [], []
        ports = [port() for _ in range(4)]
        apis, fronts = (
            [f"https://{LOCAL}:{p}" for p in group] for group in (ports[:2], ports[2:])
        )
        data_dir = tmp / "cluster"
        run(
            "initdb",
            "-D",
            data_dir,
            "-U",
            "postgres",
            "-A",
            "trust",
            "--no-locale",
            "-E",
            "UTF8",
        )
        run(
            "pg_ctl",
            "-D",
            data_dir,
            "-l",
            tmp / "pg.log",
            "-o",
            f"-k '' -h {LOCAL} -p {base['PGPORT']}",
            "start",
        )
        try:
            sql(
                "postgres",
                "CREATE ROLE wf_owner LOGIN NOSUPERUSER NOBYPASSRLS; CREATE ROLE workflo_runtime LOGIN NOSUPERUSER NOBYPASSRLS; CREATE ROLE wf_dashboard LOGIN NOSUPERUSER NOBYPASSRLS",
            )
            for database in ["control", "sessions"]:
                run("createdb", "-O", "wf_owner", database)
            run(
                "psql",
                "-X",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "wf_owner",
                "-d",
                "sessions",
                "-f",
                DASH / "session-store.sql",
            )
            run(
                sys.executable,
                "-m",
                "app.db.bootstrap_schema",
                cwd=CP,
                DATABASE_URL=dsn("wf_owner", "control"),
            )
            sql(
                "control",
                "GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO workflo_runtime; REVOKE ALL ON token_cutover,workflo_migrations FROM workflo_runtime",
            )
            qualify()
        finally:
            run("pg_ctl", "-D", data_dir, "stop")
