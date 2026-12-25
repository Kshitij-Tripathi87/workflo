"""Bounded emergency cleanup for processes spawned by run_bwrap."""

from __future__ import annotations

import os
import signal
import subprocess


def stop_process_group(proc: subprocess.Popen) -> None:
    """Signal the owned workload without starting a second pipe reader."""
    try:
        if isinstance(proc.pid, int) and proc.pid > 1 and proc.pid != os.getpgrp():
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass
    except OSError:
        # Group signalling may be denied or unsupported. Still kill the
        # leader and let the host's cgroup teardown handle remaining members.
        try:
            proc.kill()
        except ProcessLookupError:
            pass


def kill_and_reap(proc: subprocess.Popen, timeout: float = 2.0) -> None:
    """Kill the session created by run_bwrap and bound the final pipe drain.

    A descendant can leave the process group, so this is not teardown proof.
    The supervisor still needs to drain and verify the run's cgroup.
    """
    stop_process_group(proc)
    try:
        proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # Do not wait indefinitely on inherited pipes. This is a failure path,
        # and host teardown remains responsible for escaped descendants.
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()
