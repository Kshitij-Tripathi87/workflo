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


def test_cancellation_waits_for_preparation_cleanup(tmp_path, monkeypatch):
    import asyncio
    import threading

    from sandbox_runtime.config import RunConfig
    from sandbox_runtime.supervisor import Supervisor

    started = threading.Event()
    release = threading.Event()
    ended = threading.Event()

    def delayed(config):
        started.set()
        try:
            assert release.wait(5)
        finally:
            ended.set()

    monkeypatch.setattr("sandbox_runtime.supervisor.resolve_dependencies", delayed)
    supervisor = Supervisor(RunConfig(sandbox_id="cancel", evidence_dir=tmp_path))

    async def exercise():
        task = asyncio.create_task(supervisor._resolve_deps())
        try:
            assert await asyncio.to_thread(started.wait, 3)
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert ended.is_set()
        assert not supervisor.lifecycle_events

    asyncio.run(exercise())
