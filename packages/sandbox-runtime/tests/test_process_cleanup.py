"""Timeout cleanup must remain bounded when descendants inherit output pipes."""

import os
import signal
import subprocess
import sys
import time

import pytest

from sandbox_runtime.process_cleanup import kill_and_reap


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
def test_group_cleanup_closes_inherited_pipes():
    proc = subprocess.Popen(
        ["sh", "-c", "sleep 300 & exec sleep 300"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            proc.communicate(timeout=0.1)
        start = time.monotonic()
        kill_and_reap(proc)
        assert time.monotonic() - start < 3
        assert proc.poll() is not None
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
def test_detached_pipe_holder_does_not_block_cleanup(tmp_path):
    pid_path = tmp_path / "child.pid"
    program = (
        "import os,sys,time; os.setsid(); "
        "open(sys.argv[1],'w').write(str(os.getpid())); time.sleep(300)"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", "import subprocess,sys,time; "
         "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]]); time.sleep(300)",
         program, str(pid_path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )
    try:
        for _ in range(100):
            if pid_path.exists() and pid_path.stat().st_size:
                break
            time.sleep(0.01)
        assert pid_path.exists()
        start = time.monotonic()
        kill_and_reap(proc, timeout=0.2)
        assert time.monotonic() - start < 2
        assert proc.poll() is not None
    finally:
        if pid_path.exists():
            try:
                os.kill(int(pid_path.read_text()), signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
def test_parent_exit_does_not_leave_pipe_holding_descendant():
    proc = subprocess.Popen(
        ["sh", "-c", "sleep 300 & exit 0"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            proc.communicate(timeout=0.2)
        assert proc.poll() == 0
        started = time.monotonic()
        kill_and_reap(proc, timeout=0.5)
        assert time.monotonic() - started < 2
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
