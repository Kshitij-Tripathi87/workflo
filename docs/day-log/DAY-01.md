# Day 1 report — baseline audit (executed 2026-12-22; plan dates Day 1 as 2026-12-23)

Day 01 summary: full pre-pilot audit of `c3c8441` on branch `arena/78ea5b42-workflo`; `STATUS.md` created covering every component; five pilot docs landed per owner decision; no runtime code changed.

## Done (with evidence)

- **Test suites:** 13 Python suites, **1,932 passed, 0 failed, 42 skipped** (raw logs were in `/tmp/audit/results/` — wiped by environment reset; per-suite table preserved in `STATUS.md` §2).
- **Real-kernel gate:** 33/33 integration tests pass with an IPv4-only nftables shim (279 s). Unmodified on this host: 11 failed / 16 passed / 6 errors, all from missing `CONFIG_NF_TABLES_INET` — host limit, not a repo defect; CI runs the same suite green.
- **CI:** every push workflow green on `main` at `c3c8441`; `linux-gate` last 40 runs: 34 success, 6 cancelled, 0 failed. Contradicts the plan's "flaky CI" premise (conflict C5).
- **`workflo doctor`:** READY on the audit host — Landlock ABI 2, cgroup v2, nftables, dnsmasq, bwrap, seccomp all present.
- **13 reproduced defects with runtime evidence** (`STATUS.md` §4), the three critical/high ones being:
  - GAP-01: repo code runs on the host as root during dependency install (npm `postinstall` reproduced end-to-end; run still SUCCESS).
  - GAP-02: workload forges its own test counts; signed receipt says 250/250 and `workflo verify` passes while evidence stdout says 2 failed.
  - GAP-03: five ways to get SUCCESS/exit 0 while testing nothing (incl. a seccomp-killed pytest).
- **Owner decisions C1–C4 recorded** (`STATUS.md` §7): five docs landed at repo root (old AGENTS.md retired to history); namespace pilot proceeds with `development_only` labelling (ADR-0022 unchanged); Python CLI + npm + Day-12 dashboard win for pilot scope (ADR-0024 superseded-in-practice); receipt **v4** is the pilot target.
- **PRD §14 and DESIGN §15 open questions answered from code** (`STATUS.md` §7A); **12 doc-vs-repo mismatches listed** (`STATUS.md` §7B).

## Not done / slipped (why)

- **EC2 host + `doctor` re-run there:** needs the owner's AWS account — no credentials in this session.
- **AWS budget alerts ($50/$80):** owner action in the AWS console.
- **Model API spend cap:** no cap exists in code yet (GAP-13/SRC-04); due before Day 8.
- **Tamper-probe of `workflo verify`** (signature bit-flip, field mutation, evidence mutation): harness wiped by environment reset before it ran; rebuild harness first, then run — Day 7 needs it anyway.
- **Daemon (`workflod`) path, `--repo` mode, agent mission end-to-end:** not exercised; marked Unknown in `STATUS.md` §3.
- **42 test skips:** reasons not read.

## New failures or risks found

- GAP-01…GAP-13 as listed in `STATUS.md` §4. Gate 1 (Day 7) would fail today on GAP-01/02/03. Never-cut items at risk: security enforcement, evidence/receipt/verifier, Privacy Gateway.
- Audit harness (`/tmp/audit`, `/opt/workflo`) destroyed by an environment reset late on Day 1; rebuild commands in `STATUS.md` §1.
- `arena/ad952c54-workflo` remote branch holds one docs commit on top of baseline (Gate-1 contract draft etc.) — not merged; noted only.

## Decisions made (refs)

- C1 replace governing docs → applied (`STATUS.md` §7, 2026-12-22).
- C2 development-only labelling for the namespace pilot → applied (conflict log entry, no ADR change).
- C3 plan wins for pilot scope (Python CLI/npm/dashboard) → applied.
- C4 receipt v4 is the pilot target → applied; docs "v3" wording needs a correction pass.
- C5 (Day-3 CI premise) left open.
- Cortex name treated as confirmed for docs; runtime mapping still requires an ADR (AGENTS.md header).

## Acceptance criteria status

- [met] `STATUS.md` covers every component, with evidence and status words.
- [met] Open questions in PRD §14 and DESIGN §15 answered from code.
- [met] Doc-vs-repo mismatches listed.
- [met] No runtime code changed.
- [met] `doctor` reports Landlock/cgroup v2/nftables — audit host only.
- [not met] EC2 up + doctor there — owner action.
- [not met] Budget alerts live — owner action.

## Scope cuts proposed

None yet — Day 1 is audit-only. If Day 2-3 slip, the plan's cut order applies (Inspector polish → GitHub Action → Express profile → dashboard agent views); never-cut items are named at risk in `STATUS.md` §6 and must be escalated, not cut.

## Tomorrow's first task

Rebuild the audit harness (STATUS.md §1), then Day 2: write one failing test per open gap, starting with GAP-01 (host code execution during DEPS) — test first, smallest fix, verify on the real kernel, update `STATUS.md` in the same change.

## Budget check

- AWS spend: not measurable from this session (no AWS access); owner to confirm alerts are live before any EC2 work.
- Model/API spend this session: **$0** (no model calls made; no gateway configured).
