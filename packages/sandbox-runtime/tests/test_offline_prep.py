import subprocess
import sys

import pytest

from sandbox_runtime.deps import resolve_dependencies


@pytest.mark.parametrize("change", ["digest", "url", "symlink", "mixed", "duplicate", "existing"])
def test_invalid_inputs_never_spawn(tmp_path, change, monkeypatch, make_wheel):
    config = make_wheel(tmp_path)
    lock = config.repo_path / "requirements.txt"
    if change == "digest":
        next(config.repo_path.glob("workflo-wheels/*")).write_bytes(b"wrong")
    elif change == "url":
        lock.write_text("sample @ https://invalid.example")
    elif change == "symlink":
        lock.unlink()
        lock.symlink_to(tmp_path)
    elif change == "mixed":
        (config.repo_path / "package.json").touch()
    elif change == "duplicate":
        lock.write_text(lock.read_text() * 2)
    else:
        config.cache_dir.mkdir()
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected spawn"))
    with pytest.raises(RuntimeError, match="isolated dependency preparation"):
        resolve_dependencies(config)
    assert config.cache_dir.exists() == (change == "existing")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux namespace launcher")
def test_namespace_failure_does_not_fall_back(tmp_path, monkeypatch, make_wheel):
    config = make_wheel(tmp_path)
    calls = []

    def denied(command, **kwargs):
        calls.append(command)
        raise PermissionError("denied")

    monkeypatch.setattr(subprocess, "Popen", denied)
    with pytest.raises(RuntimeError, match="denied"):
        resolve_dependencies(config)
    assert len(calls) == 1 and "--net" in calls[0] and "--cap-drop" in calls[0]
    assert not config.cache_dir.exists()
