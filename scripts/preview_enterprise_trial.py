"""Rehearse the local preview with synthetic owners. Run with preview dependencies."""

import argparse
import concurrent.futures
import contextlib
import http.client
import json
import os
import random
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "apps/control-plane"),
    str(ROOT / "packages/workflo-schema/src"),
]
from app.preview import create_preview
from workflo_schema.contracts.canonical import canonical_bytes

TEAMS = ("Billing", "Inventory", "Fulfilment", "Analytics", "Platform", "Support")
CASES = (
    "clean",
    "clean",
    "clean",
    "bad-json",
    "bad-toml",
    "missing",
    "oversize",
    "clean",
    "clean",
    "clean",
    "clean",
    "bad-json",
)
ERRORS = {
    "bad-json": "Invalid syntax or encoding",
    "bad-toml": "Invalid syntax or encoding",
    "missing": "Missing",
    "oversize": "Size limit exceeded",
}


def fixture(folder, seed):
    repo = folder / "synthetic-retail"
    repo.mkdir()
    rng = random.Random(seed)
    cases = list(CASES)
    rng.shuffle(cases)
    users = []
    for i, case in enumerate(cases):
        user = f"operator-{i + 1:02}"
        team = TEAMS[i % len(TEAMS)]
        project = f"{team} {rng.randrange(1000, 9999)}"
        service = repo / user
        service.mkdir()
        records = [
            {
                "sku": rng.randrange(10000, 99999),
                "quantity": rng.randint(1, 500),
                "region": rng.choice(["west", "north", "east", "south"]),
            }
            for _ in range(rng.randint(15, 45))
        ]
        manifest = json.dumps(records)
        toml = f'[release]\nteam="{team}"\nrevision={rng.randint(1, 1000)}\n'
        if case == "bad-json":
            manifest = manifest[:-1]
        if case == "bad-toml":
            toml += "invalid = ["
        if case == "oversize":
            manifest = json.dumps(records * 150)
        if case != "missing":
            (service / "items.json").write_text(manifest, encoding="utf8")
        (service / "release.toml").write_text(toml, encoding="utf8")
        users.append(
            {
                "user": user,
                "project": project,
                "case": case,
                "rows": len(records),
                "paths": [user + "/items.json", user + "/release.toml"],
            }
        )

    def git(*args):
        return subprocess.check_output(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "core.hooksPath=" + os.devnull,
                "-c",
                "commit.gpgsign=false",
                "-c",
                "user.name=Workflo Trial",
                "-c",
                "user.email=trial@example.invalid",
                *args,
            ],
            text=True,
        ).strip()

    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "Synthetic retail data")
    first = git("rev-parse", "HEAD")
    for u in users:
        for file in u["paths"]:
            p = repo / file
            if (
                not p.exists()
                or p.stat().st_size > 65536
                or u["case"].startswith("bad")
            ):
                p.write_text(
                    '{"corrected":true}'
                    if file.endswith(".json")
                    else "[release]\ncorrected=true\n",
                    encoding="utf8",
                )
    git("add", ".")
    git("commit", "-qm", "Repair invalid manifests")
    return users, repo, first, git("rev-parse", "HEAD")


class Client:
    def __init__(self, port, token):
        self.port = port
        self.token = token

    def call(self, path, body=None, expect=200, method=None, token=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            conn.request(
                method or ("POST" if body else "GET"),
                "/v2/preview/" + path,
                json.dumps(body) if body else None,
                {
                    "Authorization": "Bearer "
                    + (token if token is not None else self.token),
                    "Content-Type": "application/json",
                },
            )
            response = conn.getresponse()
            result = json.loads(response.read())
            if response.status not in (
                expect if isinstance(expect, tuple) else (expect,)
            ):
                raise RuntimeError(
                    f"{path} returned {response.status} instead of {expect}"
                )
            return result
        finally:
            conn.close()

    def completed(self, key):
        for _ in range(200):
            detail = self.call("runs/" + key)
            if detail["payload"]["state"] == "Completed":
                return detail
            time.sleep(0.05)
        raise TimeoutError("Run did not complete")


@contextlib.contextmanager
def owners(folder, repo, users):
    # One server per owner is only a test fixture. The ordinary launcher has one slot.
    instances = []
    clients = []
    try:
        for u in users:
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            token = secrets.token_urlsafe(32)
            app = create_preview(
                folder,
                [repo],
                token,
                port,
                static=ROOT / "apps/dashboard/out",
                owner=u["user"],
            )
            server = uvicorn.Server(
                uvicorn.Config(
                    app, access_log=False, log_level="error", proxy_headers=False
                )
            )
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [sock]}, daemon=True
            )
            thread.start()
            instances.append((server, thread, sock))
            client = Client(port, token)
            client.issue_ticket = app.state.issue_ticket
            clients.append(client)
        for _ in range(100):
            if all(s.started for s, _, _ in instances):
                break
            time.sleep(0.05)
        else:
            raise TimeoutError("Startup failed")
        yield clients
    finally:
        for s, _, _ in instances:
            s.should_exit = True
        for _, thread, sock in instances:
            thread.join(timeout=10)
            sock.close()


def parallel(n, fn):
    with concurrent.futures.ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(fn, range(n)))


def exercise(folder, seed):
    users, repo, first, fixed = fixture(folder, seed)
    n = len(users)
    with owners(folder, repo, users) as clients:
        barrier = threading.Barrier(n, timeout=20)

        def check(i):
            c, u = clients[i], users[i]
            state = c.call("state")
            repo_id = state["repositories"][0]["id"]
            project = c.call("projects", {"name": u["project"], "repository": repo_id})
            pid = project["id"]
            fields = {"project": pid, "paths": u["paths"], "limit_kib": 64}
            policy = c.call("policies", fields)
            key = str(uuid4())
            body = {"key": key, "project": pid, "commit": first, "policy": policy["id"]}
            barrier.wait()
            start = time.perf_counter()
            c.call("runs", body, 202)
            detail = c.completed(key)
            elapsed = round(1000 * (time.perf_counter() - start))
            payload = detail["payload"]
            expected = "Passed" if u["case"] == "clean" else "Failed"
            assert payload["qa"] == expected and payload["commit"] == first
            assert payload["project"] == pid and payload["snapshot"] == policy
            assert payload["trust"] == "Development only"
            if expected == "Failed":
                assert ERRORS[u["case"]] in [a["result"] for a in payload["artifacts"]]
            c.call("runs", body, 202)
            c.call("runs", {**body, "commit": fixed}, 409)
            new = c.call("policies", {**fields, "limit_kib": 256})
            assert new["version"] == 2
            c.call("runs", {**body, "key": str(uuid4())}, 409)
            nextkey = str(uuid4())
            c.call("runs", dict(body, key=nextkey, commit=fixed, policy=new["id"]), 202)
            second = c.completed(nextkey)
            assert (
                second["payload"]["qa"] == "Passed"
                and second["payload"]["commit"] == fixed
            )
            verifier = Ed25519PublicKey.from_public_bytes(
                bytes.fromhex(state["signer"])
            )
            for record in (detail, second):
                assert record["valid"]
                verifier.verify(
                    bytes.fromhex(record["receipt"]["signature"]),
                    canonical_bytes(record["payload"]),
                )
            assert c.call("runs/" + key) == detail
            u.update(id=pid, first=key, second=nextkey, qa=expected, first_ms=elapsed)

        parallel(n, check)
        for i, c in enumerate(clients):
            other = users[(i + 1) % n]
            c.call("runs/" + other["first"], expect=404)
            c.call("policies", {"project": other["id"], "paths": ["items.json"]}, 404)
            c.call("state", expect=401, token=clients[(i + 1) % n].token)
    with owners(folder, repo, users) as restarted:
        for i, c in enumerate(restarted):
            state = c.call("state")
            assert [p["id"] for p in state["projects"]] == [users[i]["id"]]
            assert {r["id"] for r in state["runs"]} == {
                users[i]["first"],
                users[i]["second"],
            }
            for r in state["runs"]:
                assert c.call("runs/" + r["id"])["valid"]
            c.call("state", expect=401, token=clients[i].token)
    return users, repo, fixed


def burst(folder, repo, sha):
    # Use the unchanged launcher, intercepting its browser handoff in this private directory.
    from preview import PORT, healthy

    if healthy():
        raise RuntimeError("Stop the existing preview before the single-operator trial")
    if os.name == "nt":
        raise RuntimeError("Browser interception requires the Linux trial environment")
    helper = folder / "capture.py"
    helper.write_text(
        "import sys,pathlib\npathlib.Path(__file__).with_suffix('.session').write_text(sys.argv[1])"
    )
    marker = helper.with_suffix(".session")
    env = dict(
        os.environ, LOCALAPPDATA=str(folder), BROWSER=f"{sys.executable} {helper} %s"
    )

    def launch(*args):
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/preview.py"), *args],
            env=env,
            stdout=subprocess.DEVNULL,
            check=True,
        )

    launch("start", "--repo", str(repo))
    try:
        for _ in range(100):
            if marker.exists():
                break
            time.sleep(0.05)
        launch_client = Client(PORT, marker.read_text().split("#ticket=")[1])
        c = Client(PORT, launch_client.call("session", {"exchange": True})["session"])
        marker.unlink()
        pid = c.call(
            "projects",
            {
                "name": "Shared rollout",
                "repository": c.call("state")["repositories"][0]["id"],
            },
        )["id"]
        policy = c.call(
            "policies",
            {
                "project": pid,
                "paths": [f"operator-{i:02}/items.json" for i in range(1, 9)],
            },
        )
        jobs = [
            {"key": str(uuid4()), "project": pid, "commit": sha, "policy": policy["id"]}
            for _ in range(12)
        ]
        barrier = threading.Barrier(12, timeout=10)

        def submit(i):
            barrier.wait()
            result = c.call("runs", jobs[i], (202, 409))
            if "id" in result:
                return True
            assert result["detail"] == "Local checker busy"
            return False

        accepted = parallel(12, submit)
        for job, ok in zip(jobs, accepted):
            if ok:
                c.completed(job["key"])
        for job, ok in zip(jobs, accepted):
            if not ok:
                c.call("runs", job, 202)
            assert c.completed(job["key"])["payload"]["qa"] == "Passed"
        assert len(c.call("state")["runs"]) == 12
        return {
            "accepted_immediately": sum(accepted),
            "busy": 12 - sum(accepted),
            "completed_after_retries": 12,
        }
    finally:
        launch("stop")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable assertions")
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=20261212)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        users, repo, sha = exercise(Path(tmp), args.seed)
        print(
            json.dumps(
                {
                    "seed": args.seed,
                    "users": users,
                    "standard_launcher": burst(Path(tmp), repo, sha),
                },
                indent=2,
            )
        )
