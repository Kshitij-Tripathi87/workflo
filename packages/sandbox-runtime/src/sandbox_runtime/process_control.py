"""Bounded process-tree termination for sandbox workloads.

Every process started by run_bwrap uses start_new_session=True. The
workload process group is therefore a fast timeout boundary. The cgroup
remains the authoritative containment boundary and is drained/verified
by supervisor teardown.
"""

from __future__ import annotations

import os
import signal
import subprocess


def kill_process_tree(
    proc: subprocess.Popen,
    *,
    grace_seconds: float = 0.5,
    reap_seconds: float = 2.0,
) -> tuple[bytes | None, bytes | None]:
    """Terminate a workload's process group and reap its leader boundedly.

    A timed-out communicate() can leave grandchildren holding inherited
    stdout/stderr pipes. Killing only proc.pid and then calling communicate()
    without a timeout can hang the supervisor forever. This helper signals
    the whole process group, retries SIGKILL after a grace period, and bounds
    every wait. Cgroup teardown remains the final containment check.
    """
    if proc is None:
        return b"", b""

    def signal_tree(sig: int) -> None:
        if os.name == "posix":
            try:
                # run_bwrap starts a new session, so pid is also the pgid.
                # Do not rely on poll(): the group may still contain children
                # even after its original leader has exited.
                os.killpg(proc.pid, sig)
                return
            except ProcessLookupError:
                return
            except PermissionError:
                # Best effort on the tracked leader; cgroup teardown will
                # still report any descendant that could not be removed.
                pass

        try:
            if sig == signal.SIGTERM:
                proc.terminate()
            else:
                proc.kill()
        except ProcessLookupError:
            pass

    signal_tree(signal.SIGTERM)
    try:
        return proc.communicate(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        signal_tree(signal.SIGKILL)

    try:
        return proc.communicate(timeout=reap_seconds)
    except subprocess.TimeoutExpired as timeout:
        # A process that escaped its group may still hold a pipe. Preserve
        # any bytes already collected, close our pipe ends, and reap only
        # the tracked leader with a finite deadline.
        stdout = timeout.output or b""
        stderr = timeout.stderr or b""
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass

        try:
            proc.wait(timeout=reap_seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=reap_seconds)
        return stdout, stderr
