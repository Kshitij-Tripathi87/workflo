import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from workflo_worker_host.diagnose import bounded, index, windows
from workflo_worker_host.durable import Jobs, now


def test_real_crash(tmp_path):
    path = tmp_path / "jobs"
    queue = Jobs(path)
    queue.submit("job", {"mode": "shadow"}, now() + 60000)
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import os,sys;from workflo_worker_host.durable import Jobs; Jobs(sys.argv[1]).claim('job',1);os._exit(7)",
            str(path),
        ],
        check=False,
    )
    assert proc.returncode == 7
    time.sleep(1.1)
    new = Jobs(path)
    assert new.pending() == ["job"]
    generation = new.claim("job")
    assert generation == 2
    with pytest.raises(PermissionError):
        queue.finish("job", 1, "{}")
    new.renew("job", generation, {"phase": "working"})
    assert queue.read("job")["progress"]["phase"] == "working"
    new.finish("job", generation, '{"done":true}')
    assert not queue.cancel("job")
    assert Jobs(path).read("job")["receipt"] == {"done": True}


def test_contention_cancel(tmp_path):
    q = Jobs(tmp_path / "jobs")
    q.submit("job", {"mode": "shadow"}, now() + 60000)

    def claim(_):
        try:
            return q.claim("job")
        except PermissionError:
            return None

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(claim, range(12))).count(1) == 1
    assert q.cancel("job")
    with pytest.raises(PermissionError):
        q.renew("job", 1)
    with pytest.raises(PermissionError):
        q.finish("job", 1, "{}")
    with pytest.raises(ValueError):
        q.submit("job", {"mode": "shadow", "changed": True}, now() + 60000)
    with pytest.raises(PermissionError):
        q.submit("live", {"mode": "execute"}, now() + 60000)


def test_dependency_and_limits():
    files = {
        "pkg/a.py": "from .b import total\ndef price():\n    return total()\n",
        "pkg/b.py": "def total():\n    return 3\n",
    }
    graph = index(files, "price total")
    assert ("pkg/a.py", "pkg/b.py", "import") in graph["edges"]
    assert ("pkg/a.py", "pkg/b.py", "possible call") in graph["edges"]
    contexts = windows(files, graph)
    edits = [
        {"file": i, "line": 3 if x["path"] == "pkg/a.py" else 2, "code": "return 4"}
        for i, x in enumerate(contexts)
    ]
    assert len(bounded(files, contexts, edits)["candidates"]) == 2
    for fields in (
        {"line": 0},
        {"file": -1},
        {"code": "("},
        {"code": "a" * 2049},
        {"file": True},
    ):
        with pytest.raises((ValueError, SyntaxError)):
            bounded(files, contexts, [edits[0] | fields])
    with pytest.raises(ValueError):
        bounded(files, contexts, edits * 2)
    with pytest.raises(ValueError):
        bounded({p: s + "\n" for p, s in files.items()}, contexts, edits)


def test_statement_after_documentation():
    code = (
        'def invoice_total():\n    """'
        + ("documentation\n" * 24)
        + '    """\n    return 5\n'
    )
    files = {"payments.py": code}
    graph = index(files, "invoice_total failed")
    assert graph["ranking"][0]["line"] == len(code.splitlines())
    assert "return 5" in windows(files, graph)[0]["context"]


def test_related_symbols_same_file():
    files = {
        "cart.py": "def basket_price():\n    return 4\n\ndef basket_count():\n    return 2\n"
    }
    selected = windows(files, index(files, "basket_price and basket_count"))
    assert len(selected) == 2
    assert {w["symbol"] for w in selected} == {"basket_price", "basket_count"}
    assert (
        len(
            bounded(
                files,
                selected,
                [
                    {"file": i, "line": w["end"], "code": "return 9"}
                    for i, w in enumerate(selected)
                ],
            )["changes"]
        )
        == 2
    )


def test_documentation_is_not_a_patch():
    files = {"a.py": 'def get_sum():\n    """calculate\n    sum"""\n    return 4\n'}
    ctx = windows(files, index(files, "get_sum"))
    assert ctx[0]["allowed"] == [4]
    for line, code in [(3, "wrong"), (4, "return 4 # comment")]:
        with pytest.raises(ValueError):
            bounded(files, ctx, [{"file": 0, "line": line, "code": code}])
