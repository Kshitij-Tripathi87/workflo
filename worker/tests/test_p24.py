import os
import sys
import time

import pytest
from workflo_worker_host.edit_gateway import EditPermission, propose
from workflo_worker_host.neural_edit import MODEL, decode, retrieve


def test_embeddings():
    idx = {
        name: {"symbols": []} for name in ("shipping.py", "credit.py", "checkout.py")
    }
    assert retrieve(idx, "reimbursement")[0]["path"] == "credit.py"
    assert retrieve(idx, "basket")[0]["path"] == "checkout.py"
    assert not retrieve(idx, "hurricane")


def test_unknown():
    for text in ("Make it faster", "Never check country first", "please change this"):
        with pytest.raises(ValueError):
            decode(text)


def test_policy():
    for p in [
        None,
        EditPermission("other", MODEL, 2**50, ("a.py",), "plus"),
        EditPermission("scope", MODEL, 0, ("a.py",), "plus"),
        EditPermission("scope", "unknown", 2**50, ("a.py",), "plus"),
    ]:
        with pytest.raises(PermissionError):
            propose(p, "scope", {"a.py": "x"}, "check region first")


@pytest.mark.skipif(
    sys.platform != "linux" or os.geteuid() == 0, reason="non-root Linux only"
)
def test_unseen_slots():
    source = 'def eligible(group, area):\n    return "covered" if group == "adult" and area == "local" else "bill"\n'
    permission = EditPermission(
        "lab", MODEL, int(time.time() * 1000) + 20000, ("a.py", "b.py"), "youth"
    )
    result = propose(
        permission,
        "lab",
        {"a.py": source, "b.py": source.replace("eligible", "cost")},
        "Consider location before subscription",
    )
    assert len(result["changes"]) == 2
    assert all(
        'if area == "local" and group in ("adult", "youth")' in row["source"]
        for row in result["changes"]
    )
