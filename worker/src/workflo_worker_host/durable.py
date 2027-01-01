"""Single-host fenced jobs. Only public source snapshots and proposal data."""

import json
import time

from workflo_worker_host.shadow_queue import Queue


def now():
    return time.time_ns() // 1000000


class Jobs(Queue):
    def __init__(self, path):
        super().__init__(path)
        with self.transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS requests(scope TEXT PRIMARY KEY, payload TEXT NOT NULL, progress TEXT NOT NULL)"
            )

    def submit(self, scope, payload, deadline):
        encoded = json.dumps(payload, sort_keys=True)
        if (
            not scope
            or payload["mode"] != "shadow"
            or not 0 < deadline - now() <= 3600000
        ):
            raise PermissionError("shadow deadline")
        with self.transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO plans(scope,deadline) VALUES(?,?)",
                (scope, deadline),
            )
            db.execute(
                "INSERT OR IGNORE INTO requests VALUES(?,?,'{}')", (scope, encoded)
            )
            if (
                db.execute(
                    "SELECT payload FROM requests WHERE scope=?", (scope,)
                ).fetchone()[0]
                != encoded
            ):
                raise ValueError("conflicting replay")

    def renew(self, scope, generation, progress=None):
        with self.transaction() as db:
            t = now()
            if (
                db.execute(
                    "UPDATE plans SET lease=min(deadline,?) WHERE scope=? AND generation=? AND state='leased' AND lease>?",
                    (t + 60000, scope, generation, t),
                ).rowcount
                != 1
            ):
                raise PermissionError("lease lost")
            if progress is not None:
                db.execute(
                    "UPDATE requests SET progress=? WHERE scope=?",
                    (json.dumps(progress), scope),
                )

    def pending(self):
        with self.transaction() as db:
            t = now()
            return [
                row[0]
                for row in db.execute(
                    "SELECT scope FROM plans WHERE deadline>? AND generation<3 AND (state='pending' OR (state='leased' AND lease<=?)) ORDER BY rowid",
                    (t, t),
                )
            ]

    def cancel(self, scope):
        with self.transaction() as db:
            return (
                db.execute(
                    "UPDATE plans SET state='cancelled' WHERE scope=? AND state IN ('pending','leased') AND deadline>?",
                    (scope, now()),
                ).rowcount
                == 1
            )

    def read(self, scope):
        with self.transaction() as db:
            row = db.execute(
                "SELECT payload,progress,state,generation,receipt,deadline,lease FROM requests JOIN plans USING(scope) WHERE scope=?",
                (scope,),
            ).fetchone()
        if not row:
            return None
        payload, progress, state, generation, receipt, deadline, lease = row
        if state not in ("complete", "cancelled"):
            if deadline <= now():
                state = "expired"
            elif state == "leased" and lease <= now():
                state = "exhausted" if generation >= 3 else "pending"
        return {
            "state": state,
            "generation": generation,
            "job": json.loads(payload),
            "progress": json.loads(progress),
            "receipt": json.loads(receipt) if receipt else None,
        }
