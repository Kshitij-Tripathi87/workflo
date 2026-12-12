"""Single-process, loopback-only development control plane."""

import json
import os
import time
import platform
import secrets
import sqlite3
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from workflo_schema.preview import Admission, Policy, Project
from .preview_checks import check, digest, encode, git, repository


def now():
    return datetime.now(timezone.utc).isoformat()


def require(condition, code=404, message="Resource unavailable"):
    if not condition:
        raise HTTPException(code, message)


def create_preview(
    directory, roots, token, port=8765, model=None, static=None, owner="local"
):
    app = FastAPI(
        title="Workflo local preview", version="1", docs_url=None, redoc_url=None
    )
    if not token:
        raise ValueError("Session token required")
    repos = dict(repository(path) for path in roots)
    signing = directory / "preview.key"
    if signing.is_symlink() or (directory / "preview.sqlite3").is_symlink():
        raise ValueError("Use regular local state files")
    if not signing.exists():
        if (directory / "preview.sqlite3").exists():
            raise ValueError(
                "Missing preview.key. Restore the matching key before restart."
            )
        with os.fdopen(
            os.open(signing, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as stream:
            stream.write(Ed25519PrivateKey.generate().private_bytes_raw())
        signing.chmod(0o600)
    key = Ed25519PrivateKey.from_private_bytes(signing.read_bytes())
    signer = key.public_key().public_bytes_raw().hex()
    gate = Lock()
    ticket_lock = Lock()
    tickets = {}

    def issue_ticket():
        ticket = secrets.token_urlsafe(32)
        with ticket_lock:
            tickets.clear()
            tickets[ticket] = time.monotonic() + 60
        return ticket

    app.state.issue_ticket = issue_ticket

    @app.post("/v2/preview/session")
    def exchange(request: Request):
        ticket = request.headers.get("authorization", "").removeprefix("Bearer ")
        with ticket_lock:
            expiry = tickets.pop(ticket, 0)
        require(expiry > time.monotonic(), 401, "Reopen Workflo from the launcher")
        return {"session": token}

    @contextmanager
    def store():
        db = sqlite3.connect(directory / "preview.sqlite3", timeout=5)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def read(db, kind, uid):
        row = db.execute(
            "SELECT body FROM records WHERE owner=? AND kind=? AND id=?",
            (owner, kind, str(uid)),
        ).fetchone()
        require(row)
        return json.loads(row[0])

    def save(db, kind, obj):
        db.execute(
            "INSERT OR REPLACE INTO records VALUES(?,?,?,?)",
            (owner, kind, obj["id"], encode(obj).decode()),
        )

    def listing(db, kind, limit=101, offset=0):
        return [
            json.loads(r[0])
            for r in db.execute(
                "SELECT body FROM records WHERE owner=? AND kind=? ORDER BY rowid DESC LIMIT ? OFFSET ?",
                (owner, kind, limit, offset),
            )
        ]

    def event(job, stage):
        job["state"] = stage
        job["events"].append({"at": now(), "stage": stage})

    with store() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS records(owner TEXT,kind TEXT,id TEXT,body TEXT,PRIMARY KEY(owner,kind,id))"
        )
        for (body,) in db.execute(
            "SELECT body FROM records WHERE owner=? AND kind='run' AND json_extract(body,'$.state') IN ('Queued','Running')",
            (owner,),
        ).fetchall():
            job = json.loads(body)
            event(job, "Interrupted")
            save(db, "run", job)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        rid = uuid4().hex
        host = f"127.0.0.1:{port}"
        path = request.url.path
        if (
            request.headers.get("host") != host
            or request.headers.get("origin", "http://" + host) != "http://" + host
        ):
            result = JSONResponse({"detail": "Origin denied"}, 403)
        elif (
            path.startswith(("/v2/", "/openapi"))
            and path not in ("/v2/preview/health", "/v2/preview/session")
            and not secrets.compare_digest(
                request.headers.get("authorization", "").encode(),
                ("Bearer " + token).encode(),
            )
        ):
            result = JSONResponse({"detail": "Reopen Workflo from the launcher"}, 401)
        elif request.method in ("POST", "PUT") and (
            request.headers.get("transfer-encoding")
            or not request.headers.get("content-length", "").isdigit()
            or int(request.headers["content-length"]) > 8192
        ):
            result = JSONResponse({"detail": "Payload too large"}, 413)
        else:
            try:
                result = await call_next(request)
            except sqlite3.Error:
                result = JSONResponse(
                    {
                        "detail": "Local storage unavailable. Check disk space and restart Workflo."
                    },
                    503,
                )
            if result.status_code == 422:
                result = JSONResponse(
                    {"detail": "Invalid request. Check paths, limits and full commit."},
                    422,
                )
        result.headers.update(
            {
                "X-Request-ID": rid,
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
            }
        )
        return result

    base = "/v2/preview"

    @app.get(base + "/health")
    def health():
        return {"service": "workflo-preview", "version": "1"}

    @app.get(base + "/state")
    def state(offset: int = 0):
        require(0 <= offset <= 1000000, 400)
        sources = []
        for uid, root in repos.items():
            try:
                head = git(root, "rev-parse", "--verify", "HEAD").decode().strip()
            except (OSError, subprocess.SubprocessError):
                head = None
            sources.append(dict(id=uid, name=root.name, head=head))
        with store() as db:
            runs = listing(db, "run", 26, offset)
            counts = dict(
                db.execute(
                    "SELECT json_extract(body,'$.state'),count(*) FROM records WHERE owner=? AND kind='run' GROUP BY 1",
                    (owner,),
                )
            )
            return dict(
                repositories=sources,
                projects=listing(db, "project"),
                model=model,
                os=platform.system() + " " + platform.machine(),
                signer=signer,
                more=len(runs) > 25,
                counts=counts,
                runs=[
                    {k: v for k, v in r.items() if k not in ("receipt", "artifacts")}
                    for r in runs[:25]
                ],
            )

    @app.post(base + "/projects")
    def create(data: Project):
        require(
            data.repository in repos and not data.archived,
            400,
            "Select an authorized checkout",
        )
        with store() as db:
            require(
                len(listing(db, "project")) < 100, 409, "Local project limit reached"
            )
            project = dict(id=str(uuid4()), **data.model_dump(), updated=now())
            save(db, "project", project)
            return project

    @app.put(base + "/projects/{uid}")
    def edit(uid: str, data: Project):
        with store() as db:
            project = read(db, "project", uid)
            require(
                project["repository"] == data.repository,
                409,
                "Repository identity is immutable",
            )
            project.update(**data.model_dump(), updated=now())
            save(db, "project", project)
            return project

    @app.post(base + "/policies")
    def policy(data: Policy):
        with store() as db:
            project = read(db, "project", data.project)
            require(not project["archived"], 409)
            snapshot = dict(
                **data.model_dump(mode="json"),
                version=project.get("policy", {}).get("version", 0) + 1,
            )
            snapshot["id"] = digest(encode(snapshot))
            save(db, "policy", snapshot)
            project.update(policy=snapshot, updated=now())
            save(db, "project", project)
            return snapshot

    def execute(uid):
        with gate:
            with store() as db:
                job = read(db, "run", uid)
                event(job, "Running")
                save(db, "run", job)
            try:
                artifacts, activity = check(repos[job["repository"]], job, model)
                job.update(
                    artifacts=artifacts,
                    activity=activity,
                    qa="Passed"
                    if all(i["result"] == "Passed" for i in artifacts)
                    else "Failed",
                )
                event(job, "Completed")
                job["receipt"] = {
                    "version": "preview-1",
                    "signer": signer,
                    "signature": key.sign(encode(job)).hex(),
                }
            except (OSError, subprocess.SubprocessError, ValueError, KeyError):
                job.pop("receipt", None)
                job["error"] = (
                    "Manifest verification could not finish. Check the configured checkout and retry."
                )
                event(job, "Failed")
                job["qa"] = "Inconclusive"
            with store() as db:
                save(db, "run", job)

    @app.post(base + "/runs", status_code=202)
    def admit(data: Admission, background: BackgroundTasks):
        uid = str(data.key)
        fingerprint = digest(encode(data.model_dump(mode="json")))
        with store() as db:
            if db.execute(
                "SELECT 1 FROM records WHERE owner=? AND kind='run' AND id=?",
                (owner, uid),
            ).fetchone():
                existing = read(db, "run", uid)
                require(
                    existing["request"] == fingerprint, 409, "Request key already used"
                )
                return {"id": uid, "state": existing["state"]}
            project = read(db, "project", data.project)
            root = repos.get(project["repository"])
            require(
                root
                and not project["archived"]
                and project.get("policy", {}).get("id") == data.policy,
                409,
                "Project or policy unavailable. Refresh and retry.",
            )
            require(not data.consent or model, 409, "Local planner unavailable")
            try:
                require(
                    git(root, "cat-file", "-t", data.commit) == b"commit\n",
                    400,
                    "Expected a commit",
                )
            except (OSError, subprocess.SubprocessError):
                raise HTTPException(
                    400, "Commit unavailable in this checkout"
                ) from None
            require(
                not db.execute(
                    "SELECT 1 FROM records WHERE owner=? AND kind='run' AND json_extract(body,'$.state') IN ('Queued','Running')",
                    (owner,),
                ).fetchone(),
                409,
                "Local checker busy",
            )
            job = dict(
                id=uid,
                attempt=str(uuid4()),
                request=fingerprint,
                project=project["id"],
                name=project["name"],
                repository=project["repository"],
                repoName=root.name,
                commit=data.commit,
                snapshot=project["policy"],
                consent=data.consent,
                events=[],
                qa="Inconclusive",
                trust="Development only",
                runtime=platform.python_version(),
            )
            event(job, "Queued")
            save(db, "run", job)
        background.add_task(execute, uid)
        return {"id": uid, "state": "Queued"}

    @app.get(base + "/runs/{uid}")
    def detail(uid: str):
        with store() as db:
            job = read(db, "run", uid)
        receipt = job.pop("receipt", None)
        valid = False
        if receipt:
            try:
                if not isinstance(receipt, dict):
                    raise ValueError("Invalid receipt")
                key.public_key().verify(
                    bytes.fromhex(receipt["signature"]), encode(job)
                )
                valid = (
                    receipt["signer"] == signer and receipt["version"] == "preview-1"
                )
            except (InvalidSignature, ValueError, KeyError, TypeError):
                pass
        return dict(payload=job, receipt=receipt, valid=valid)

    if static:
        app.mount("/", StaticFiles(directory=static, html=True))
    return app
