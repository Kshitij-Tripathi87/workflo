import hashlib
import subprocess
import time

import pytest
from workflo_worker_host.repair_lab import Dispatcher, Gateway, snapshot


def test_index(tmp_path):
    def git(*args):
        return (
            subprocess.check_output(["git", "-C", str(tmp_path), *args])
            .decode()
            .strip()
        )

    git("init", "-q")
    root = tmp_path / "src"
    root.mkdir()
    file = root / "fee.py"
    file.write_text("a=1")
    git("add", "src")
    git(
        "-c",
        "user.email=local@example.invalid",
        "-c",
        "user.name=test",
        "commit",
        "-qm",
        "baseline",
    )
    sha = git("rev-parse", "HEAD")
    file.write_text("a=2")
    assert snapshot(tmp_path, sha, "src") == {"fee.py": "a=1"}
    with pytest.raises(ValueError):
        snapshot(tmp_path, sha, "../src")


def test_policy():
    index = {"a.py": {"symbols": ["tax"]}, "b.py": {"symbols": ["fee"]}}
    with pytest.raises(PermissionError):
        Gateway().rank("a", "fee", index)
    g = Gateway("a")
    assert g.rank("a", "fee", index)[0] == "b.py"
    with pytest.raises(PermissionError):
        g.rank("b", "fee", index)
    with pytest.raises(PermissionError):
        g.rank("a", "fee", index, "cloud")


def test_persistence(tmp_path):
    file = tmp_path / "db"
    queue = Dispatcher(file)
    end = int(time.time() * 1000) + 60000
    queue.submit("a", b"x", end)
    queue.submit("a", b"x", end)
    with pytest.raises(ValueError):
        queue.submit("a", b"y", end)
    resumed = Dispatcher(file)
    assert resumed.tick(lambda key, data: hashlib.sha256(data).digest())
    assert queue.status("a")["state"] == "complete"
    assert not queue.tick(bytes)
    queue.submit("b", b"z", end)
    queue.cancel("b")
    assert not resumed.tick(bytes)
