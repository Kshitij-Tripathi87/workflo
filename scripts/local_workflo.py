"""Linux development launcher. Own only the loopback services started here."""

import argparse
import base64
import fcntl
import hashlib
import json
import os
import secrets
import signal
import socket
import ssl
import subprocess as sp
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import httpx
import redis
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = Path(__file__).resolve().parents[1]
CP = ROOT / "apps/control-plane"
DASH = ROOT / "apps/dashboard"
HOST = "127.0.0.1"
STATE = Path.home() / ".local/state/workflo-five-day"
BINS = (
    Path(sys.prefix)
    / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
)
ENV = {
    "PATH": os.pathsep.join(
        [
            str(BINS / "pgserver/pginstall/bin"),
            str(BINS / "redislite/bin"),
            os.environ["PATH"],
        ]
    ),
    "HOME": str(STATE),
    "PYTHONPATH": os.pathsep.join(
        str(ROOT / p)
        for p in [
            "worker/src",
            "packages/workflo-schema/src",
            "packages/workflo-utils/src",
            "packages/sandbox-isolation/src",
            "apps/sandbox-executor/src",
            "apps/control-plane",
            "apps/worker-engine/src",
        ]
    ),
}


def run(*args, cwd=STATE, stdin=None, **env):
    return sp.run(
        args,
        input=stdin,
        cwd=cwd,
        env=ENV | env,
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    ).stdout.strip()


def save(name, data):
    path = STATE / name
    with path.open("x") as f:
        json.dump(data, f)


def initialize():
    if (STATE / "owner.json").exists() and not (STATE / "cluster/PG_VERSION").is_file():
        raise RuntimeError("Missing local cluster for existing owner")
    path = STATE / "keys.json"
    if not path.exists():
        if (STATE / "cluster").exists():
            raise RuntimeError("Missing local keys for existing cluster")
        save(
            "keys.json",
            {
                k: secrets.token_hex(32)
                for k in [
                    "postgres",
                    "wf_owner",
                    "workflo_runtime",
                    "wf_dashboard",
                    "redis",
                    "proxy",
                    "session",
                    "jwt",
                    "lookup",
                    "kek",
                ]
            },
        )
    # Separate file supports existing local clusters without rewriting keys.json.
    assignment = STATE / "local-assignment.json"
    if not assignment.exists():
        save(assignment.name, {"id": "local-" + secrets.token_hex(8), "key": secrets.token_hex(32)})
    return {**json.loads(path.read_text()), "assignment": json.loads(assignment.read_text())}


def database(stack, keys):
    pg = {
        "PGHOST": HOST,
        "PGPORT": "55472",
        "PGUSER": "postgres",
        "PGDATABASE": "postgres",
        "PGPASSWORD": keys["postgres"],
    }
    cluster = STATE / "cluster"
    if not cluster.exists():
        run(
            "initdb",
            "-D",
            cluster,
            "-U",
            "postgres",
            "-A",
            "scram-sha-256",
            "--pwfile=/dev/stdin",
            "--no-locale",
            "-E",
            "UTF8",
            stdin=keys["postgres"] + "\n",
        )
    run(
        "pg_ctl",
        "-D",
        cluster,
        "-l",
        STATE / "postgres.log",
        "-o",
        "-k '' -h 127.0.0.1 -p 55472",
        "start",
    )
    stack.callback(run, "pg_ctl", "-D", cluster, "stop")

    def sql(stmt, db="postgres", user="postgres"):
        return run(
            "psql",
            "-XAtq",
            "-v",
            "ON_ERROR_STOP=1",
            stdin=stmt,
            **(pg | {"PGDATABASE": db, "PGUSER": user, "PGPASSWORD": keys[user]}),
        )

    for role in ["wf_owner", "workflo_runtime", "wf_dashboard"]:
        if not sql(f"SELECT 1 FROM pg_roles WHERE rolname='{role}'"):
            sql(
                f"CREATE ROLE {role} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{keys[role]}'"
            )
    for db in ["control", "sessions"]:
        if not sql(f"SELECT 1 FROM pg_database WHERE datname='{db}'"):
            run("createdb", "-O", "wf_owner", db, **pg)
        role = "wf_dashboard" if db == "sessions" else "workflo_runtime"
        sql(
            f"REVOKE ALL ON DATABASE {db} FROM PUBLIC; GRANT CONNECT ON DATABASE {db} TO {role}"
        )
    if not sql("SELECT to_regclass('dashboard.sessions')", "sessions", "wf_owner"):
        sql(
            "BEGIN;\n" + (DASH / "session-store.sql").read_text() + "\nCOMMIT;",
            "sessions",
            "wf_owner",
        )

    def url(role, db):
        return f"postgresql://{role}:{keys[role]}@{HOST}:55472/{db}"

    run(
        sys.executable,
        "-m",
        "app.db.bootstrap_schema",
        cwd=CP,
        DATABASE_URL=url("wf_owner", "control").replace(
            "postgresql:", "postgresql+asyncpg:"
        ),
    )
    sql(
        "GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO workflo_runtime; REVOKE ALL ON token_cutover,workflo_migrations FROM workflo_runtime",
        "control",
        "wf_owner",
    )
    count = sql("SELECT count(*) FROM workflo_migrations", "control", "wf_owner")
    if int(count) != len(list((CP / "db/migrations").glob("*.sql"))):
        raise RuntimeError("Migration inventory mismatch")
    print("PASS PostgreSQL and dedicated session schema, migrations", count)
    return url("workflo_runtime", "control").replace(
        "postgresql:", "postgresql+asyncpg:"
    ), url("wf_dashboard", "sessions")


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()


def main(smoke):
    if not __debug__ or any(
        p.is_file() for app in [CP, DASH] for p in app.glob(".env*")
    ):
        raise RuntimeError("Use normal Python and app directories without .env files")
    if not (DASH / ".next/BUILD_ID").is_file():
        raise RuntimeError("Run npm run build in apps/dashboard first")
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True)
    if (
        STATE.is_symlink()
        or STATE.stat().st_uid != os.getuid()
        or STATE.stat().st_mode & 0o077
        or STATE.resolve().is_relative_to(ROOT)
    ):
        raise RuntimeError("Local state must be private and outside the checkout")
    with ExitStack() as stack:
        lock = stack.enter_context((STATE / "lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for port in (55472, 56372, 8247, 3247):
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((HOST, port))
        keys = initialize()
        control, sessions = database(stack, keys)
        children = []

        def launch(cmd, cwd, env):
            proc = sp.Popen(
                cmd,
                cwd=cwd,
                env=ENV | env,
                stdout=sp.DEVNULL,
                stderr=sp.DEVNULL,
                start_new_session=True,
            )
            stack.callback(stop, proc)
            children.append(proc)
            return proc

        (STATE / "redis.conf").write_text(
            f"bind {HOST}\nport 56372\nrequirepass {keys['redis']}\nappendonly yes\n"
        )
        server = launch(["redis-server", "redis.conf"], STATE, {})
        with redis.Redis(
            host=HOST, port=56372, password=keys["redis"], socket_timeout=2
        ) as client:
            for _ in range(60):
                if server.poll() is not None:
                    raise RuntimeError("Redis exited")
                try:
                    if (
                        client.ping()
                        and client.info("server")["process_id"] == server.pid
                    ):
                        break
                except redis.ConnectionError:
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError("Redis readiness failed")
        print("PASS authenticated Redis")
        key = str(STATE / "local.key")
        cert = str(STATE / "local.crt")
        run(
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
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
        api = "https://127.0.0.1:8247"
        origin = "https://127.0.0.1:3247"
        cp = {
            "PRODUCTION": "true",
            "RUNNER_ASSIGNMENT_SIGNING_KEY_ID": keys["assignment"]["id"],
            "RUNNER_ASSIGNMENT_SIGNING_PRIVATE_KEY_HEX": keys["assignment"]["key"],
            "RLS_ENABLED": "true",
            "DISPATCHER_ENABLED": "true",
            "REQUIRE_IDEMPOTENCY_KEY": "true",
            "LOGIN_PROXY_PEERS": HOST,
            "LOGIN_PROXY_KEY_HEX": keys["proxy"],
            "MASTER_KEK_HEX": keys["kek"],
            "TOKEN_LOOKUP_KEYS": "1:" + keys["lookup"],
            "JWT_SECRET": keys["jwt"],
            "DATABASE_URL": control,
            "REDIS_URL": f"redis://:{keys['redis']}@{HOST}:56372/0",
        }
        dash = {
            "WORKFLO_BIND": HOST,
            "WORKFLO_DASHBOARD_ORIGIN": origin,
            "WORKFLO_CONTROL_ORIGIN": api,
            "WORKFLO_SESSION_DATABASE": sessions,
            "WORKFLO_SESSION_KEY_HEX": keys["session"],
            "LOGIN_PROXY_KEY_HEX": keys["proxy"],
            "NODE_EXTRA_CA_CERTS": cert,
            "WORKFLO_TLS_KEY_FILE": key,
            "WORKFLO_TLS_CERT_FILE": cert,
        }
        run(sys.executable, "-m", "app.qualification_probe", cwd=CP, **cp)
        run("node", "probe.mjs", cwd=DASH, **dash)
        print("PASS C7 API and dashboard probes")
        with httpx.Client(
            verify=ssl.create_default_context(cafile=cert), trust_env=False, timeout=10
        ) as http:

            def ready(proc, url):
                for _ in range(180):
                    if proc.poll() is not None:
                        raise RuntimeError(f"Service exited before readiness at {url}")
                    try:
                        if http.get(url).status_code == 200:
                            return
                    except httpx.TransportError:
                        pass
                    time.sleep(0.25)
                raise RuntimeError(f"Readiness timeout at {url}")

            ready(
                launch(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "app.main:app",
                        "--no-proxy-headers",
                        "--no-access-log",
                        "--lifespan",
                        "on",
                        "--host",
                        HOST,
                        "--port",
                        "8247",
                        "--ssl-keyfile",
                        key,
                        "--ssl-certfile",
                        cert,
                    ],
                    CP,
                    cp,
                ),
                api + "/v1/health",
            )
            ready(launch(["node", "ingress.mjs"], DASH, dash), origin)
            print("PASS API health and dashboard HTTPS", origin)
            account = STATE / "owner.json"
            if not account.exists():
                data = {
                    "email": secrets.token_hex(8) + "@example.invalid",
                    "password": secrets.token_hex(24),
                }
                result = http.post(api + "/v1/auth/signup", data=data)
                result.raise_for_status()
                save(
                    "owner.json",
                    data
                    | {
                        k: result.json()[k] for k in ("user_id", "org_id", "project_id")
                    },
                )
        print("Local sign-in details are private in", account, flush=True)
        if smoke:
            from local_smoke import smoke as check

            pub = x509.load_pem_x509_certificate(Path(cert).read_bytes()).public_key()
            der = pub.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
            check(
                origin,
                json.loads(account.read_text()),
                base64.b64encode(hashlib.sha256(der).digest()).decode(),
            )
            return
        while all(p.poll() is None for p in children):
            time.sleep(1)
        raise RuntimeError("A local service exited")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")

    def shutdown(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, shutdown)
    try:
        main(parser.parse_args().smoke)
    except KeyboardInterrupt:
        sys.exit(130)
