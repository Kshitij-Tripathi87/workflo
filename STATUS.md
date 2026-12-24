# STATUS — Workflo pilot audit

**Updated:** 2026-12-22 (UTC) · **Branch:** `arena/78ea5b42-workflo` · **Baseline:** `c3c8441` (main) · **Scope:** pre-pilot audit / Day 1 (plan dates Day 1 as 2026-12-23; audit executed 2026-12-22 — no runtime code changes)

## 0. How to read this file

- Status words: **Implemented, Tested, Verified, Partial, Broken, Planned, Unknown**.
- Every **Tested/Verified** line names the command or run that produced it. Findings read only in source are marked **Source-only (unverified)**. Nothing here is claimed to be "secure", "unescapable", "tamper-proof" or "production-ready"; a passing signature proves integrity and authenticity of the bytes signed only, never the truth of their contents.
- Source-of-truth order (per plan): repo + test results → this file → `docs/adr/` → plan/DESIGN/AGENTS/TECH_STACK → PRD → conversation. Conflicts are recorded in §7, not silently resolved.
- **The five pilot documents now live at repo root**, landed verbatim from the owner on 2026-12-22 per decision C1 (§7): `AGENTS.md` (replaced), `CONTEXT.md`, `PRD.md`, `DESIGN.md`, `TECH_STACK.md`. At baseline none of the five (nor this file) existed in the tree. The old root `AGENTS.md` and `docs/agent-workspace/WORKFLO-PILOT-MASTER-CONTEXT.md` remain in the tree/history; where they disagree with the landed five, the five govern (C1).
- Audit harness lived outside the repo in `/tmp/audit` (venv, `wf.sh`, `summ.py`, fixtures, raw logs) and was **wiped by an environment reset on 2026-12-22**. Quotes below are the durable record; regenerate the harness with the commands in §1 before any new runtime test.

## 1. Environment and how to reproduce

Audit host (not the EC2 target): Debian 12, kernel `6.1.158+`, x86_64, 2 CPU, 3.8 GiB RAM, Python 3.11.2, Node 22.22.3. Missing here: pnpm, go, cargo, Docker, `/dev/kvm`, PostgreSQL server. The pasted plan supports only Ubuntu 22.04/24.04; this host is a stand-in.

Host capabilities **Verified** by direct probe and by `workflo doctor` (exit 0):

```
Sandbox: bwrap (/usr/local/bin/bwrap), cgroups v2 (mounted), seccomp (enabled),
         Landlock (kernel ABI 2), ip, nft, dnsmasq — all [+] → STATUS: READY
```

Two dependencies were built from source for this host only (bubblewrap 0.11.0, dnsmasq 2.92) because `deb.debian.org` is unreachable; `scripts/linux/setup_env.sh`'s apt step cannot run here.

Canonical commands (all run as root unless noted):

```bash
# 13 Python suites: projects installed editable into /opt/workflo/venv (uv), then pytest per project.
# Raw logs: /tmp/audit/results/*.log and *.xml (ephemeral) — summary in §2.
# Real-kernel integration gate (this host cannot do nftables `inet` tables → IPv4-only shim):
sudo env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/audit/plugins \
  PATH=/opt/workflo/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME=/root \
  /opt/workflo/venv/bin/python -m pytest -p wf_ip_shim \
  packages/sandbox-runtime/tests/integration -q -p no:cacheprovider
# CLI repros (real CLI, root, shim, local mode — no daemon):
/tmp/audit/wf.sh <workdir> run --path <git-repo> --test --timeout <N>
sudo python3 /tmp/audit/summ.py <workdir>     # prints receipt key fields
```

The shim wraps `sandbox_runtime.network.build_nftables_rules` and swaps `table inet workflo` for `table ip workflo`. Results say nothing about IPv6 filtering.

## 2. Test results (2026-12-22, commit `c3c8441`, this host)

| Suite | Passed | Skipped | Failed |
|---|---|---|---|
| workflo-schema | 335 | 0 | 0 |
| workflo-cli | 170 | 0 | 0 |
| sandbox-runtime (unit) | 339 | 1 | 0 |
| sandbox-isolation | 87 | 0 | 0 |
| worker-engine | 260 | 0 | 0 |
| worker host | 174 | 3 | 0 |
| supervisor | 12 | 0 | 0 |
| sandbox-executor | 60 | 0 | 0 |
| probe-engine | 23 | 0 | 0 |
| cortex-auth | 42 | 0 | 0 |
| utils | 37 | 0 | 0 |
| ai-integration | 116 | 1 | 0 |
| control-plane (SQLite) | 277 | 37 | 0 |
| **Total** | **1,932** | **42** | **0** |

- **Real-kernel gate:** 33 passed with the IPv4 shim (279 s). Unmodified on this host: 11 failed, 16 passed, 6 errors — all from nftables `inet` (`CONFIG_NF_TABLES_INET` unset). Not a repo defect; the same tests pass on Linux CI. Skip reasons were not read (42 skips = source-only).
- **CI (GitHub, `main` at `c3c8441`): Verified green.** Every push workflow succeeded (CI, CD, Security Scan, Architecture Review, Workflo QA, linux-gate); nightly Workflo QA green through 2026-12-22. `linux-gate` last 40 runs (12-15 → 12-21): 34 success, 6 cancelled, 0 failed. **This contradicts the plan's "Linux CI: partial or flaky" premise** and already meets Day 3's "3 consecutive green security runs" on `main`.
- Open PRs #142–#152 are all Dependabot; linux-gate passed on each. Remote branch `arena/ad952c54-workflo` (`e677116`, pushed 2026-12-21) = this baseline + 1 docs commit (Gate-1 contract draft, FINAL-PLAN, product/architecture guides, DECISIONS integration note). Not merged here; this session works only on its own branch.

## 2A. Day-3 (2026-12-23): CI reconciliation + 3 consecutive green security runs

**C5 resolved with data — the "partial/flaky" premise does not hold in the current era:**
- `linux-gate` all-time: 273 success / 240 cancelled / 58 failure. **Last failure before our Day-2 tests: 2026-12-04** (`impl/p3-postgres` branch); between 12-15 and 12-22 `main` had **zero failures**.
- The 6 "cancelled" runs in the Day-1 audit window are **concurrency cancellations, not flakiness**: `linux-gate.yml` sets `concurrency: group workflow-ref, cancel-in-progress: true`; five of them are a cluster of rapid pushes on 12-15 (10:05→10:30) that superseded each other, plus one on 12-22.
- **Current red is ours and only ours:** at `f17256f` every workflow is green except `linux-gate`. Step forensics (jobs API): "Agent-layer unit suites" **failed** (the Day-2 triage tests — `pytest packages/sandbox-runtime/tests --ignore integration -x`), then a cascade: "Assert unit suite executed" failed → **"Linux integration gate (root, real namespaces)" SKIPPED** → "Assert integration gate executed" failed → receipt-bundle collect/verify failed. The "Namespaces golden run" step itself **passed**. All other workflows at `f17256f` (CI, CD, Security Scan, Architecture Review, QA, Worker Engine, CLI) succeeded.
- **Implication:** until the Day-4/5 fixes turn the triage tests green, CI's kernel-level integration gate does not run (masked by the unit `-x`). Backlog **BL-C** proposes making that step `if: always()` — it runs *more* tests and greens nothing by itself; founder decision, workflow change not made today.

**3 consecutive green security-suite runs (plan Day-3 acceptance), this host, real kernel 6.1:**
- Harness rebuilt from scratch after the environment reset: bwrap 0.11.0 (first link against the stale mhiramat libcap 2.25 failed with `bwrap: unknown cap: CAP_BPF`; relinked against system libcap 2.66), dnsmasq 2.92, runtime image at `/opt/workflo/workflo-worker`, fixture repo `/root/wf-fixture` at `6402f6c6` (byte-identical to the Day-1 fixture), IPv4 shim at `/tmp/audit/plugins/wf_ip_shim.py`.
- Command (each run): `sudo env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/audit/plugins PATH=<venv>:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME=/root python -m pytest -p wf_ip_shim packages/sandbox-runtime/tests/integration -q -p no:cacheprovider`
- Results: **33 passed / 0 failed** ×3 — 277.98 s, 277.75 s, 277.67 s (logs `/tmp/audit/results/gate-{1,2,3}.log`, ephemeral; totals quoted here). No test quarantined, skipped or loosened; the shim only swaps `table inet`→`table ip` because this kernel lacks `CONFIG_NF_TABLES_INET` (IPv6 filtering still unexercised — BL-05).
- EC2 run of the same suite remains **owner-blocked** (no AWS credentials in session).

## 3. Component status

| Component | Where | Status | Evidence / notes |
|---|---|---|---|
| Python CLI (`init/doctor/run/verify/keygen`) | `apps/workflo-cli` | Partial | Tested (170 unit). `doctor` Verified on this host (§1). Defects GAP-03/11/12 below. No flag selects hardened mode. Without a daemon, stdout is prefixed by a "Supervisor not available" line (breaks piping to `jq`). |
| Namespace runtime | `packages/sandbox-runtime` | Partial | Tested (320 unit + 33 integration w/ shim). Stage order, fail-closed probes, Landlock/seccomp/cgroup join read and exercised. Defects GAP-05…GAP-10 (GAP-09/GAP-10 fixed Day 4). |
| Isolation gate (real kernel) | `tests/integration` | Verified (with caveat) | 33/33 with shim; unmodified run fails only on this host's missing `inet` support (§2). IPv6 filtering **untested**. |
| Seccomp | `seccomp/*.json` | Partial | Default `SCMP_ACT_KILL_PROCESS`; `mount`/`unshare`/`ptrace` kills reproduced. `clone`/`clone3` allowed with **no argument filtering** (GAP-07). |
| Landlock | `landlock*.py` | Partial | ABI 2 applied; host-path reads and out-of-root writes denied (reproduced). Status channel moved off the workload-writable path Day 4 (GAP-09 fixed, ADR-0026: pre-opened FD into `landlock-status/`, outside the write allow-list). ABI masking present in code (source-only); policy recorded in ADR-0027. |
| cgroups v2 | `cgroups.py` | Partial | Memory hog contained (reproduced); spin run limits observed active. Attach failure now aborts in **both** modes (SEC-005, ADR-0025) and ESRCH no longer falsifies `cgroup_attached` (GAP-10 fixed Day 4). |
| Private network (nft + dnsmasq + veth) | `network.py` | Partial | Default-drop rules read (source-only, not read back after apply). Works solo; concurrent runs collide (GAP-06). IPv4 shim only on this host. |
| Teardown verification | `teardown.py`, `supervisor._teardown` | Partial | Every **completed** run (success, findings, probes-failed, timeout-after-manual-kill) reported procs/cgroup/netns/workspace True; residue scans after runs found no netns, veth, dnsmasq or cgroup left. While a run hangs (GAP-05) its residue persists. |
| Evidence ledger | `evidence.py` | Partial | Hash-chained events, per-run counts Verified in receipts. Hash ignores file names (SRC-03). Artifacts dir is mounted writable into the sandbox **by design** — but attestation inputs no longer live there (GAP-09 fixed Day 4, ADR-0026). |
| Receipt schema | `packages/workflo-schema` | Broken vs docs | Tested (335). Code emits **v4** from `workflo run` and **v5** from `run-dev`; pasted docs specify **v3** (§7 conflict C4). |
| Signer / verifiers | `packages/sandbox-isolation` | Partial | Tested (87). Signature checks pass on forged-content receipts because the workload controls the bound inputs (GAP-02). Each run generated a **new** signing key — no lasting trust root (GAP-12). `verify` returns one `valid` flag and delegates to a daemon when present (SRC-02). |
| inspect / explain (Phase 7B) | `inspect_commands.py`, `explain_commands.py` | Unknown | Implemented in source; not executed in this audit. |
| Supervisor daemon (`workflod`) | `supervisor/` | Unknown (integration) | Tested (12 unit); code read (streams run events, holds no signing key, tears down active sandboxes on SIGTERM). Not started in this audit — all CLI runs used the local fallback path. |
| Agent loop / planner | `planner.py`, `judge.py` | Partial | Source read (host-side loop, 6 batches / 40 calls, deterministic judge). In logs the planner fell back to `task-spec (LLM not configured)`. No agent mission was executed end-to-end (Unknown). |
| Agent tools / ToolGateway | `apps/worker-engine` | Partial | Tested (260 unit). Tools limited to `http_get/http_post/read_log/list_files/read_file`; planner receives status text only (source-only). Independent security review of the boundary outstanding (per DECISIONS note, §5). |
| Control plane | `apps/control-plane` | Partial | Tested on SQLite (277 pass / 37 skip). PostgreSQL CI job green on `main` but no server here (Unknown locally). RLS/BL-02/SEC-01 from the 1-Dec audit: **Unknown** (not retested). |
| Privacy Gateway | `app/api/v1/inference.py` | Broken (default config) | **Source-only:** model calls default to `direct`, bypassing the gateway; no spend cap; per-run token and token counts discarded. Never-cut item at risk — see GAP-13/SRC-04. |
| Dashboard | `apps/dashboard` | Unknown | Implemented (Next.js 16; projects, runs, members, audit, settings, voice pages). Never started in this audit. |
| npm package | `packages/npm-workflo` | Unknown | Implemented (vendored Python wheels; publish workflow on GitHub release). Day 13 target; not exercised. |
| GitHub Action | `action.yml` | Unknown | Implemented (composite; checked by `tenant-shield.yml`). Not executed against a live repo. |
| Runtime image | `scripts/linux/build_runtime_image.sh` | Partial | Builds (425 MB at `/opt/workflo/workflo-worker`) but contains no FastAPI, uvicorn or Node (GAP-04). |
| CI workflows (19) | `.github/workflows/` | Verified (on GitHub) | Green on `main` (§2). `linux-gate.yml` and the control-plane PostgreSQL job fail on any skipped test. |
| Go CLI | `apps/workflo-cli-go` | Unknown | Present (auth, doctor, dry-run `run` per PILOT-004). Suite not run — Go toolchain unreachable from this host. |
| ADRs | `docs/adr/` | Partial | 0001, 0022, 0024 **Accepted**; 0015–0021, 0023 **Proposed**. No ADR covers the pasted plan's choices (§7). |
| Pilot docs | `docs/pilot/` | Implemented | PRODUCTION-CLOSURE (NO-GO, 2026-12-14), runbook, KVM host requirements, rebaseline V2, 15 evidence packets. `DECISIONS-AND-STATUS` ends at PILOT-013 (2 Dec) — stale relative to evidence folders (noted in tree). |
| Hardening spec | `docs/security/` | Planned | **Absent** — the pasted docs cite it; nothing to audit against. |
| Day-log | `docs/day-log/` | Planned | No `DAY-NN.md` exists yet; first entry due at end of Day 1. |

## 4. Reproduced defects (runtime evidence, real CLI, root, shim)

Ordered by severity. IDs are stable and are the candidate list for Day 2's "one failing test per open gap".

- **GAP-01 — Repo code executes on the host as root during dependency install. CRITICAL.**
  `deps.py:165-176` resolves dependencies outside the sandbox. An npm `postinstall` script wrote a marker to `/tmp/audit/markers` with `uid=0 pidns=pid:[4026531836] netns=net:[4026531840]` — identical to the host's — and the run still reported **SUCCESS, 1/1**. A pip `setup.py` did the same when `resolve_dependencies` was called directly (`HOST_EXEC_pip.txt` created; package then uninstalled). In the CLI the pip path is currently additionally blocked by a relative-path bug (GAP-04), but the npm path reproduces end-to-end today. This is the Day 6 "hostile postinstall" fixture — **it fails now**.
- **GAP-02 — Test counts can be forged by the code under test; `workflo verify` accepts them. CRITICAL.**
  Fixture `forge`: two `assert False` tests plus a `conftest.py` that overwrites `pytest-report.json` at exit. Signed receipt: **250/250 passed**; `workflo verify` exits 0 with every check passing; stdout captured in the same evidence bundle says `2 failed`. `workloads/test.py:123-147` trusts the sandbox-written report and consults pytest's exit code only when the file is missing. The signature authenticates the bundle; it does not make the counts true.
- **GAP-03 — Runs that test nothing (or die) report SUCCESS, exit 0. HIGH.**
  Reproduced five ways: collection error (0/0, `collection_error` null in one path); fixture errors (0/2 passed, 0 failed); non-git directory (0/0); repo owned by another user while root runs without `SUDO_UID` (0/0); and **a pytest process killed by seccomp SIGSYS** (exit 159 = 128+31, no JSON report → 0/0, still SUCCESS exit 0) whose stdout artifact in the same bundle shows 25 test results **including a FAILED test** — consistent with a syscall outside the kill-default allowlist (`test_disk_bounded` calls `os.posix_fallocate`, which is absent from `seccomp/test.json`) aborting the suite mid-run. `snapshot.py:114-123` copies only `git ls-files` output and treats a git error as no files. Violates the plan's "incomplete never shows as pass" (Day 12) today.
- **GAP-04 — Hero sample apps cannot run through `--path`. HIGH.** (Blocks Day 9.)
  FastAPI + `requirements.txt`: pip receives a relative path from a different working directory → run stops at `deps`, exit 1. Express: `npm ci --offline` with an empty cache → `ENOTCACHED`, exit 1 at `deps`. Runtime image has no FastAPI/uvicorn/Node. A no-dependency FastAPI-free fixture and a plain pytest repo run end-to-end, so the pipeline works — dependencies are the wall.
- **GAP-05 — `--timeout` does not terminate the workload; the run hangs indefinitely. HIGH.** (Blocks the Day 5 "kill the whole process tree" criterion.)
  `run --test --timeout 15` on an infinite-loop test: the error ledger eventually recorded `Tests timed out after 15s`, but wall-clock duration was **1,682 s**; the bwrap launcher was killed while its child survived as an orphan (compatible mode passes no `--die-with-parent`), kept one CPU at 99.9 %, and held the stdout/stderr pipes open so `proc.communicate()` blocked until the audit manually killed the sandbox PIDs — only then did teardown run (and it then verified clean). Receipt also says `pytest_timed_out: false` although the error says timeout (evidence inconsistency).
- **GAP-06 — Concurrent runs collide. HIGH.** (Blocks Day 10's "2 concurrent jobs".)
  Two parallel `workflo run` on a clean fixture: round 1 (with a third run active) **both** failed at `probes` with `Isolation probes timed out — treating as failed (fail closed)` after ~79 s; round 2 (nothing else running) one succeeded and one failed the same way after ~49 s; solo runs succeed. All runs share subnet `10.200.0.0/24` with host IP `10.200.0.1` and dnsmasq on `10.200.0.1:53` (`config.py:122-134`), and `_kill_stale_dnsmasq` will kill **any** dnsmasq bound to that address (`network.py:272-288`). Fail-closed behaviour and teardown were correct in every failure — availability, not containment, is what breaks.
- **GAP-07 — Nested namespaces creatable inside the sandbox (compatible mode). MEDIUM.**
  `clone(CLONE_NEWUSER)` returned a live child with `CapEff=000001ffffffffff` in the new user namespace; `clone(CLONE_NEWUSER|CLONE_NEWNET|CLONE_NEWNS)` also succeeded. Cause: `--disable-userns` is only added for sealed/hardened runs (`bwrap.py:59-69`) and `workflo run` exposes no hardened flag; seccomp allows `clone`/`clone3` without argument filters. `mount`, `unshare` and `ptrace` were still killed by seccomp in the same run, so no escape was demonstrated — but the containment surface is weaker than the plan's Day 4 "Landlock ABI explicit / fail closed" intent.
- **GAP-08 — No disk quota. MEDIUM.** (Day 6 "disk fill" fixture fails.)
  With `--memory 1024`, a test wrote **3.0 GiB** into the workspace bind mount (host disk) with no error; memcg caps page cache, not file size. File is removed at teardown, but during the run the host disk can be filled.
- **GAP-09 — Landlock attestation input is forgeable by the workload. MEDIUM.**
  The workload overwrote `/workflo/artifacts/landlock-status-test.json`; the signed receipt then carried `landlock: {applied: False, reason: "FORGED_BY_WORKLOAD"}`. The same path could write `applied: true`. The evidence artifacts directory is writable inside the sandbox by design; attestation inputs must not be (or must be re-derived host-side).
- **GAP-10 — `cgroup_attached` attestation is wrong. MEDIUM.**
  Normal runs report `cgroup_attached: false, cgroup_attach_failures: ["test"]` (attachment is attempted after the process exits, `supervisor.py` ~250-274) although the pre-exec join in `bwrap.py:196-203` did apply limits (memory hog was bounded). The one run where the field read `true` was the hung run (GAP-05). Evidence says "not attached" when it was, and vice versa.
- **GAP-11 — Failing tests are labelled SUCCESS. MEDIUM.** (Day 12 risk.)
  One failed test of two: process exit **1** (correct, findings) but stderr banner `Run complete: SUCCESS`, receipt `run_status: completed` (not a tests-failed state), `findings: []`. The exit code is right; every human- and machine-readable label above it is not.
- **GAP-12 — No lasting trust root. MEDIUM.**
  Every run in this audit produced a receipt signed by a **newly generated** key (fingerprints differ per run: `d2a74a…`, `3ce298…`, `a0e0db…`, `935376…`). A third party has nothing stable to verify against unless the key is distributed out of band each time.
- **GAP-13 — Privacy Gateway bypassed by default. HIGH (policy), source-only.** See SRC-04. Never-cut item.

Minor: stdout pollution by the supervisor-fallback line (noted under CLI); evidence hash ignores file names (SRC-03).

### Day-2 Phase-6 triage — final list of open gaps (2026-12-22, branch `arena/d5076287-workflo`)

Plan Day 2 acceptance: "Each open gap has a test that fails while the gap exists. Final list of open gaps." All four gaps were re-read in source and triaged; every open sub-gap now has a red test in `packages/sandbox-runtime/tests/test_phase6_gap_triage.py`.

| # | Phase-6 gap | Verdict | Open sub-gaps (Day 4-5 work) | Failing test (red today) |
|---|---|---|---|---|
| 1 | Landlock ABI | **Partially fixed** — ABI masking (`landlock.py`), hardened refusal of unsupported kernels (`supervisor.py:550-571`), ABI reported by `doctor` | **GAP-09 open:** receipt attestation is derived from workload-writable `artifacts/landlock-status-*.json` (`bwrap.py:110,120` bind artifacts RW and the wrapper writes status there) — no host-observed confirmation channel. ADR-0008 (unsupported-ABI policy) still unwritten | `test_landlock_attestation_fails_closed_on_workload_status_only` |
| 2 | nftables scope | **Open** | No read-back after `nft -f` (`_setup_egress_blocking`; SEC-004 / CONTEXT §9 read-back rule); fixed `10.200.0.0/24` shared by every run (GAP-06 — blocks the plan's Day-10 concurrency); `_kill_stale_dnsmasq` kills any holder of the shared `host_ip:53`; IPv6 filtering never exercised | `test_nftables_rules_read_back_after_apply`, `test_network_addresses_scoped_per_run`, `test_kill_stale_dnsmasq_spares_other_run` |
| 3 | cgroup attach failure | **Partially fixed** — pre-exec join gates exec (`bwrap.py:196-203`: `echo $$ > cgroup.procs && exec`), hardened mode aborts on attach failure | Default pilot path (`security_mode=compatible`, what `workflo run` uses) records and continues — **conflicts with PRD SEC-005 (P0, never-cut) and plan Day 4; plan/PRD win for the pilot, F-5 needs an ADR amendment in the fix PR**. **GAP-10 open:** `register_process("test")` attaches an already-reaped PID (ESRCH) after the workload finished → every healthy receipt reports `cgroup_attached: false` although the pre-exec join enforced limits | `test_injected_cgroup_attach_failure_aborts_default_run`, `test_receipt_ignores_esrch_on_reaped_workloads` |
| 4 | teardown / kill | **Partially fixed** — cgroup drain (F-9) works when reached; verified on all completed audit runs | **GAP-05 open:** every timeout handler (`workloads/test.py:77-82`, agent, browser, supervisor probes) calls `proc.kill()` (direct child only) then `communicate()` **with no timeout**, freezing the orchestrator thread — and the event loop with it — on pipes held by orphaned descendants; teardown never runs (audit: `--timeout 15` → 1682 s) | `test_timeout_kills_whole_process_tree` |

**Evidence (Day 2, this host):**
- `pytest packages/sandbox-runtime/tests/test_phase6_gap_triage.py` → **7 failed, 0 passed** (~12 s); every failure message names its gap (GAP-09/06/05/10, SEC-004/005).
- Full runtime unit suite (integration/adversarial excluded): **7 failed, 319 passed, 1 skipped** — only the new tests are red; the existing suite is untouched and green.
- The timeout test's watchdog runs **outside** the event loop (worker thread + deadline) because GAP-05 freezes the loop itself — the same reason the real CLI hung for 1682 s.

**Companion changes required in the Day-4/5 fix PRs (not made today; Security Reviewer pass):**
- `test_landlock_status_files_aggregate_into_attestation` (`test_supervisor_receipt.py`) enshrines today's "workload-writable status file is trusted" behavior; it must be updated together with Gap 1's fix (its setup has no host-observed channel, so post-fix it must flip to fail-closed). **[Done Day 4 — fixture moved to the new channel, assertions unchanged.]**
- F-5 compatible-mode design (`register_process` docstring, spec §5.3) vs PRD SEC-005 — record the resolution as an ADR amendment. **[Done Day 4 — ADR-0025.]**
- GAP-01/02/03 (host code execution, forged test counts, false SUCCESS) are **not** Phase-6 gaps; scheduling proposal in `docs/backlog.md` — Gate 1 fails on them unless fixed by Day 7.

### Day-4 resolution (2026-12-23, branch `arena/62420c74-workflo`) — fixes against the red tests

Plan Day-4 acceptance: *"cgroup attach failure fails closed; Landlock ABI mismatch handled explicitly; with the failure injected the run aborts, no code executes, and the receipt shows the failure stage and a stable exit code."*

| Gap | Fix | ADR | Triage test now |
|---|---|---|---|
| GAP-09 (forged Landlock status) | Status channel moved out of the workload-writable artifacts dir to run-root `landlock-status/`, bound RW at `/workflo/landlock-status` but in **no** Landlock write allow-list (root rule = read); `landlock_exec.py` opens the file `O_WRONLY\|O_CLOEXEC` **before** `LANDLOCK_RESTRICT_SELF` and writes through the FD (path access is checked at open time, so the workload can neither read nor forge it); host `_landlock_outcome` reads only the new channel — files under `artifacts/` are ignored, missing status = fail closed. `build_runtime_image.sh` creates the bind dest in the image. | **ADR-0026** | `test_landlock_attestation_fails_closed_on_workload_status_only` **green** |
| SEC-005 (attach failure aborts) | `register_process` raises in **both** security modes after recording `CGROUP_ATTACH_FAILED`; `run()` maps it to `run_status=failed`, `failure_stage=<stage>`, emergency teardown, receipt still produced. F-5 compatible-continue superseded. | **ADR-0025** | `test_injected_cgroup_attach_failure_aborts_default_run` **green** |
| GAP-10 (ESRCH on reaped PID) | Attach failure with `errno == ESRCH` returns benignly (membership came from the pre-exec join); genuine failures still raise in both modes. | ADR-0025 §2 | `test_receipt_ignores_esrch_on_reaped_workloads` **green** |
| ABI policy (explicit) | Existing behavior recorded as an ADR (mask to ABI; hardened refuses ABI 0 pre-spawn; compatible records the downgrade; never silent) — no code change. | **ADR-0027** | — |

**Companion tests updated in the same change (none skipped, none loosened):** `test_landlock.py` status path; `test_supervisor_receipt.py` compatible-attach test (now expects the abort — strengthened), ESRCH test added, landlock aggregate fixtures ×2; `test_landlock_gate.py` status helpers (+ assertion that the old artifacts path stays dead); `apps/workflo-cli/tests/test_local_dev_cli.py` dev fixture path; `dev_check.py` status read path.

**Evidence (Day 4, this host):**
- Triage: `pytest packages/sandbox-runtime/tests/test_phase6_gap_triage.py` → **3 passed, 4 failed** — Gap-1 + Gap-3 green; the 4 remaining reds are Gap-2 (nftables ×3) + Gap-4 (timeout) = **Day-5 work, intentionally red**.
- Runtime unit suite (integration/adversarial/triage excluded): **320 passed, 1 skipped** (319 + the new ESRCH test).
- CLI + schema suites: **505 passed**.
- Real-kernel gate (root, bwrap+Landlock+cgroups+nftables+dnsmasq, IPv4 shim): **33 passed in 278.79 s** — first attempt after the channel move failed 20 (bind dest missing in the image: `bwrap: Can't mkdir /workflo/landlock-status: Read-only file system`); fixed by adding the dir to `build_runtime_image.sh`, then green. Log: `/tmp/audit/results/gate-day4.log`.
- Receipt failure path verified in source: `run()` except handler → `_emergency_teardown()` → `run_status=failed`, `failure_stage=self._current_stage` → `_build_receipt()` (payload carries both fields) — an injected attach failure produces a receipt, not a crash.

## 5. Source-only findings (read, not run — unverified at runtime)

- **SRC-01:** `success` in a receipt means teardown was verified, not that tests passed; preflight failures exit 1 (findings) and supervisor exceptions exit 2 (policy blocked) (`exit_codes.py` semantics).
- **SRC-02:** `verify` collapses everything to one `valid` flag and prefers the daemon; `keygen` prints the private key to stdout.
- **SRC-03:** Receipt fields `seccomp_applied`, `no_snapshot_retained`, `source_code_included` are constants; `network_isolated` stays true if network setup failed; evidence hash ignores file names.
- **SRC-04 (never-cut at risk):** model calls default to `direct`, bypassing the Privacy Gateway; the gateway has no spend cap or per-run token and discards token counts (`inference.py` ×2). Plan requires the cap before Day 8.
- **SRC-05:** `security-gate` counts skipped suites as passes and looks for the agent suite under `packages/` instead of `apps/`.
- **SRC-06:** daemon client drops `agent_planner` and `mission` fields — daemon runs cannot enable the agent path as configured.
- **SRC-07:** run preflight does not check for `ip`, `nft` or `dnsmasq` (doctor does; a run on a stripped host would fail later, not at preflight).
- **SRC-08:** `--repo` runs abort if a lockfile has no vendored directory; secret patterns such as `*password*` also drop ordinary source files from the snapshot.
- **SRC-09:** earlier source reading suggested teardown might skip the host veth and dnsmasq; **every completed run in this audit left no veth/dnsmasq/netns behind** (§3). Treat as re-verify-on-Day-5, not as a current defect.
- **SRC-10 (positive, source-only):** Phase 6 items are present in code — Landlock ABI masking, kill-by-cgroup-membership, kill-default seccomp, per-run default-drop nftables (not read back). `run-dev` is the strictest path. BL-02 (API-key creation under forced RLS) and SEC-01 (refresh-token scan allows DoS) were High in the 1-Dec audit; **fix status Unknown** here.
- `backend/` and `frontend/` are Cortex Autopilot (adjacent product — out of scope, must not be extended by Workflo work). `action/`, `infra/`, `examples/`, `ci-templates/` are archived.

## 6. Impact on the 21-day plan

| Plan day | Audit impact |
|---|---|
| D1 (12-23) | Audit ✅ (this file). `doctor` ✅ on audit host — must be re-run on EC2. **EC2 up ❌ and budget alerts ❌ need the owner's AWS account** (no credentials/tooling in this session). |
| D2 | Inputs ready: GAP-01…GAP-13 are the failing-test candidates; GAP-01/02/03 are the three that must not be quarantined or skipped. |
| D3 | Premise contradicted: CI on `main` is already green (§2). Real work is host-side gate reproducibility (nft `inet`) and confirming three consecutive greens on the pilot branch. |
| D4/D5 | GAP-05 (kill tree/timeout), GAP-07 (userns/seccomp args), GAP-10 (cgroup evidence) are exactly these days' targets. |
| D6 | Of the 17 named fixtures: **contained today** — outbound TCP, DNS, loopback/metadata IP, IPv6 egress, host secret reads, write outside rootfs, symlink escape, mount/unshare, ptrace, memory hog, evidence-ledger reachability; **fail today** — hostile postinstall (GAP-01), disk fill (GAP-08), evidence rewrite via status file (GAP-09); **not yet built** — injected cgroup-attach/Landlock-ABI failures, fork bomb (untested this session). |
| D7 Gate 1 | Would fail today on GAP-01, GAP-02, GAP-03. |
| D8 | Blocked by SRC-04 (no cap exists yet). |
| D9 | Blocked by GAP-04 (no sample app runs). |
| D10 | Blocked by GAP-06 (concurrency). |
| D12 | Blocked by GAP-03/GAP-11 (incomplete and failing both show as pass). |
| D13 | npm install path and 15-minute quickstart unverified; docs limitation page not written. |
| D14 | 50-run soak and cost-per-agent-minute unmeasured. |

Never-cut items status: security enforcement = **at risk** (GAP-01, GAP-07); teardown verification = Partial (works when a run completes — GAP-05); evidence/receipt/verifier = **at risk** (GAP-02, GAP-03, GAP-09, GAP-12); Privacy Gateway = **at risk** (SRC-04); limitations page = Planned.

## 7. Conflicts requiring the owner's decision

1. **C1 — Governing docs.** Root `AGENTS.md` names `docs/agent-workspace/WORKFLO-PILOT-MASTER-CONTEXT.md` as controlling; it makes the Codex CLI agent the only production-code writer, ChatGPT (GPT-6) review-only, caps model/API spend at $7.50 ($0.75 reserved), rules out merging to main/deploying/publishing/website code in this repo, and grants standing authorisation for routine work on a task branch. Saving the pasted AGENTS.md at the root would overwrite it. Where the five pasted docs should live is undecided.
2. **C2 — Isolation.** ADR-0022 (**Accepted**) permits only Firecracker/KVM microVMs for production runs; Docker and bwrap are dev/CI only, with no fallback. The plan runs partners' code in namespaces on one host. Gate B has not passed and no KVM host is listed. `PRODUCTION-CLOSURE.md` (2026-12-14) says **NO-GO**. The draft Gate-1 contract on `arena/ad952c54-workflo` labels everything `development_only` — one possible reconciliation, not a decision.
3. **C3 — CLI and dashboard.** ADR-0024 (**Accepted**, 2026-11-28) selects a native Go CLI and blocks substantial dashboard work until the first microVM receipt milestone; the pasted docs keep the Python CLI + npm package and build the dashboard and Inspector on Day 12.
4. **C4 — Receipt version.** Pasted docs say v3; code emits v4 (`workflo run`) and v5 (`run-dev`).
5. **C5 — Day-3 premise.** Plan says Linux CI is partial/flaky; `main` is green (§2). Decide whether Day 3 becomes branch-stability work instead. **Resolved 2026-12-23 with data (§2A):** no flakiness in the current era — historical "flakiness" was concurrency cancellations; the only current red is the intentional Day-2 triage tests. No owner decision needed.

### Decisions (owner, 2026-12-22)

- **C1 → replace, applied.** The five documents (AGENTS, CONTEXT, PRD, DESIGN, TECH_STACK) were re-pasted and are now at repo root, verbatim from the owner. Root `AGENTS.md` was overwritten (old file preserved in git history at `c3c8441`); the other four are new files. Retired with the old AGENTS.md: the Codex-only production-writer mandate (PILOT-007), the USD 7.50 / 0.75 model-spend caps, the "do not merge to main" standing order, and its pointer to `docs/agent-workspace/WORKFLO-PILOT-MASTER-CONTEXT.md`. The master-context file stays in the tree as history; where it disagrees with the five landed docs, the five win. Budget rules now come from the landed docs: USD 100 AWS, model API separately capped before Day 8.
- **C2 → development-only.** The namespace pilot proceeds with every receipt/badge labelled `development_only` (draft Gate-1 contract style). ADR-0022 is **not** amended; this entry is the plan-vs-ADR conflict log the choice requires. Any stronger claim waits for Gate B.
- **C3 → plan wins (pilot scope).** Python CLI + npm package + Day-12 dashboard/Inspector are in scope. ADR-0024 stays Accepted but is **superseded-in-practice for the pilot**; the Go CLI is post-pilot.
- **C4 → v4.** `packages/workflo-schema` v4 (what `workflo run` emits) is the pilot receipt format; the landed docs' "v3" is stale wording to correct in a later docs pass. `run-dev` v5 stays development-only.
- **C5 → resolved 2026-12-23 (evidence, §2A):** cancelled runs = `cancel-in-progress` concurrency; zero real failures on `main` since 12-04; current red = Day-2 triage tests only. Day 3 proceeded as planned (CI forensics + 3 green security runs + outreach draft).
- **Cortex name → assumed confirmed.** The landed AGENTS.md/CONTEXT.md are the founder's own text and use "Cortex" throughout, with an inline note to stop and ask if it means something else. Treated as confirmed for documentation purposes; mapping the existing Agent Runtime onto the Cortex spec still requires an ADR before any code change (AGENTS.md header).

## 7A. Day-1 open questions — answered from code

**PRD §14:**

1. **Phase 7B `inspect`/`explain`:** Implemented — `apps/workflo-cli/src/workflo_cli/inspect_commands.py` and `explain_commands.py` exist and are wired into the CLI; the workflo-cli suite (170) is green, though whether it covers these commands was not verified. Not executed during this audit → **Implemented / Tested (suite) / runtime behavior Unknown**.
2. **Which Phase 6 gaps remain open:** Landlock ABI masking — implemented (`landlock.py` masks rights to the running kernel's ABI before creating the ruleset; ABI 2 applied here) but the attestation input is workload-forgeable (**GAP-09**). nftables per-run scope — default-drop rules built per run (`network.py`) but **never read back after apply**, IPv6 filtering untested, and concurrent runs collide on the fixed subnet (**GAP-06**). cgroup attach — pre-exec join implemented (`bwrap.py:196-203`) and limits enforce (memory hog contained), but the receipt attestation is wrong (**GAP-10**) and fail-closed-on-attach-failure was not injected. teardown/kill — verified on every completed run, but the timeout path fails to kill the tree (**GAP-05**). Open: GAP-05, GAP-06, GAP-09, GAP-10, plus nft read-back.
3. **Receipt schema / canonicalization / exit codes:** code emits **v4** from `workflo run` (**v5** from `run-dev`) — not v3 (C4). Canonicalization is the RFC 8785 (JCS) subset defined in `packages/workflo-schema/src/workflo_schema/contracts/canonical.py` (ADR-0016): keys sorted by code unit, no insignificant whitespace, ASCII keys only, integers/strings only (floats rejected), `null` preserved, digests `sha256:<64 hex>`. Exit codes (`exit_codes.py`): **0** verified, **1** findings, **2** policy blocked, **3** execution failed, **4** verification failed, **5** configuration, **6** infrastructure.
4. **Agent decision loop:** host-side — `packages/sandbox-runtime/src/sandbox_runtime/planner.py` drives the session and exchanges `plan.json` / `observations.json` with the sandbox (6 batches, 40 calls). It reaches the model through `apps/worker-engine` (`model/cloud_llm.py`) using `llm_config.py`; with no LLM configured every audit run used the deterministic `task-spec` fallback (seen in run stderr). Network route defaults to **`direct`, bypassing the Privacy Gateway** (GAP-13/SRC-04) — contrary to AGENTS.md §7 until fixed.
5. **Signing-key storage:** per-run **ephemeral** Ed25519 key generated in the CLI; only the public key is persisted (`~/.config/workflo/keys/<fingerprint>.pub.pem`, `main.py:286-310`) so local `verify` can resolve it. `workflo keygen` prints the private PEM to stdout and can `--provision` the public key to the control plane (`/v1/auth/keys`). No KMS/HSM; no stable cross-run trust root (**GAP-12**). DESIGN ADR-0004 (signing-key storage) not yet written.
6. **Cortex name:** yes for documentation purposes — the landed AGENTS.md/CONTEXT.md are the founder's own text and use it throughout (stop-and-ask note acknowledged). Mapping the existing Agent Runtime onto the AGENTS.md spec still requires an ADR first (AGENTS.md header).

**DESIGN §15:**

1. **Real receipt schema vs §7:** real = **v4** (see PRD §14.3). Divergences from DESIGN §7/Appendix A: version 4≠3; top-level shape is `run_report` / `teardown_proof` / `security_attestation` / `evidence_binding` / `canary_check` / `lifecycle_events`, not the illustrative `stages[]`+`security`+`evidence`+`status` blocks; stage names and status vocabulary differ (§7B items 2-3).
2. **Agent Runtime location and network route:** decision loop host-side (`planner.py`); tools implemented in `apps/worker-engine/agent_tools.py` (`http_get`, `http_post`, `read_log`, `list_files`, `read_file`) — a different set from AGENTS.md's spec tools (§7B item 4). Model route: default `direct`, **not** the gateway (GAP-13).
3. **Teardown kill method:** by **cgroup membership** plus a process registry, not bare PID (SRC-10); runtime evidence: `cgroup_drain: {drained: true, killed: 1}` in `destroyed` events and procs/cgroup/netns/workspace True on every completed run. Weak spot: the timeout path (GAP-05).
4. **Evidence written host-side:** **Yes** — `evidence.py` keeps the hash-chained ledger host-side and mounts only `artifacts/` into the sandbox; adversarial check `test_ledger_not_reachable` passed. Caveat: `artifacts/` itself is sandbox-writable (GAP-09).
5. **Minimum Landlock ABI:** code is ABI-aware and masks rights to the running kernel — base filesystem rights = ABI 1 (Linux 5.13), `REFER` = ABI 2 (5.19), `TRUNCATE` = ABI 3 (6.2) (`landlock.py:20-23,55+`). Expected targets: Ubuntu 22.04 (5.15) → **ABI 1**, Ubuntu 24.04 (6.8) → **ABI 3**; this audit host (Debian, 6.1) reports **ABI 2** via `doctor`. Not verified on actual Ubuntu images (EC2 not up). Unsupported-ABI policy (abort vs record reduced enforcement) is DESIGN ADR-0008 — not yet written; `workflo run` has no hardened flag (GAP-07).
6. **Simplest honest pilot trust-root:** the current default (per-run ephemeral keys) gives a third party nothing to check (**GAP-12**). Simplest honest option: one pilot keypair via `workflo keygen`, fingerprint published in docs/landing page, public PEM shipped with the npm package and/or served by the control plane's trust-keys route (route listed in DESIGN Appendix C; presence in code **Unknown**), `verify` resolving `--pubkey` → local store → published root; publish the single-host, non-HSM key limitation. Requires ADR-0004 before implementation.

## 7B. Doc-vs-repo mismatches (starter-prompt list)

1. **Receipt version:** docs say v3 (PRD EV-003, TECH_STACK §2.1, CONTEXT §16); code emits v4/v5. → C4 decided: **v4 is the pilot target**; docs need a correction pass.
2. **Stage names:** DESIGN §4.1 lists `RESOLVE` and `REPORT`; code (`run_state.py`) has `config` and `app` instead — both total 12, but the sets differ: preflight, config, snapshot, deps, rootfs, isolation, probes, tests, app, agent, teardown, receipt.
3. **Status vocabulary:** DESIGN §4.2 primary outcomes (`verified_success`, `tests_failed`, `incomplete_evidence`, `cleanup_unverified`, `failed_before_execution`, `unsigned`) do not exist in receipts — code emits `run_status: completed|failed` + `failure_stage` (and labels failing tests SUCCESS, GAP-11).
4. **Agent tools:** AGENTS.md §6 specifies `http_probe`, `read_app_log`, `get_health`, `list_endpoints`, `record_note`, `finish`; code implements `http_get`, `http_post`, `read_log`, `list_files`, `read_file`. Needs reconciliation via ADR — no silent rewrite (AGENTS.md header).
5. **Agent budgets:** AGENTS.md §8 specifies 20 steps / 40 calls / 300 s / 60,000 tokens / 16 KB per tool / 2 sessions; `planner.py` implements 6 batches / 40 calls. Step/token budgets unevidenced (no agent mission was run).
6. **CI premise:** docs report Linux CI partial/flaky; `main` is green (§2, conflict C5).
7. **Hardening spec:** CONTEXT §6 cites `docs/security/security-hardening-spec.md` (494 lines) — **absent from the tree**; nothing to audit against.
8. **Staffing/budget:** old root AGENTS.md (Codex-only writer, USD 7.50 cap, no-merge order) vs landed AGENTS.md — resolved by **C1** (old rules retired, history preserved).
9. **CLI choice:** ADR-0024 (Accepted) native Go CLI vs landed plan's Python CLI + npm — resolved by **C3** (plan wins for the pilot; ADR-0024 superseded-in-practice for pilot scope).
10. **Isolation:** ADR-0022 (Accepted) microVM-only, `PRODUCTION-CLOSURE.md` NO-GO vs namespace pilot — resolved by **C2** (development-only labelling; no ADR change).
11. **npm CLI:** TECH_STACK marks "Existing Workflo CLI via npm" [E] — package exists but was never exercised here (Unknown).
12. **EC2 baseline:** PRD FR-002 wants `doctor` output matched to an EC2 STATUS baseline — EC2 not up (owner action, §8).

## 8. Acceptance checklists

### Day 1 (executed 2026-12-22)
- [x] Audit performed; this file covers every component in the tree (§3), with evidence (§1–§4) and conflicts recorded (§7).
- [x] Five pilot docs landed at repo root per C1; PRD §14 and DESIGN §15 open questions answered (§7A); doc-vs-repo mismatches listed (§7B).
- [x] `workflo doctor` reports Landlock, cgroup v2 and nftables — on the **audit host** (§1).
- [ ] EC2 host up and `workflo doctor` re-run there — **owner action needed** (AWS credentials are not available to this session; never post them in chat).
- [ ] AWS budget alerts at $50 and $80 live — **owner action needed** (AWS console).
- [ ] Model API spend cap in place before Day 8 — currently no cap exists (SRC-04).
- [x] No runtime code changed on Day 1 (audit only).

### Day 2 (executed 2026-12-22, plan date 12-24)
- [x] Which of the 4 Phase-6 gaps remain open — established from source; final list in §4 "Day-2 Phase-6 triage".
- [x] Each open gap has a test that fails while the gap exists — 7 tests, all red for the right reason (`test_phase6_gap_triage.py`; runtime unit suite 7 failed / 319 passed, only the new file red).
- [x] Existing suite untouched — no existing test modified, skipped or loosened.
- [x] Companion changes for the fix PRs recorded (§4 triage notes + `docs/backlog.md`).

### Day 3 (executed 2026-12-23, plan date 12-25 — running 2 days ahead)
- [x] Root causes of the "flaky" CI premise found — C5 resolved with run-level data (§2A): concurrency cancellations, zero real failures on `main` since 12-04, current red = intentional triage tests only.
- [x] Security integration suite run on a real-kernel host — **3 consecutive green runs: 33 passed ×3** (277.98/277.75/277.67 s), no test quarantined, skipped or loosened (§2A).
- [x] Partner invite list + outreach message drafted — `docs/pilot/outreach-DAY03.md` (12 slots, template, follow-up rules).
- [ ] Outreach **sent** to ≥10 candidates — **owner action**: the draft needs the founder's names and send button (no mail access in this session).
- [ ] EC2 run of the same suite — owner-blocked (AWS), folds into the Day-1 EC2 item.

### Day 4 (executed 2026-12-23, plan date 12-26 — running 3 days ahead)
- [x] Cgroup attach failure fails closed in the **pilot default mode too** — `register_process` raises in both modes (ADR-0025, supersedes F-5); triage `test_injected_cgroup_attach_failure_aborts_default_run` green.
- [x] With the failure injected, the run aborts, no target code executes, and the receipt shows the failure stage — verified in source end-to-end (`run()` except → emergency teardown → `run_status=failed`, `failure_stage=<stage>` → receipt) + unit tests.
- [x] Landlock ABI mismatch handled explicitly — policy recorded as ADR-0027 (mask to ABI; hardened refuses ABI 0 pre-spawn; compatible records the downgrade; never silent).
- [x] Landlock attestation channel is no longer workload-writable — GAP-09 fixed (ADR-0026): FD-based status in a run-root dir outside the write allow-list; triage `test_landlock_attestation_fails_closed_on_workload_status_only` green.
- [x] ESRCH on already-reaped workloads no longer falsifies `cgroup_attached` (GAP-10) — triage test green; new unit test added.
- [x] Enshrining/companion tests updated in the same change; **nothing skipped or loosened** (§4 Day-4 resolution).
- [x] Fast suites green: runtime **320 passed, 1 skipped**; CLI+schema **505 passed**; triage **3 passed / 4 failed** (remaining 4 = Day-5 gaps by design).
- [x] Real-kernel gate after the changes: **33 passed, 278.79 s** (root, shim, `/tmp/audit/results/gate-day4.log`).
- [x] Harness rebuilt after the environment reset (venv, bwrap 0.11.0, dnsmasq 2.92, runtime image incl. new status dir, fixture `6402f6c6`, IPv4 shim).
- [ ] Security Reviewer pass on this change (ADR-0025/0026 + register_process + wrapper FD flow) — **required before merge** per AGENTS.md; flagged on the PR.
- [ ] EC2 run of the gate — owner-blocked (AWS), folds into the Day-1 EC2 item.

## 9. Next steps

1. ~~Owner decisions on C1–C5~~ — C1–C4 decided (§7); **C5 resolved with evidence (§2A)**.
2. ~~Days 2-4~~ — done: triage + red tests (§4), CI reconciliation + 3 green runs + outreach draft (§2A), **cgroup fail-closed + Landlock attestation channel + ADR-0025/0026/0027 (§4 Day-4 resolution)**. Next: **Day 5** — remaining triage reds: nftables scope/read-back (GAP-06 ×3, BL-A GAP-02) and timeout kills the whole process tree (GAP-05); then Day 6+ per plan.
3. Founder: send the outreach (≥10 candidates, `docs/pilot/outreach-DAY03.md`); EC2 + budget alerts still pending; decide backlog BL-A (GAP-01/02/03 scheduling) and BL-C (integration-gate step `if: always()`).
4. Rebuild note: harness (venv/bwrap/dnsmasq/image/fixture/shim) rebuilt 2026-12-23 (second time, Day-4 reset) — it lives outside the repo and dies with each environment reset; commands in §1/§2A.
5. Unread at time of writing (source-only until read): control-plane auth/dispatch internals, `apps/dashboard` pages, `packages/npm-workflo`, `action.yml`, `docs/pilot/SHARED-QA-WORK-ORDER.md`, PR #139 plan docs, master-context §18 middle (read was truncated).
