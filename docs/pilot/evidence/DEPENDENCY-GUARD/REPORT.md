# Host dependency preparation guard

Base `93e1b5b5c6851c2eab8c024b650fe513e6a8243d` on `main`. Local Linux x86_64, Python 3.12.16 and pytest 9.2.0. No customer repository, privileged host, or network installation was used in these tests.

The dependency preparation implementation could invoke pip, npm, Go and Cargo on the host before sandboxing. Some of those tools can execute code from the repository or its dependencies. The three modes that previously invoked package managers now fail before any installer or cache creation. The runtime retains the existing vendored-cache path. That path is not proof that dependencies are complete, trusted or reproducible. It also no longer treats a declared project without a vendor directory as having no dependencies.

This deliberately makes `--dependency-install` unavailable and also blocks calls to `resolve_dependencies` using its preflight, fixture-mirror or user-approved modes, including the runtime's default preflight mode. Callers must configure the vendored path until a separately isolated preparation workflow exists. This change requires independent security review and cannot qualify production by itself.

With a virtual environment containing pytest and the repository source directories on PYTHONPATH:

```bash
export PYTHONPATH=packages/sandbox-runtime/src:packages/workflo-schema/src:packages/sandbox-isolation/src:packages/workflo-utils/src:apps/worker-engine/src
python -m pytest -q packages/sandbox-runtime/tests/test_dependency_host_guard.py packages/sandbox-runtime/tests/test_deps.py --tb=short
python -m pytest -q packages/sandbox-runtime/tests --ignore=packages/sandbox-runtime/tests/integration --tb=short -rs
```

Before the change, the 12 installer-guard cases all failed (exit 1) and the seven cases checking vendor mode with unvendored declarations all failed (exit 1, 12 deselected). On the updated working tree, the focused command exited 0 with 25 passed, 0 failed, 0 skipped and one dependency warning. The test replaces subprocess execution with a recorder and confirms no command is invoked. The full runtime unit suite result is recorded in the PR description. Real namespace, KVM and host-teardown qualification remain open.

The runtime unit command on this branch exited 1 with 362 passed, 4 failed, 1 skipped and 2 warnings. Three failures are the existing GAP-06 network tests and the fourth is the existing timeout regression fixed separately in draft PR #156. The skipped case is the platform-specific seccomp test. The Python CLI suite exited 0 with 170 passed, 0 failed, 0 skipped and 1 warning with the remaining source package paths added and `ALL_PROXY`/`all_proxy` unset for the test command.
