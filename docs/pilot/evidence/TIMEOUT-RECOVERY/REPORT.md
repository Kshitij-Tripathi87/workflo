# Timeout cleanup regression

Base `93e1b5b5c6851c2eab8c024b650fe513e6a8243d` on `main`. Local environment Linux x86_64, Python 3.12.16, pytest 9.2.0. No production environment or privileged host was used.

The prior handler killed only the direct child and then blocked indefinitely while reading pipes inherited by descendants. The test, agent, browser and isolation-probe timeout paths now signal the process group created by `run_bwrap`, and bound the final pipe drain. Cgroup teardown remains necessary and this change alone does not prove descendants that leave the group have terminated.

Reproduce from the root with the runtime's dependencies installed. The PYTHONPATH below uses source packages and does not modify them.

```bash
export PYTHONPATH=packages/sandbox-runtime/src:packages/workflo-schema/src:packages/sandbox-isolation/src:packages/workflo-utils/src:apps/worker-engine/src
python -m pytest -q packages/sandbox-runtime/tests/test_process_cleanup.py packages/sandbox-runtime/tests/test_phase6_gap_triage.py -k 'timeout or cleanup or parent_exit' --tb=short
python -m pytest -q packages/sandbox-runtime/tests --ignore=packages/sandbox-runtime/tests/integration --tb=short -rs
```

The initial existing timeout test failed on the base (exit 1, 0 passed, 1 failed, 6 deselected), reproducing the 12-second hang. With the working changes, focused regression exited 0 with 4 passed, 0 failed, 0 skipped, 6 deselected. Tests cover inherited pipes, an already-exited group leader, and a detached pipe holder. The detached process was explicitly cleaned by the test and remains a host teardown responsibility. Pytest emitted dependency and unregistered-mark warnings.

Real bwrap, cgroup and KVM execution, active-run cancellation, production topology and independent security review remain unverified. The existing network isolation triage failures remain open and are not skipped. The full runtime regression result is recorded in the PR description.

On the final working tree, the full runtime unit command exited 1 with 347 passed, 3 failed, 1 skipped and 2 warnings. The three failures are existing GAP-06 checks for nftables readback, per-run addressing and dnsmasq isolation. The skip is the existing platform-specific seccomp test. They are not attributed to this change.

The CLI suite was checked separately using the same source paths plus `apps/workflo-cli/src`, `apps/sandbox-executor/src`, `packages/cortex-auth/src`, `packages/probe-engine/src` and `supervisor/src`. The initial command failed two cases because the environment supplied an unsupported SOCKS proxy without socksio. Repeating with `env -u ALL_PROXY -u all_proxy` exited 0 with 170 passed, 0 failed, 0 skipped and 1 warning. These are local tests, not a native installer or production acceptance.
