"""Single-host durable shadow work. Never grants execution authority."""

import sqlite3
import time
from contextlib import contextmanager


class Queue:
    def __init__(self, path):
        self.path = path
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS plans(
            scope TEXT PRIMARY KEY, deadline INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending', generation INTEGER NOT NULL DEFAULT 0,
            lease INTEGER NOT NULL DEFAULT 0, receipt TEXT)""")

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        finally:
            db.close()

    def enqueue(self, scope, deadline):
        with self.transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO plans(scope, deadline) VALUES(?,?)",
                (scope, deadline),
            )
            if (
                db.execute(
                    "SELECT deadline FROM plans WHERE scope=?", (scope,)
                ).fetchone()[0]
                != deadline
            ):
                raise ValueError("conflicting deadline")

    def claim(self, scope, seconds=110):
        if not 1 <= seconds <= 120:
            raise ValueError("lease duration")
        with self.transaction() as db:
            now = time.time_ns() // 1000000
            row = db.execute(
                """UPDATE plans SET generation=generation+1,
              state='leased', lease=min(deadline, ?)
              WHERE scope=? AND deadline>? AND generation<3 AND
              (state='pending' OR (state='leased' AND lease<=?))
              RETURNING generation""",
                (now + seconds * 1000, scope, now, now),
            ).fetchone()
            if not row:
                raise PermissionError("no available lease")
            return row[0]

    def finish(self, scope, generation, receipt):
        with self.transaction() as db:
            if (
                db.execute(
                    """UPDATE plans SET state='complete',receipt=?
              WHERE scope=? AND generation=? AND state='leased' AND lease>?""",
                    (receipt, scope, generation, time.time_ns() // 1000000),
                ).rowcount
                != 1
            ):
                raise PermissionError("stale or cancelled lease")

    def cancel(self, scope):
        with self.transaction() as db:
            db.execute("UPDATE plans SET state='cancelled' WHERE scope=?", (scope,))

    def status(self, scope):
        with self.transaction() as db:
            row = db.execute(
                """SELECT state,generation,receipt,deadline,lease FROM plans
              WHERE scope=?""",
                (scope,),
            ).fetchone()
            if row is None:
                return None
            state, generation, receipt, deadline, lease = row
            now = time.time_ns() // 1000000
            if deadline <= now:
                state = "expired"
            elif state == "leased" and lease <= now:
                state = "exhausted" if generation >= 3 else "pending"
            return {"state": state, "generation": generation, "receipt": receipt}
