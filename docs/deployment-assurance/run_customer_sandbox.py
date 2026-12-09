"""Live local customer-boundary rehearsal using the frozen application source."""
import asyncio
import base64
import json
import os
import pwd
import secrets
import socket
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)

BASE = Path("/srv/workflo-m1-sandbox")
SOURCE = Path(os.environ.get("WORKFLO_SANDBOX_SOURCE", str(BASE / "source")))
PYTHON = BASE / "venv/bin/python"
CUSTOMER = Path("/var/lib/workflo-m1-rehearsal")
RUN = os.environ.get("WORKFLO_SANDBOX_RUN", "enterprise")
if not RUN.replace("-", "").isalnum():
    raise ValueError("invalid sandbox run name")
CANDIDATE = os.environ.get("WORKFLO_SANDBOX_CANDIDATE", "ab4cbcc247e043626ffeece2fe24ea501688e738")
EVIDENCE = CUSTOMER / f"{RUN}-evidence"
PRIVATE = CUSTOMER / f"{RUN}-private"
NODE = "workflo-m1-local-control-plane"
SEED = "docker.io/nginxinc/nginx-unprivileged@sha256:28d91bdce70ad09025ea901458fdd149259d8e05982ade79d4ef2c0d9470eb48"
UPDATE = "sha256:209331cfcaec00da781f5b8a38e0d1c0abd00cb2b51e6ad385a30abbbdb04e15"
SUITE = "sha256:0a0e7c17139d95b64ed603e5aa5ffb4e6f93909a28c305c36dc8e546b59c9088"


def run(*args, data=None, env=None, cwd=None):
    return subprocess.run([str(arg) for arg in args], input=data, env=env, cwd=cwd, capture_output=True,
                          check=True, timeout=120).stdout


def kubectl(*args):
    return run("docker", "exec", NODE, "kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", *args)


def save(path, value, uid=None):
    path.write_text(json.dumps(value, indent=2) if not isinstance(value, str) else value)
    path.chmod(0o600)
    if uid is not None:
        os.chown(path, uid, uid)


def add_environment_trust(bundle, cert):
    with bundle.open("ab") as trust_store:
        trust_store.write(b"\n" + cert.read_bytes())


def actor(name):
    try:
        return pwd.getpwnam(name).pw_uid
    except KeyError:
        run("useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", name)
        return pwd.getpwnam(name).pw_uid


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def spawn(user, args, env, log):
    output = log.open("wb")
    return subprocess.Popen(["runuser", "-u", user, "--", *map(str, args)], cwd=SOURCE / "apps/control-plane",
                            env=env, stdout=output, stderr=output)


async def main():
    # Import exclusively from the frozen source snapshot.
    sys.path[:0] = [str(SOURCE / "apps/control-plane")]
    import httpx
    from workflo_schema.contracts.assurance import (
        INTENT_DOMAIN,
        DeploymentContract,
        DeploymentIntent,
        DeploymentTarget,
        Enrollment,
        SignedDeploymentIntent,
    )
    from workflo_schema.contracts.common import format_utc_ms

    os.umask(0o077)
    EVIDENCE.mkdir(exist_ok=True, mode=0o700)
    PRIVATE.mkdir(exist_ok=True, mode=0o700)
    if (EVIDENCE / "admitted.json").exists():
        raise RuntimeError("Existing admitted rehearsal retained. Resume deliberately, do not resubmit blindly.")
    accounts = {name: actor(name) for name in ("m1-control", "m1-worker", "m1-observer", "m1-qa")}
    # Parent traversal is limited to these test service identities, and no signer directory is shared.
    CUSTOMER.chmod(0o711)
    PRIVATE.chmod(0o711)
    for name, uid in accounts.items():
        folder = PRIVATE / name
        folder.mkdir(exist_ok=True, mode=0o700)
        os.chown(folder, uid, uid)
    control = PRIVATE / "m1-control"
    owner_password, runtime_password = secrets.token_hex(24), secrets.token_hex(24)
    pgport, apiport = port(), port()
    pg_env = PRIVATE / "postgres.env"
    save(pg_env, f"POSTGRES_USER=workflo_schema\nPOSTGRES_PASSWORD={owner_password}\nPOSTGRES_DB=workflo\n")
    run("docker", "run", "-d", "--name", "workflo-postgres-" + RUN, "--restart", "no",
        "--env-file", pg_env, "-p", f"127.0.0.1:{pgport}:5432", "postgres:16")
    for _ in range(60):
        try:
            connection = await asyncpg.connect(host="127.0.0.1", port=pgport, user="workflo_schema",
                                               password=owner_password, database="workflo")
            await connection.close()
            break
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(1)
    owner_url = f"postgresql+asyncpg://workflo_schema:{owner_password}@127.0.0.1:{pgport}/workflo"
    runtime_url = f"postgresql+asyncpg://workflo_runtime:{runtime_password}@127.0.0.1:{pgport}/workflo"
    env = {**os.environ, "DATABASE_URL": owner_url}
    run(PYTHON, "-m", "app.db.bootstrap_schema", env=env, cwd=SOURCE / "apps/control-plane")
    db = await asyncpg.connect(host="127.0.0.1", port=pgport, user="workflo_schema",
                              password=owner_password, database="workflo")
    try:
        await db.execute(f"CREATE ROLE workflo_runtime LOGIN PASSWORD '{runtime_password}' NOSUPERUSER NOBYPASSRLS")
        await db.execute("GRANT USAGE ON SCHEMA public TO workflo_runtime")
        await db.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO workflo_runtime")
        await db.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO workflo_runtime")
    finally:
        await db.close()
    pg_env.unlink()
    cert, tlskey = control / "api.pem", control / "api-key.pem"
    run("openssl", "req", "-x509", "-newkey", "rsa:3072", "-sha256", "-nodes", "-days", "2",
        "-subj", "/CN=workflo-local", "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", tlskey, "-out", cert)
    for path in (cert, tlskey):
        os.chown(path, accounts["m1-control"], accounts["m1-control"])
    bundle = Path(run(PYTHON, "-c", "import certifi; print(certifi.where())").decode().strip())
    add_environment_trust(bundle, cert)
    env = {**os.environ, "DATABASE_URL": runtime_url, "RLS_ENABLED": "true",
           "MASTER_KEK_HEX": secrets.token_hex(32), "KEK_PROVIDER": "static", "REDIS_URL": "",
           "PYTHONPATH": str(SOURCE / "apps/control-plane")}
    api = spawn("m1-control", [PYTHON, "-m", "uvicorn", "app.main:create_app", "--factory",
                              "--host", "127.0.0.1", "--port", str(apiport),
                              "--ssl-keyfile", tlskey, "--ssl-certfile", cert], env, EVIDENCE / "api.log")
    processes = [api]
    results = {"candidate": CANDIDATE, "deployment_mutated": False}
    try:
        async with httpx.AsyncClient(base_url=f"https://127.0.0.1:{apiport}", verify=str(cert),
                                      timeout=20, trust_env=False) as client:
            for _ in range(40):
                try:
                    if (await client.get("/v1/health")).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(1)
            form = {"email": f"local-{secrets.token_hex(4)}@example.test",
                    "password": secrets.token_urlsafe(32)}
            response = await client.post("/v1/auth/signup", data=form)
            response.raise_for_status()
            project = response.json()["project_id"]
            browser = (await client.post("/v1/auth/login", data=form)).json()
            device = (await client.post("/oauth/device/authorize", data={
                "client_id": "workflo_cli", "scope": "workflo:runs:read workflo:receipts:read workflo:deployments:manage",
            })).json()
            approved = await client.post("/device", data={"user_code": device["user_code"],
                "action": "allow_operator", "access_token": browser["access_token"]})
            if "Authorization successful" not in approved.text:
                raise ValueError("operator authorization failed")
            token = await client.post("/oauth/token", data={
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": device["device_code"], "client_id": "workflo_cli",
            })
            token.raise_for_status()
            headers = {"Authorization": "Bearer " + token.json()["access_token"]}
            deployment = json.loads(kubectl("-n", "workflo-m1-demo", "get", "deployment", "workflo-m1-target", "-o", "json"))
            if deployment["spec"]["template"]["spec"]["containers"][0]["image"] != SEED:
                raise ValueError("retained target no longer has approved seed")
            save(EVIDENCE / "before.json", deployment)
            target = DeploymentTarget(cluster="kind-workflo-m1-local", namespace="workflo-m1-demo",
                                      deployment="workflo-m1-target", container="application", uid=deployment["metadata"]["uid"])
            contract = DeploymentContract(
                contract_id="customer-local", version=1, target=target,
                image_repository="docker.io/nginxinc/nginx-unprivileged", allowed_digests=(UPDATE,),
                observer_id="customer-observer", observation_seconds=900, require_qa_evidence=True,
                qa_producer_id="customer-qa", qa_suite_digest=SUITE,
            )
            enrollments = {}
            keys = {}
            for role, identity, osuser in (
                ("agent", "customer-agent", "m1-control"),
                ("observer", "customer-observer", "m1-observer"), ("qa_producer", "customer-qa", "m1-qa"),
            ):
                key = Ed25519PrivateKey.generate()
                keys[role] = key
                keyfile = PRIVATE / osuser / f"{role}.pem"
                save(keyfile, key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode(), accounts[osuser])
                timestamp = datetime.now(UTC)
                enrollment = Enrollment(
                    identity_id=identity, role=role, runtime="customer-sandbox", key_version=1,
                    public_key_hex=key.public_key().public_bytes_raw().hex(),
                    created_at=format_utc_ms(timestamp - timedelta(seconds=1)),
                    expires_at=format_utc_ms(timestamp + timedelta(hours=1)), contract_ids=(contract.contract_id,),
                )
                enrollments[role] = enrollment.model_dump(mode="json")
                response = await client.put(f"/v2/assurance/keys/{identity}/1",
                                            headers=headers, json=enrollment.model_dump(mode="json"))
                response.raise_for_status()
            response = await client.put("/v2/assurance/contracts/customer-local/1", headers=headers,
                                        json=contract.model_dump(mode="json"))
            response.raise_for_status()
            timestamp = datetime.now(UTC)
            intent = DeploymentIntent(
                project_id=project, agent_id="customer-agent", key_version=1,
                contract_id=contract.contract_id, contract_version=1, contract_digest=contract.digest(),
                target=target, image_digest=UPDATE, issued_at=format_utc_ms(timestamp),
                expires_at=format_utc_ms(timestamp + timedelta(minutes=3)), nonce=secrets.token_urlsafe(32),
                idempotency_key=secrets.token_urlsafe(32),
            )
            def signed(value):
                return SignedDeploymentIntent(intent=value,
                    signature=keys["agent"].sign(value.signing_bytes(INTENT_DOMAIN)).hex()).model_dump(mode="json")
            for label, packet, status in (
                ("altered-signature", {**signed(intent), "signature": "00" * 64}, 401),
                ("wrong-image", signed(intent.model_copy(update={"image_digest": "sha256:" + "f" * 64})), 403),
                ("wrong-target", signed(intent.model_copy(update={"target": target.model_copy(update={"uid": "foreign"})})), 403),
            ):
                response = await client.post("/v2/assurance/actions", json=packet)
                assert response.status_code == status, (label, response.status_code)
                results[label] = status
            admitted = await client.post("/v2/assurance/actions", json=signed(intent))
            admitted.raise_for_status()
            action_id = admitted.json()["action_id"]
            save(EVIDENCE / "admitted.json", admitted.json())
            replay = await client.post("/v2/assurance/actions", json=signed(intent))
            assert replay.status_code == 200 and replay.json()["action_id"] == action_id
            results["idempotent_replay"] = "PASS"
            for osuser in ("m1-worker", "m1-observer", "m1-qa"):
                save(PRIVATE / osuser / "contract.json", contract.model_dump(mode="json"), accounts[osuser])
                save(PRIVATE / osuser / "target.json", target.model_dump(mode="json"), accounts[osuser])
                save(PRIVATE / osuser / "intent.json", intent.model_dump(mode="json"), accounts[osuser])
                save(PRIVATE / osuser / "api.pem", cert.read_text(), accounts[osuser])
            kubeconfig = json.loads(run("docker", "exec", NODE, "kubectl", "--kubeconfig=/etc/kubernetes/admin.conf",
                                       "config", "view", "--raw", "-o", "json"))
            cluster = kubeconfig["clusters"][0]["cluster"]
            node_info = json.loads(run("docker", "inspect", NODE))[0]
            address = node_info["NetworkSettings"]["Networks"]["kind"]["IPAddress"]
            endpoint = cluster["server"].replace(NODE, address)
            for osuser, sa in (("m1-worker", "m1-mutator"), ("m1-observer", "m1-observer")):
                token_bytes = kubectl("-n", "workflo-m1-demo", "create", "token", sa, "--duration=30m")
                save(PRIVATE / osuser / "kube-token", token_bytes.decode().strip(), accounts[osuser])
                save(PRIVATE / osuser / "kube-ca.pem",
                     base64.b64decode(cluster["certificate-authority-data"]).decode(), accounts[osuser])
            observer = PRIVATE / "m1-observer"
            observer_env = {**os.environ, "SSL_CERT_FILE": str(observer / "api.pem")}
            processes.append(spawn("m1-observer", [PYTHON, "-m", "workflo_worker_host.deployment_observer",
                "--project", project, "--key-version", "1", "--control-plane", f"https://127.0.0.1:{apiport}",
                "--kubernetes", endpoint, "--contract", observer / "contract.json",
                "--token-file", observer / "kube-token", "--ca-file", observer / "kube-ca.pem",
                "--private-key", observer / "observer.pem"], observer_env, EVIDENCE / "observer.log"))
            worker = PRIVATE / "m1-worker"
            processes.append(spawn("m1-worker", [PYTHON, "-m", "app.services.deployment_worker",
                "--project", project, "--worker-id", "customer-worker", "--endpoint", endpoint,
                "--target", worker / "target.json", "--token-file", worker / "kube-token",
                "--ca-file", worker / "kube-ca.pem"], env, EVIDENCE / "worker.log"))
            for _ in range(60):
                response = await client.get(f"/v2/assurance/actions/{action_id}", headers=headers)
                response.raise_for_status()
                action = response.json()
                if action.get("observation"):
                    break
                await asyncio.sleep(2)
            save(EVIDENCE / "observed.json", action)
            if not action.get("observation"):
                raise ValueError("independent observer did not establish live effect")
            results["deployment_mutated"] = True
            results["action_id"] = action_id
            save(EVIDENCE / "public-enrollments.json", enrollments)
            save(EVIDENCE / "run-summary.json", results)
            # Preserve API session privately for the supervised QA, signer and live-browser continuation.
            save(control / "session.json", {"headers": headers, "api": f"https://127.0.0.1:{apiport}",
                                           "action_id": action_id, "project_id": project}, accounts["m1-control"])
            save(EVIDENCE / "contract.json", contract.model_dump(mode="json"))
            save(EVIDENCE / "intent.json", intent.model_dump(mode="json"))
            print(json.dumps(results, indent=2))
            # Keep services alive for continuation. Parent remains supervisor.
            await asyncio.sleep(600)
    finally:
        for process in reversed(processes):
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    asyncio.run(main())
