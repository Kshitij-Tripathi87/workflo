import concurrent.futures
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from workflo_worker_host.engineering import plan
from workflo_worker_host.investigate import investigate
from workflo_worker_host.shadow_queue import Queue


def test_multifile():
    source = 'def price(x,y):\n    return "yes" if x == "a" and y == "b" else "no"\n'
    cases = [["a", "b", "yes"], ["c", "b", "yes"], ["c", "d", "no"]]
    req = {
        "files": {
            "first.py": source,
            "second.py": source.replace("price", "rate"),
            "client.py": "from first import price as quote\nquote(x,y)",
        },
        "targets": {"price": cases, "rate": cases},
        "permissions": ["inspect", "plan"],
    }
    result = investigate(req, plan)
    assert len(result["changes"]) == 2
    assert result["references"] == [
        {"caller": "client.py", "line": 2, "definition": "first.py", "symbol": "price"}
    ]
    with pytest.raises(PermissionError):
        investigate(dict(req, permissions=["execute"]), plan)


def test_lease(tmp_path):
    path = tmp_path / "jobs"
    q = Queue(path)
    end = int(time.time() * 1000) + 30000
    q.enqueue("one", end)

    def attempt(_):
        try:
            return Queue(path).claim("one", 1)
        except PermissionError:
            return None

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        assert list(pool.map(attempt, range(8))).count(1) == 1
    time.sleep(1.05)
    assert Queue(path).claim("one") == 2
    with pytest.raises(PermissionError):
        q.finish("one", 1, "late")
    q.finish("one", 2, "ok")
    assert Queue(path).status("one")["receipt"] == "ok"
    q.enqueue("two", end)
    q.claim("two")
    q.cancel("two")
    with pytest.raises(PermissionError):
        q.finish("two", 1, "late")


@pytest.mark.skipif(
    sys.platform != "linux" or os.geteuid() == 0, reason="non-root Linux policy"
)
def test_kernel_policy():
    src = Path(__file__).resolve().parents[1] / "src"
    subprocess.run(
        [
            sys.executable,
            "-ISB",
            "-c",
            f"""
import sys,os,socket
sys.path.insert(0,{str(src / "workflo_worker_host")!r})
from investigate import confine
confine()
for fn in [lambda: open('/dev/null'),socket.socket,lambda:os.fork()]:
    try:
        fn()
    except PermissionError:
        continue
    raise AssertionError("operation allowed")
""",
        ],
        check=True,
        timeout=5,
    )
