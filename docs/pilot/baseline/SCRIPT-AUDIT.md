# P1-08 — Script Audit

**Base:** `6391996` · **Method:** static reading; scripts were not executed (most require root, bwrap runtime images or KVM). `refs` = other files in `.github/`, `scripts/`, `docs/`, `Makefile`, `package.json` that mention the script.

| Script | Purpose (from header) | Observations | Proposed action |
|---|---|---|---|
| `scripts/baseline.sh` | Placeholder | Prints "must be replaced with the actual existing Workflo baseline commands" — does nothing | REWRITE (P3.2) as `make baseline` using the commands verified in `BASELINE-REPORT.md` |
| `scripts/bootstrap.sh` | Create dirs, `pnpm install` | Not lockfile-frozen; creates `secrets/` dir in repo root | REWRITE (P3.2) |
| `scripts/check.sh` | pnpm lint/typecheck/test | TS-only; ignores Python and Go | REWRITE into `make check` |
| `scripts/python-env.sh` | Per-project venv + test runner | Overlaps with CI install lists | Fold into `make test-<suite>` |
| `scripts/e2e_run.py`, `scripts/golden_run.py` | Dev end-to-end/golden demo | Dev runtime only; one reference each | AUDIT → supersede by `tests/e2e/m1` |
| `scripts/linux/setup_env.sh` | System packages, editable installs, runtime image, fixture repo | Root required; 9 references (central to linux-gate) | KEEP as DEV gate |
| `scripts/linux/golden_run.sh`, `agent_golden_run.sh`, `planner_golden_run.sh`, `exit_gate_check.py` | Dev golden runs and exit gate | Real namespaces, no Docker; `\|\| true` used in cleanup | KEEP; outputs labelled DEV_ONLY |
| `scripts/linux/provision_firecracker.sh` | Install pinned Firecracker | **Already pins `v1.18.0` and verifies SHA-256** for x86_64/aarch64; supports offline archive | HARDEN (not rewrite): record digests in evidence, verify jailer separately, add release signature/provenance check where available; correct master plan P8.1 wording |
| `scripts/linux/build_runtime_image.sh` | Builds the **bwrap runtime image** at `/opt/workflo/workflo-worker` | Not a Firecracker guest kernel/rootfs pipeline | KEEP for dev; build a NEW guest-image pipeline in P8.2 (correct master plan wording) |
| `scripts/linux/package_receipt_key.sh` | Package receipt public key with bundle | Dev key model | REWRITE after D-11 |
| `scripts/linux/integration_change_demo.sh`, `demo_agent_execution.sh`, `diag_dnsmasq.sh` | Demos/diagnostics | — | KEEP |
| `scripts/release/*.py` (9) | P4 model-gate evidence verifiers | Deferred model scope; good fail-closed patterns (`verify_receipt_bundle.py`, `verify_p4_teardown.py`) | FREEZE; reuse patterns in P9/P10 |
| `scripts/dev/bootstrap-agent-worktrees.{sh,ps1}` | Five-agent worktrees | Encodes superseded staffing | REWRITE for single-implementer task branches |
| `scripts/ci/docker_build_retry.sh` | Retry transient Docker build failures | Retries only recognised transient errors | KEEP |
| `install.sh`, `install.ps1` | Local-repo Python venv installer | Python-based; contradicts native-binary goal | REWRITE (P12) |
| `setup.sh` | One-command setup | 6 references; `\|\| true` present | AUDIT in P3 |

## Findings

| ID | Severity | Finding |
|---|---|---|
| SC-01 | Medium | `scripts/baseline.sh` is a non-functional placeholder while docs reference baseline scripts |
| SC-02 | Low | Bootstrap/check scripts are TS-only and not lockfile-frozen |
| SC-03 | Info | Master plan overstated `provision_firecracker.sh` gaps (it already verifies a pinned SHA-256) and mis-described `build_runtime_image.sh` (bwrap image, not guest image) — corrected in master plan §8.3 |
