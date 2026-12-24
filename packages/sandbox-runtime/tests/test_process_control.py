"""Regression tests for bounded process-tree termination."""

import os
import subprocess
import time

import pytest

from sandbox_runtime.process_control import kill_process_tree


@pytest.mark.skipif(os.name != "posix", reason="process-group assertions require POSIX")
def test_kill_process_tree_closes_pipes_held_by_background_child():
    proc = subprocess.Popen(
        ["sh", "-c", "sleep 30 & exec sleep 30"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    started = time.monotonic()

    stdout, stderr = kill_process_tree(proc, grace_seconds=0.1, reap_seconds=1.0)

    assert time.monotonic() - started < 3.0
    assert proc.poll() is not None
    assert isinstance(stdout, (bytes, type(None)))
    assert isinstance(stderr, (bytes, type(None)))


@pytest.mark.skipif(os.name != "posix", reason="process-group assertions require POSIX")
def test_kill_process_tree_still_kills_children_after_group_leader_exits():
    proc = subprocess.Popen(
        ["sh", "-c", "sleep 30 & exit 0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    with pytest.raises(subprocess.TimeoutExpired):
        proc.communicate(timeout=0.1)
    assert proc.poll() == 0  # leader exited; child still owns the pipes

    started = time.monotonic()
    kill_process_tree(proc, grace_seconds=0.1, reap_seconds=1.0)

    assert time.monotonic() - started < 3.0
    assert proc.returncode == 0


@pytest.mark.skipif(os.name != "posix", reason="process-group assertions require POSIX")
def test_kill_process_tree_is_safe_when_process_already_exited():
    proc = subprocess.Popen(
        ["true"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    proc.wait()
    kill_process_tree(proc, grace_seconds=0.1, reap_seconds=0.5)
    assert proc.returncode == 0
