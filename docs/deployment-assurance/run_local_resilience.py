"""Supervise real M1 resilience cases on the retained local customer sandbox.

No application monkeypatches, fake observations, altered clocks or synthetic receipts.
All fault gates and fixture mutations are explicit public scenario evidence.
"""

import asyncio
import base64
import hashlib
import json
import os
import pwd
import secrets
import signal
import ssl
import subprocess
import sys
import time
import urllib.request
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)

SOURCE = Path("/srv/workflo-m1-sandbox/repair-source")
sys.path.insert(0, str(SOURCE / "apps/control-plane"))
import finish_customer_sandbox as publisher
import prepare_rehearsal
import qualify_customer_publisher as custody
import run_customer_sandbox as helper
from sandbox_isolation.deployment_receipt import DeploymentTrust
from workflo_schema.contracts.assurance import (
    INTENT_DOMAIN,
    DeploymentContract,
    DeploymentIntent,
    DeploymentTarget,
    Enrollment,
    SignedDeploymentIntent,
)
from workflo_schema.contracts.common import format_utc_ms

ROOT = Path("/var/lib/workflo-m1-rehearsal")
RUN = os.environ.get("WORKFLO_RESILIENCE_RUN", "resilience04")
if not RUN.isalnum() or not RUN.startswith("resilience"):
    raise ValueError("Invalid resilience run identifier")
PRIVATE = ROOT / (RUN + "-private")
EVIDENCE = ROOT / (RUN + "-evidence")
TOOLS = Path(__file__).parent
NODE = helper.NODE
NS = "workflo-m1-resilience"
NAME = prepare_rehearsal.DEPLOYMENT
PYTHON = str(helper.PYTHON)
CANDIDATE = "905b9b4a208ba747fbdab4560ef9f5f832ace8c1"
FINGERPRINT = "c8b866fb30a032ae1a6164d26d2becd629fd35217a6102c695d304e383e2fcc1"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def save(path, body, uid=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    helper.save(path, body, uid)


def command(*args, check=True, **kwargs):
    return subprocess.run(
        list(map(str, args)), capture_output=True, check=check, timeout=120, **kwargs
    )


def kube(*args):
    return helper.kubectl(*args)


def deployment():
    return json.loads(kube("-n", NS, "get", "deployment", NAME, "-o", "json"))


class Campaign:
    def __init__(self):
        self.processes = []
        self.results = []
        self.secrets = []
        self.signer_accessor = None
        self.namespace_created = False
        self.owns_run = False

    def spawn(self, user, args, env, log):
        with log.open("wb") as output:
            process = subprocess.Popen(
                ["runuser", "-u", user, "--", *map(str, args)],
                cwd=SOURCE / "apps/control-plane",
                env=env,
                stdout=output,
                stderr=output,
                start_new_session=True,
            )
        self.processes.append(process)
        return process

    def stop(self, process, crash=False):
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL if crash else signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=10)

    def vault(self, path, body=None):
        base = ROOT / "customer-signer"
        bootstrap = json.loads((base / "private/bootstrap.json").read_text())
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(
                context=ssl.create_default_context(
                    cafile=str(base / "config/server.pem")
                )
            ),
        )
        req = urllib.request.Request(
            "https://127.0.0.1:18200/v1/" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "X-Vault-Token": bootstrap["root_token"],
                "Content-Type": "application/json",
            },
        )
        with opener.open(req, timeout=10) as response:
            data = response.read()
            return json.loads(data) if data else {}

    async def setup(self):
        os.umask(0o077)
        require(
            not EVIDENCE.exists() and not PRIVATE.exists(),
            "Campaign directories already exist; preserve and inspect, never overwrite.",
        )
        EVIDENCE.mkdir(mode=0o700)
        PRIVATE.mkdir(mode=0o711)
        PRIVATE.chmod(0o711)
        self.owns_run = True
        ROOT.chmod(0o711)
        self.accounts = {
            name: helper.actor(name)
            for name in ["m1-control", "m1-worker", "m1-observer", "m1-qa"]
        }
        for name, uid in self.accounts.items():
            directory = PRIVATE / name
            directory.mkdir(mode=0o700)
            os.chown(directory, uid, uid)
        archive = Path(
            "/mnt/c/Users/21330/OneDrive/Documents/Workflo/.cache-m1/m1-live-rehearsal/workflo-905b9b4.zip"
        )
        checked = 0
        with zipfile.ZipFile(archive) as source:
            require(
                source.comment.decode() == CANDIDATE,
                "Candidate archive identity mismatch",
            )
            for name in source.namelist():
                if name.endswith(".py") and name.startswith(
                    ("apps/control-plane/", "worker/", "packages/")
                ):
                    require(
                        (SOURCE / name).read_bytes() == source.read(name),
                        "Extracted source differs: " + name,
                    )
                    checked += 1
        save(
            EVIDENCE / "source.json",
            {
                "commit": CANDIDATE,
                "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                "verified_python_files": checked,
                "cloud_resources_created": 0,
            },
        )
        node = json.loads(command("docker", "inspect", NODE).stdout)[0]
        require(
            node["Id"]
            == "d9d6588c2679ef040b721fc00099d0ce99d9c19e292f7a392ad9f2eb721dfba4",
            "Unexpected retained cluster identity",
        )
        command("docker", "start", NODE, "workflo-customer-vault")
        for attempt in range(40):
            ready = await asyncio.to_thread(
                command,
                "docker",
                "exec",
                NODE,
                "kubectl",
                "--kubeconfig=/etc/kubernetes/admin.conf",
                "get",
                "--raw=/readyz",
                "--request-timeout=3s",
                check=False,
            )
            if ready.returncode == 0:
                break
            if attempt == 39:
                raise RuntimeError("Retained Kubernetes API did not become ready")
            await asyncio.sleep(2)
        await asyncio.to_thread(
            kube, "wait", "--for=condition=Ready", "node/" + NODE, "--timeout=120s"
        )
        base = ROOT / "customer-signer"
        bootstrap = json.loads((base / "private/bootstrap.json").read_text())
        self.secrets.extend([bootstrap["root_token"], *bootstrap["unseal_keys_b64"]])
        for attempt in range(30):
            try:
                require(
                    not self.vault(
                        "sys/unseal", {"key": bootstrap["unseal_keys_b64"][0]}
                    )["sealed"],
                    "Vault sealed",
                )
                break
            except OSError:
                if attempt == 29:
                    raise
                await asyncio.sleep(1)
        metadata = self.vault("transit/keys/m1-receipt")["data"]
        fingerprint = hashlib.sha256(
            base64.b64decode(metadata["keys"]["1"]["public_key"])
        ).hexdigest()
        require(
            fingerprint == FINGERPRINT
            and not metadata["exportable"]
            and not metadata["allow_plaintext_backup"],
            "Customer key custody mismatch",
        )
        identity = self.vault(
            "auth/token/create",
            {
                "policies": ["m1-sign-only"],
                "no_default_policy": True,
                "ttl": "1h",
                "explicit_max_ttl": "1h",
            },
        )["auth"]
        self.signer_accessor = identity["accessor"]
        self.secrets.append(identity["client_token"])
        token = base / "private/signer-token"
        token.write_text(identity["client_token"])
        token.chmod(0o600)
        save(
            EVIDENCE / "signer-identity.json",
            {
                "public_fingerprint": fingerprint,
                "accessor": identity["accessor"],
                "policies": identity["policies"],
                "lease_seconds": identity["lease_duration"],
                "existing_key_reused": True,
            },
        )
        prepare_rehearsal.NAMESPACE = NS
        prepare_rehearsal.CANDIDATE = CANDIDATE
        manifest = prepare_rehearsal.render(helper.SEED, 8080)
        absent = command(
            "docker",
            "exec",
            NODE,
            "kubectl",
            "--kubeconfig=/etc/kubernetes/admin.conf",
            "get",
            "namespace",
            NS,
            check=False,
        )
        require(
            absent.returncode != 0 and b"NotFound" in absent.stderr,
            "Disposable namespace already exists",
        )
        save(EVIDENCE / "fixture-manifest.json", manifest)
        command(
            "docker",
            "exec",
            "-i",
            NODE,
            "kubectl",
            "--kubeconfig=/etc/kubernetes/admin.conf",
            "apply",
            "-f",
            "-",
            input=json.dumps(manifest).encode(),
        )
        self.namespace_created = True
        await asyncio.to_thread(
            kube, "-n", NS, "rollout", "status", "deployment/" + NAME, "--timeout=120s"
        )
        self.initial = deployment()
        save(EVIDENCE / "initial-target.json", self.initial)
        self.target = DeploymentTarget(
            cluster="kind-workflo-m1-local",
            namespace=NS,
            deployment=NAME,
            container="application",
            uid=self.initial["metadata"]["uid"],
        )
        cluster = json.loads(kube("config", "view", "--raw", "-o", "json"))["clusters"][
            0
        ]["cluster"]
        address = json.loads(command("docker", "inspect", NODE).stdout)[0][
            "NetworkSettings"
        ]["Networks"]["kind"]["IPAddress"]
        self.kube_endpoint = cluster["server"].replace(NODE, address)
        for user, sa in [("m1-worker", "m1-mutator"), ("m1-observer", "m1-observer")]:
            token = (
                kube("-n", NS, "create", "token", sa, "--duration=1h").decode().strip()
            )
            self.secrets.append(token)
            save(PRIVATE / user / "kube-token", token, self.accounts[user])
            save(
                PRIVATE / user / "kube-ca.pem",
                base64.b64decode(cluster["certificate-authority-data"]).decode(),
                self.accounts[user],
            )
        owner_password, runtime_password = secrets.token_hex(24), secrets.token_hex(24)
        self.secrets.extend([owner_password, runtime_password])
        pgport, self.apiport = helper.port(), helper.port()
        pg_env = PRIVATE / "postgres.env"
        save(
            pg_env,
            f"POSTGRES_USER=workflo_schema\nPOSTGRES_PASSWORD={owner_password}\nPOSTGRES_DB=workflo\n",
        )
        command(
            "docker",
            "run",
            "-d",
            "--name",
            "workflo-postgres-" + RUN,
            "--restart",
            "no",
            "--env-file",
            pg_env,
            "-p",
            f"127.0.0.1:{pgport}:5432",
            "postgres:16",
        )
        pg_env.unlink()
        for attempt in range(50):
            try:
                db = await asyncpg.connect(
                    host="127.0.0.1",
                    port=pgport,
                    user="workflo_schema",
                    password=owner_password,
                    database="workflo",
                )
                await db.close()
                break
            except (OSError, asyncpg.PostgresError):
                if attempt == 49:
                    raise
                await asyncio.sleep(1)
        owner_url = f"postgresql+asyncpg://workflo_schema:{owner_password}@127.0.0.1:{pgport}/workflo"
        runtime_url = f"postgresql+asyncpg://workflo_runtime:{runtime_password}@127.0.0.1:{pgport}/workflo"
        env = {**os.environ, "DATABASE_URL": owner_url}
        command(
            PYTHON,
            "-m",
            "app.db.bootstrap_schema",
            env=env,
            cwd=SOURCE / "apps/control-plane",
        )
        db = await asyncpg.connect(
            host="127.0.0.1",
            port=pgport,
            user="workflo_schema",
            password=owner_password,
            database="workflo",
        )
        try:
            await db.execute(
                f"CREATE ROLE workflo_runtime LOGIN PASSWORD '{runtime_password}' NOSUPERUSER NOBYPASSRLS"
            )
            await db.execute("GRANT USAGE ON SCHEMA public TO workflo_runtime")
            await db.execute(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO workflo_runtime"
            )
            await db.execute(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO workflo_runtime"
            )
        finally:
            await db.close()
        self.runtime_url = runtime_url
        self.cert, self.tlskey = (
            PRIVATE / "m1-control/api.pem",
            PRIVATE / "m1-control/api-key.pem",
        )
        command(
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:3072",
            "-sha256",
            "-nodes",
            "-days",
            "2",
            "-subj",
            "/CN=workflo-resilience",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            self.tlskey,
            "-out",
            self.cert,
        )
        for path in [self.cert, self.tlskey]:
            os.chown(path, self.accounts["m1-control"], self.accounts["m1-control"])
        bundle = Path(
            command(PYTHON, "-c", "import certifi; print(certifi.where())")
            .stdout.decode()
            .strip()
        )
        helper.add_environment_trust(bundle, self.cert)
        self.env = {
            **os.environ,
            "DATABASE_URL": runtime_url,
            "RLS_ENABLED": "true",
            "MASTER_KEK_HEX": secrets.token_hex(32),
            "KEK_PROVIDER": "static",
            "REDIS_URL": "",
            "PYTHONPATH": str(SOURCE / "apps/control-plane"),
        }
        self.secrets.append(self.env["MASTER_KEK_HEX"])
        self.spawn(
            "m1-control",
            [
                PYTHON,
                "-m",
                "uvicorn",
                "app.main:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.apiport),
                "--ssl-keyfile",
                self.tlskey,
                "--ssl-certfile",
                self.cert,
            ],
            self.env,
            EVIDENCE / "api.log",
        )
        self.api = f"https://127.0.0.1:{self.apiport}"
        self.client = httpx.AsyncClient(
            base_url=self.api, verify=str(self.cert), trust_env=False, timeout=20
        )
        for attempt in range(50):
            try:
                if (await self.client.get("/v1/health")).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if attempt == 49:
                raise RuntimeError("API readiness failed")
            await asyncio.sleep(1)
        form = {
            "email": "resilience-" + secrets.token_hex(5) + "@example.test",
            "password": secrets.token_urlsafe(32),
        }
        self.secrets.append(form["password"])
        account = await self.client.post("/v1/auth/signup", data=form)
        account.raise_for_status()
        self.project = account.json()["project_id"]
        browser = (await self.client.post("/v1/auth/login", data=form)).json()
        device = (
            await self.client.post(
                "/oauth/device/authorize",
                data={
                    "client_id": "workflo_cli",
                    "scope": "workflo:runs:read workflo:receipts:read workflo:deployments:manage",
                },
            )
        ).json()
        approval = await self.client.post(
            "/device",
            data={
                "user_code": device["user_code"],
                "action": "allow_operator",
                "access_token": browser["access_token"],
            },
        )
        require(
            "Authorization successful" in approval.text, "Operator authorization failed"
        )
        response = await self.client.post(
            "/oauth/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": device["device_code"],
                "client_id": "workflo_cli",
            },
        )
        response.raise_for_status()
        self.headers = {"Authorization": "Bearer " + response.json()["access_token"]}
        self.secrets.extend(
            [
                browser["access_token"],
                response.json()["access_token"],
                response.json().get("refresh_token", ""),
            ]
        )
        save(
            PRIVATE / "runtime.json",
            {
                "env": self.env,
                "api": self.api,
                "headers": self.headers,
                "project_id": self.project,
            },
        )
        command(
            "install",
            "-m",
            "700",
            TOOLS / "customer_qa_broker.py",
            "/usr/local/libexec/workflo-m1-qa-broker",
        )
        sudoers = Path("/etc/sudoers.d/workflo-m1-qa")
        require(not sudoers.exists(), "Unexpected pre-existing QA delegation")
        sudoers.write_text(
            "m1-qa ALL=(root) NOPASSWD: /usr/local/libexec/workflo-m1-qa-broker\n"
        )
        sudoers.chmod(0o440)
        command("visudo", "-cf", sudoers)
        require(
            hashlib.sha256((TOOLS / "demo_nginx_qa.py").read_bytes()).hexdigest()
            == helper.SUITE.split(":")[1],
            "Approved suite changed",
        )
        command(
            "install",
            "-m",
            "555",
            TOOLS / "demo_nginx_qa.py",
            "/srv/workflo-m1-sandbox/demo-nginx-qa",
        )
        print(
            "Campaign ready: verified source, existing customer key, fresh forced-RLS database and bounded disposable target.",
            flush=True,
        )

    async def get_action(self, action):
        response = await self.client.get(
            "/v2/assurance/actions/" + action, headers=self.headers
        )
        response.raise_for_status()
        return response.json()

    async def wait_for(self, action, predicate, seconds=150):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            value = await self.get_action(action)
            if predicate(value):
                return value
            await asyncio.sleep(0.5)
        raise RuntimeError("Action condition timed out: " + action)

    def reset(self):
        current = deployment()
        require(current["metadata"]["uid"] == self.target.uid, "Target UID changed")
        patch = [
            {"op": "test", "path": "/metadata/uid", "value": self.target.uid},
            {
                "op": "test",
                "path": "/metadata/resourceVersion",
                "value": current["metadata"]["resourceVersion"],
            },
            {
                "op": "replace",
                "path": "/spec/template",
                "value": self.initial["spec"]["template"],
            },
        ]
        if (
            current["metadata"]
            .get("annotations", {})
            .get("workflo.dev/deployment-action")
        ):
            patch.append(
                {
                    "op": "remove",
                    "path": "/metadata/annotations/workflo.dev~1deployment-action",
                }
            )
        kube(
            "-n",
            NS,
            "patch",
            "deployment",
            NAME,
            "--type=json",
            "-p",
            json.dumps(patch),
        )
        kube("-n", NS, "rollout", "status", "deployment/" + NAME, "--timeout=120s")

    def start_observer(self, folder, contract_path):
        return self.spawn(
            "m1-observer",
            [
                PYTHON,
                "-m",
                "workflo_worker_host.deployment_observer",
                "--project",
                self.project,
                "--key-version",
                "1",
                "--control-plane",
                self.api,
                "--kubernetes",
                self.kube_endpoint,
                "--contract",
                contract_path,
                "--token-file",
                PRIVATE / "m1-observer/kube-token",
                "--ca-file",
                PRIVATE / "m1-observer/kube-ca.pem",
                "--private-key",
                folder / "observer.pem",
            ],
            os.environ.copy(),
            folder / "observer.log",
        )

    def start_worker(self, folder, target_path, endpoint=None, ca=None, number=1):
        worker_scope = PRIVATE / "m1-worker" / target_path.parent.name
        worker_scope.mkdir(mode=0o700, exist_ok=True)
        os.chown(worker_scope, self.accounts["m1-worker"], self.accounts["m1-worker"])
        save(
            worker_scope / "target.json",
            target_path.read_text(),
            self.accounts["m1-worker"],
        )
        return self.spawn(
            "m1-worker",
            [
                PYTHON,
                "-m",
                "app.services.deployment_worker",
                "--project",
                self.project,
                "--worker-id",
                "resilience-worker-" + str(number),
                "--endpoint",
                endpoint or self.kube_endpoint,
                "--target",
                worker_scope / "target.json",
                "--token-file",
                PRIVATE / "m1-worker/kube-token",
                "--ca-file",
                ca or PRIVATE / "m1-worker/kube-ca.pem",
            ],
            self.env,
            folder / ("worker-" + str(number) + ".log"),
        )

    async def qa(self, name, action, contract_path, intent_path, qa_folder):
        result = await asyncio.to_thread(
            command,
            "runuser",
            "-u",
            "m1-qa",
            "--",
            "env",
            "PATH=/srv/workflo-m1-sandbox/qa-bin:/usr/bin:/bin",
            PYTHON,
            "-m",
            "workflo_worker_host.deployment_qa",
            "--contract",
            contract_path,
            "--intent",
            intent_path,
            "--action-id",
            action,
            "--suite",
            "/srv/workflo-m1-sandbox/demo-nginx-qa",
            "--key",
            qa_folder / "qa_producer.pem",
            "--key-version",
            "1",
            "--report",
            qa_folder / "report.json",
            "--packet",
            qa_folder / "packet.json",
            "--control-plane",
            self.api,
            check=False,
        )
        save(
            EVIDENCE / name / "qa-process.json",
            {
                "exit": result.returncode,
                "stdout": result.stdout.decode(),
                "stderr": result.stderr.decode(),
            },
        )
        require(result.returncode == 0, "Independent QA failed in " + name)
        (EVIDENCE / name / "qa-report.json").write_bytes(
            (qa_folder / "report.json").read_bytes()
        )
        (EVIDENCE / name / "qa-packet.json").write_bytes(
            (qa_folder / "packet.json").read_bytes()
        )

    async def receipt(self, name, action, contract, enrollments, success):
        folder = EVIDENCE / name
        response = await self.client.get(
            "/v2/assurance/actions/" + action + "/signing-evidence",
            headers=self.headers,
        )
        receipt_response = await self.client.get(
            "/v2/assurance/actions/" + action + "/receipt", headers=self.headers
        )
        require(
            receipt_response.status_code == 404,
            "Unpublished receipt unexpectedly available",
        )
        if response.status_code != 200:
            require(not success, "Successful action has no signing evidence")
            return {
                "issued": False,
                "evidence_http": response.status_code,
                "receipt_http": receipt_response.status_code,
            }
        (folder / "signing-evidence.json").write_bytes(response.content)
        trust = DeploymentTrust(
            project_id=self.project, contract_digest=contract.digest(), **enrollments
        )
        (folder / "trust.json").write_text(trust.model_dump_json())
        custody.EVIDENCE = folder
        publisher.EVIDENCE = folder
        publisher.PRIVATE = PRIVATE
        output = folder / "published"
        custody.prepare_boundary(output)
        # Root campaign directory contains only public evidence; publisher can traverse it.
        account = pwd.getpwnam("m1-publisher")
        os.chown(EVIDENCE, 0, account.pw_gid)
        EVIDENCE.chmod(0o750)
        receipt = output / (action + ".json")
        args = [
            "--evidence",
            str(folder / "signing-evidence.json"),
            "--trust",
            str(folder / "trust.json"),
            "--public-key",
            str(ROOT / "private/public.pem"),
            "--receipt",
            str(receipt),
            "--qa-report",
            str(folder / "qa-report.json"),
        ]
        result = await asyncio.to_thread(
            publisher.service,
            ["sign", *args, "--sign-command", str(ROOT / "private/sign-message")],
            "workflo-resilience-" + name,
            False,
            output,
        )
        (folder / "publisher.txt").write_bytes(result.stdout + result.stderr)
        if not success:
            require(
                result.returncode != 0 and not receipt.exists(),
                "Non-successful rollout was signed",
            )
            return {
                "issued": False,
                "publisher_exit": result.returncode,
                "receipt_http": 404,
            }
        require(
            result.returncode == 0 and receipt.exists(),
            "Customer receipt publication failed",
        )
        verified = await asyncio.to_thread(
            publisher.service,
            ["verify", *args],
            "workflo-resilience-offline-" + name,
            True,
            output,
        )
        (folder / "offline-verify.txt").write_bytes(verified.stdout + verified.stderr)
        require(verified.returncode == 0, "Offline receipt verification failed")
        return {
            "issued": True,
            "publisher_exit": 0,
            "offline_exit": 0,
            "network_disabled": True,
            "sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
            "signer_fingerprint": FINGERPRINT,
        }

    async def scenario(self, name, mode):
        print("START " + name, flush=True)
        folder = EVIDENCE / name
        folder.mkdir(mode=0o700)
        await asyncio.to_thread(self.reset)
        save(folder / "before.json", deployment())
        contract = DeploymentContract(
            contract_id=name,
            version=1,
            target=self.target,
            image_repository="docker.io/nginxinc/nginx-unprivileged",
            allowed_digests=(helper.UPDATE,),
            observer_id=name + "-observer",
            observation_seconds=90
            if mode in ["before", "permanent", "failed"]
            else 180,
            require_qa_evidence=True,
            qa_producer_id=name + "-qa",
            qa_suite_digest=helper.SUITE,
        )
        enrollments = {}
        keys = {}
        actors = {}
        for role, user in [
            ("agent", "m1-control"),
            ("observer", "m1-observer"),
            ("qa_producer", "m1-qa"),
        ]:
            actor_folder = PRIVATE / user / name
            actor_folder.mkdir(mode=0o700)
            os.chown(actor_folder, self.accounts[user], self.accounts[user])
            actors[role] = actor_folder
            key = Ed25519PrivateKey.generate()
            keys[role] = key
            save(
                actor_folder / (role + ".pem"),
                key.private_bytes(
                    Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()
                ).decode(),
                self.accounts[user],
            )
            now = datetime.now(UTC)
            identity = (
                name
                + "-"
                + {"agent": "agent", "observer": "observer", "qa_producer": "qa"}[role]
            )
            enrollment = Enrollment(
                identity_id=identity,
                role=role,
                runtime="customer-local-resilience",
                key_version=1,
                public_key_hex=key.public_key().public_bytes_raw().hex(),
                created_at=format_utc_ms(now - timedelta(seconds=1)),
                expires_at=format_utc_ms(now + timedelta(hours=1)),
                contract_ids=(name,),
            )
            response = await self.client.put(
                "/v2/assurance/keys/" + identity + "/1",
                headers=self.headers,
                json=enrollment.model_dump(mode="json"),
            )
            response.raise_for_status()
            enrollments[role] = enrollment
            save(
                actor_folder / "contract.json",
                contract.model_dump(mode="json"),
                self.accounts[user],
            )
            save(
                actor_folder / "target.json",
                self.target.model_dump(mode="json"),
                self.accounts[user],
            )
        response = await self.client.put(
            "/v2/assurance/contracts/" + name + "/1",
            headers=self.headers,
            json=contract.model_dump(mode="json"),
        )
        response.raise_for_status()
        save(folder / "contract.json", contract.model_dump(mode="json"))
        save(
            folder / "public-enrollments.json",
            {
                role: value.model_dump(mode="json")
                for role, value in enrollments.items()
            },
        )
        observer = None
        if mode in ["transient", "permanent"]:
            observer = self.start_observer(
                actors["observer"], actors["observer"] / "contract.json"
            )
            await asyncio.sleep(4)
            require(observer.poll() is None, "Observer failed before outage injection")
            self.stop(observer, crash=True)
            save(
                folder / "observer-outage.json",
                {
                    "signal": "SIGKILL",
                    "exit": observer.returncode,
                    "before_admission": True,
                },
            )
            observer = None
        now = datetime.now(UTC)
        intent = DeploymentIntent(
            project_id=self.project,
            agent_id=enrollments["agent"].identity_id,
            key_version=1,
            contract_id=name,
            contract_version=1,
            contract_digest=contract.digest(),
            target=self.target,
            image_digest=helper.UPDATE,
            issued_at=format_utc_ms(now),
            expires_at=format_utc_ms(now + timedelta(minutes=3)),
            nonce=secrets.token_urlsafe(32),
            idempotency_key=secrets.token_urlsafe(32),
        )
        packet = SignedDeploymentIntent(
            intent=intent,
            signature=keys["agent"].sign(intent.signing_bytes(INTENT_DOMAIN)).hex(),
        )
        admitted = await self.client.post(
            "/v2/assurance/actions", json=packet.model_dump(mode="json")
        )
        admitted.raise_for_status()
        action = admitted.json()["action_id"]
        save(folder / "admitted.json", admitted.json())
        if mode in ["transient", "permanent"]:
            outage_start = await self.get_action(action)
            require(
                outage_start["observer"]["last_seen_at"] is not None,
                "Observer heartbeat was not persisted before the outage",
            )
            save(folder / "heartbeat-before-outage.json", outage_start["observer"])
        for role, user in [
            ("agent", "m1-control"),
            ("observer", "m1-observer"),
            ("qa_producer", "m1-qa"),
        ]:
            save(
                actors[role] / "intent.json",
                intent.model_dump(mode="json"),
                self.accounts[user],
            )
        proxy = None
        endpoint, ca = None, None
        if mode in ["before", "after"]:
            gate = PRIVATE / ("gate-" + name)
            gate.mkdir(mode=0o700)
            proxyport = helper.port()
            config = {
                "upstream": self.kube_endpoint,
                "ca": str(PRIVATE / "m1-worker/kube-ca.pem"),
                "path": f"/apis/apps/v1/namespaces/{NS}/deployments/{NAME}",
                "port": proxyport,
                "cert": str(self.cert),
                "key": str(self.tlskey),
                "trace": str(gate / "trace.jsonl"),
                "marker": str(gate / "marker"),
                "release": str(gate / "release"),
                "ready": str(gate / "ready"),
                "gate_method": "GET" if mode == "before" else "PATCH",
            }
            save(gate / "config.json", config)
            proxy = self.spawn(
                "root",
                [PYTHON, TOOLS / "resilience_kube_proxy.py", gate / "config.json"],
                os.environ.copy(),
                gate / "proxy.log",
            )
            for _ in range(100):
                if (gate / "ready").exists():
                    break
                require(proxy.poll() is None, "Fault proxy exited")
                await asyncio.sleep(0.1)
            require((gate / "ready").exists(), "Fault proxy not ready")
            endpoint = f"https://127.0.0.1:{proxyport}"
            ca = actors["agent"] / "api-ca.pem"
            save(
                PRIVATE / "m1-worker" / ("proxy-ca-" + name + ".pem"),
                self.cert.read_text(),
                self.accounts["m1-worker"],
            )
            ca = PRIVATE / "m1-worker" / ("proxy-ca-" + name + ".pem")
        worker = self.start_worker(
            actors["agent"], actors["agent"] / "target.json", endpoint, ca
        )
        if mode in ["before", "after"]:
            for _ in range(200):
                if (gate / "marker").exists():
                    break
                require(worker.poll() is None, "Worker exited before crash boundary")
                await asyncio.sleep(0.05)
            require((gate / "marker").exists(), "Crash boundary was not reached")
            at_crash = await self.get_action(action)
            require(
                at_crash["phase"] == "executing" and at_crash["execution"] is None,
                "Crash did not precede acknowledgement",
            )
            self.stop(worker, crash=True)
            snapshot = deployment()
            expected = (
                helper.SEED
                if mode == "before"
                else contract.image_repository + "@" + helper.UPDATE
            )
            require(
                snapshot["spec"]["template"]["spec"]["containers"][0]["image"]
                == expected,
                "Unexpected mutation at crash boundary",
            )
            save(
                folder / "crash.json",
                {
                    "signal": "SIGKILL",
                    "process_exit": worker.returncode,
                    "boundary": mode,
                    "phase_at_crash": at_crash["phase"],
                    "execution_at_crash": at_crash["execution"],
                    "live_image_at_crash": expected,
                    "live_action_marker": snapshot["metadata"]
                    .get("annotations", {})
                    .get("workflo.dev/deployment-action"),
                },
            )
            save(folder / "target-at-crash.json", snapshot)
            (gate / "release").write_text(
                "release withheld reply after process termination"
            )
            print(
                name
                + ": actual worker killed; waiting for the unmodified 30-second lease.",
                flush=True,
            )
            await asyncio.sleep(32)
            worker = self.start_worker(
                actors["agent"], actors["agent"] / "target.json", endpoint, ca, 2
            )
        executed = await self.wait_for(
            action, lambda value: value["execution"] is not None
        )
        save(folder / "executed.json", executed)
        if mode == "failed":
            retries = []
            for attempt in range(6):
                current = deployment()
                require(
                    current["metadata"]["uid"] == self.target.uid,
                    "Fault target UID changed",
                )
                patch = [
                    {"op": "test", "path": "/metadata/uid", "value": self.target.uid},
                    {
                        "op": "test",
                        "path": "/metadata/resourceVersion",
                        "value": current["metadata"]["resourceVersion"],
                    },
                    {
                        "op": "test",
                        "path": "/spec/template/spec/containers/0/name",
                        "value": "application",
                    },
                    {"op": "add", "path": "/spec/progressDeadlineSeconds", "value": 15},
                    {
                        "op": "replace",
                        "path": "/spec/template/spec/containers/0/readinessProbe",
                        "value": {
                            "httpGet": {"port": 8080, "path": "/workflo-m1-missing"},
                            "periodSeconds": 1,
                            "timeoutSeconds": 1,
                            "failureThreshold": 1,
                        },
                    },
                ]
                try:
                    kube(
                        "-n",
                        NS,
                        "patch",
                        "deployment",
                        NAME,
                        "--type=json",
                        "-p",
                        json.dumps(patch),
                    )
                    break
                except subprocess.CalledProcessError:
                    fresh = deployment()
                    require(
                        fresh["metadata"]["uid"] == self.target.uid,
                        "Fault target identity changed during retry",
                    )
                    require(
                        fresh["metadata"]["resourceVersion"]
                        != current["metadata"]["resourceVersion"],
                        "Fault patch rejected without a concurrent resource update",
                    )
                    retries.append(
                        {
                            "rejected_resource_version": current["metadata"][
                                "resourceVersion"
                            ],
                            "fresh_resource_version": fresh["metadata"][
                                "resourceVersion"
                            ],
                        }
                    )
                    if attempt == 5:
                        raise
                    await asyncio.sleep(0.1)
            save(
                folder / "fault-injection.json",
                {
                    "scope": "only disposable target",
                    "patch": patch,
                    "concurrent_update_retries": retries,
                    "purpose": "approved image still passes image QA; actual rollout must not qualify as ready",
                },
            )
        await self.qa(
            name,
            action,
            actors["qa_producer"] / "contract.json",
            actors["qa_producer"] / "intent.json",
            actors["qa_producer"],
        )
        if mode in ["transient", "permanent"]:
            awaiting = await self.get_action(action)
            require(
                awaiting["observation"] is None
                and awaiting["phase"] == "awaiting_observation",
                "Missing observation falsely qualified",
            )
            save(folder / "during-observer-outage.json", awaiting)
        if mode != "permanent":
            observer = self.start_observer(
                actors["observer"], actors["observer"] / "contract.json"
            )
        success = mode in ["normal", "after", "transient"]
        final = await self.wait_for(
            action, lambda value: value["phase"] == "reconciled", seconds=200
        )
        require(
            (final["decision"]["result"] == "consistent") == success,
            "Incorrect resilience decision in " + name,
        )
        if not success:
            require(
                final["decision"]["result"] == "indeterminate",
                "Non-success must remain indeterminate",
            )
            require(
                final["decision"]["reason"]
                == (
                    "rollout_unconfirmed" if mode == "failed" else "observation_missing"
                ),
                "Unexpected cutoff decision",
            )
        if mode == "permanent":
            observer = self.start_observer(
                actors["observer"], actors["observer"] / "contract.json"
            )
            await asyncio.sleep(5)
            late = await self.get_action(action)
            require(
                late["decision"] == final["decision"] and late["observation"] is None,
                "Late observer changed terminal decision",
            )
            save(folder / "after-late-observer.json", late)
        after = deployment()
        if mode == "failed":
            require(
                any(
                    item.get("reason") == "ProgressDeadlineExceeded"
                    for item in after.get("status", {}).get("conditions", [])
                ),
                "Actual Kubernetes progress deadline was not exceeded",
            )
        save(folder / "after.json", after)
        save(folder / "final-action.json", final)
        signed = await self.receipt(name, action, contract, enrollments, success)
        self.stop(worker)
        if observer:
            self.stop(observer)
        trace = []
        if proxy:
            self.stop(proxy)
            trace = [
                json.loads(line)
                for line in (gate / "trace.jsonl").read_text().splitlines()
            ]
            require(
                sum(item["method"] == "PATCH" for item in trace)
                == (0 if mode == "before" else 1),
                "Recovery repeated a mutation",
            )
            save(folder / "real-kubernetes-requests.json", trace)
            require(
                final["execution"]["status"]
                == ("recovered" if mode == "after" else "unknown"),
                "Incorrect crash recovery status",
            )
        record = {
            "scenario": name,
            "mode": mode,
            "action_id": action,
            "candidate": CANDIDATE,
            "status": "PASS",
            "decision": final["decision"],
            "execution_status": final["execution"]["status"],
            "receipt": signed,
            "patch_requests_observed": sum(item["method"] == "PATCH" for item in trace)
            if proxy
            else None,
        }
        self.results.append(record)
        save(folder / "result.json", record)
        save(EVIDENCE / "progress.json", self.results)
        print(
            "PASS "
            + name
            + " "
            + final["decision"]["result"]
            + " receipt="
            + str(signed["issued"]),
            flush=True,
        )

    async def cleanup(self):
        for process in reversed(self.processes):
            self.stop(process)
        if hasattr(self, "client"):
            await self.client.aclose()
        cleanup = {}
        if self.namespace_created:
            kube("delete", "namespace", NS, "--wait=true", "--timeout=90s")
            result = command(
                "docker",
                "exec",
                NODE,
                "kubectl",
                "--kubeconfig=/etc/kubernetes/admin.conf",
                "get",
                "namespace",
                NS,
                check=False,
            )
            require(
                result.returncode != 0 and b"NotFound" in result.stderr,
                "Namespace still present",
            )
            cleanup["namespace_absent"] = True
        if self.signer_accessor:
            self.vault("auth/token/revoke-accessor", {"accessor": self.signer_accessor})
            response = command(
                ROOT / "private/sign-message",
                input=b"resilience-retirement-check",
                check=False,
            )
            require(
                response.returncode != 0 and not response.stdout,
                "Retired token can sign",
            )
            self.vault("sys/seal", {})
            (ROOT / "customer-signer/private/signer-token").unlink(missing_ok=True)
            cleanup.update(
                signer_token_revoked=True, revocation_verified=True, vault_sealed=True
            )
        Path("/etc/sudoers.d/workflo-m1-qa").unlink(missing_ok=True)
        for user in ["m1-worker", "m1-observer"]:
            (PRIVATE / user / "kube-token").unlink(missing_ok=True)
        states = {}
        for name in [NODE, "workflo-customer-vault", "workflo-postgres-" + RUN]:
            result = command("docker", "inspect", name, check=False)
            if result.returncode == 0:
                command("docker", "update", "--restart=no", name)
                command("docker", "stop", name)
                info = json.loads(command("docker", "inspect", name).stdout)[0]
                require(not info["State"]["Running"], "Container remains running")
                states[name] = {
                    "running": False,
                    "restart_policy": info["HostConfig"]["RestartPolicy"]["Name"],
                    "id": info["Id"],
                }
        cleanup.update(
            containers=states,
            qa_delegation_removed=not Path("/etc/sudoers.d/workflo-m1-qa").exists(),
            cluster_rebuilt=False,
            prior_evidence_modified=False,
            cloud_resources_created=0,
        )
        save(EVIDENCE / "cleanup.json", cleanup)

    def export(self):
        output = TOOLS / ("evidence/customer-" + RUN)
        require(not output.exists(), "Public campaign evidence already exists")
        output.mkdir()
        count = 0
        for file in sorted(EVIDENCE.rglob("*")):
            if not file.is_file() or file.suffix == ".log":
                continue
            data = file.read_bytes()
            require(b"PRIVATE KEY-----" not in data, "Private PEM in public evidence")
            require(
                not any(value and value.encode() in data for value in self.secrets),
                "Actual credential in evidence",
            )
            destination = output / file.relative_to(EVIDENCE)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            count += 1
        sums = {
            str(file.relative_to(output)): hashlib.sha256(file.read_bytes()).hexdigest()
            for file in sorted(output.rglob("*"))
            if file.is_file()
        }
        (output / "SHA256SUMS.json").write_text(json.dumps(sums, indent=2) + "\n")
        print(
            "Exported " + str(count) + " credential-checked public artifacts.",
            flush=True,
        )


async def main():
    campaign = Campaign()
    passed = False
    try:
        await campaign.setup()
        scenarios = [
            ("repeat-1", "normal"),
            ("repeat-2", "normal"),
            ("repeat-3", "normal"),
            ("crash-after-patch", "after"),
            ("crash-before-patch", "before"),
            ("observer-recovery", "transient"),
            ("observer-cutoff", "permanent"),
            ("failed-rollout", "failed"),
        ]
        requested = os.environ.get("WORKFLO_RESILIENCE_CASES", "").split(",")
        if requested != [""]:
            require(
                len(requested) == len(set(requested))
                and set(requested) <= {name for name, _ in scenarios},
                "Invalid requested scenario subset",
            )
            scenarios = [item for item in scenarios if item[0] in requested]
        for name, mode in scenarios:
            await campaign.scenario(name, mode)
        passed = True
    except Exception as error:
        if campaign.owns_run:
            save(
                EVIDENCE / "failure.json",
                {
                    "type": type(error).__name__,
                    "message": "Campaign failed; protected runtime logs retain diagnostics.",
                },
            )
        raise
    finally:
        if campaign.owns_run:
            await campaign.cleanup()
            save(
                EVIDENCE / "summary.json",
                {
                    "candidate": CANDIDATE,
                    "completed": passed,
                    "scenarios": campaign.results,
                    "customer_key_fingerprint": FINGERPRINT,
                    "cloud_resources_created": 0,
                },
            )
            campaign.export()


if __name__ == "__main__":
    asyncio.run(main())
