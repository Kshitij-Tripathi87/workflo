"""Trusted snapshot reader, offline advisory gateway and shadow task dispatcher."""

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from workflo_worker_host.shadow_queue import Queue


def snapshot(repo, commit, root):
    """Read a small, explicitly selected Git tree. Ignore worktree and refuse links."""
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit) or not re.fullmatch(
        r"[a-zA-Z0-9_]+(?:/[a-zA-Z0-9_]+)*", root
    ):
        raise ValueError("expected immutable commit and scoped path")

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(repo), *args],
            timeout=5,
            env={
                "PATH": os.defpath,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_NO_LAZY_FETCH": "1",
            },
        )

    tree = git("ls-tree", "-rzl", commit + ":" + root)
    files = {}
    for line in tree.split(b"\0")[:-1]:
        meta, raw = line.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise PermissionError("non-file entry")
        if not raw.endswith(b".py"):
            continue
        if (
            not re.fullmatch(rb"(?:[a-zA-Z0-9_]+/)*[a-zA-Z0-9_]+\.py", raw)
            or int(size) > 32768
            or len(files) >= 12
        ):
            raise ValueError("index limit")
        files[raw.decode()] = git("cat-file", "blob", oid.decode()).decode("ascii")
    if not files or sum(map(len, files.values())) > 48000:
        raise ValueError("empty or oversize snapshot")
    return files


class Gateway:
    """Only an opt-in local term-frequency retrieval model, never a network provider."""

    def __init__(self, permitted_scope=None):
        self.scope = permitted_scope

    def rank(self, scope, query, index, model="local-tfidf-v1"):
        if not scope or scope != self.scope or model != "local-tfidf-v1":
            raise PermissionError("model policy denied")
        if len(query) > 500 or len(index) > 12:
            raise ValueError("retrieval limit")

        def terms(text):
            return re.findall("[a-z]+", text.lower())

        docs = {
            path: terms(path + " " + " ".join(data["symbols"]))
            for path, data in index.items()
        }

        def score(path):
            return sum(
                docs[path].count(t)
                * (
                    1
                    + math.log(
                        (1 + len(docs)) / (1 + sum(t in d for d in docs.values()))
                    )
                )
                for t in set(terms(query))
            )

        return sorted(docs, key=lambda p: (-score(p), p))


def prepare(repo, commit, root, targets, scope, query, gateway, *, revision=None):
    files = snapshot(repo, commit, root)
    request = json.dumps(
        {
            "files": files,
            "targets": targets,
            "permissions": ["inspect", "plan"],
            "revision": revision,
        }
    ).encode()
    if len(request) > 65536:
        raise ValueError("wire limit")
    with tempfile.TemporaryDirectory() as folder:
        for name in ("engineering.py", "investigate.py", "static_steps.py", "roles.py"):
            (Path(folder) / name).write_bytes(
                Path(__file__).with_name(name).read_bytes()
            )
        result = subprocess.run(
            [sys.executable, "-ISB", "static_steps.py"],
            cwd=folder,
            env={},
            input=request,
            capture_output=True,
            check=True,
            timeout=6,
        )
    output = json.loads(result.stdout)
    try:
        order = gateway.rank(scope, query, output["index"])
    except PermissionError:
        order = []
    output.update(
        commit=commit,
        root=root,
        ranking=order,
        external_inference=False,
        execution_allowed=False,
    )
    for change in output["changes"]:
        change["original"] = files[change["file"]]
    return output


class Dispatcher(Queue):
    """One local DB. Publish the result and fence the lease in the same transaction."""

    def __init__(self, path):
        super().__init__(path)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS tasks(scope TEXT PRIMARY KEY REFERENCES plans(scope),
                        payload BLOB NOT NULL, result BLOB, failure TEXT)""")

    def submit(self, key, payload, deadline):
        self.enqueue(key, deadline)
        with self.transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO tasks(scope,payload) VALUES(?,?)", (key, payload)
            )
            if (
                db.execute(
                    "SELECT payload FROM tasks WHERE scope=?", (key,)
                ).fetchone()[0]
                != payload
            ):
                raise ValueError("job conflict")

    def tick(self, handler):
        with self.transaction() as db:
            now = time.time_ns() // 1000000
            row = db.execute(
                """SELECT scope,payload FROM tasks JOIN plans USING(scope)
              WHERE deadline>? AND generation<3 AND (state='pending' OR (state='leased' AND lease<=?))
              ORDER BY deadline,scope LIMIT 1""",
                (now, now),
            ).fetchone()
        if not row:
            return False
        key, data = row
        try:
            generation = self.claim(key, 30)
        except PermissionError:
            return False
        try:
            output = handler(key, data)
            receipt = hashlib.sha256(output).hexdigest()
            failure = None
        except (
            ValueError,
            OSError,
            subprocess.SubprocessError,
            KeyError,
            TypeError,
            PermissionError,
            RuntimeError,
        ) as exc:
            failure = type(exc).__name__
            output = receipt = None
        with self.transaction() as db:
            if db.execute(
                """UPDATE plans SET state=?,receipt=? WHERE scope=? AND generation=?
                 AND state='leased' AND lease>?""",
                (
                    "failed" if failure else "complete",
                    receipt,
                    key,
                    generation,
                    time.time_ns() // 1000000,
                ),
            ).rowcount:
                db.execute(
                    "UPDATE tasks SET result=?,failure=? WHERE scope=?",
                    (output, failure, key),
                )
        return True

    def serve(self, handler, stop):
        while not stop.is_set():
            if not self.tick(handler):
                stop.wait(0.2)
