# Workflo — Execution Runbook (How the Plan Gets Done)

**Companion to:** `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`  
**Status:** APPROVED by the product owner on 30 November 2026 (checkpoint C0) with the decisions recorded in §2, §3 and `docs/pilot/DECISIONS-AND-STATUS.md` (PILOT-007). Only the approved setup and baseline tasks (§7, through P2-01 drafts) are authorized.  
**Prepared:** 30 November 2026 from an inspection of the current workstation and GitHub `main@6391996`.

This document answers *how*: who does what, on which machines, in what loop, where evidence lives, when work stops for the owner, and which tasks run first.

**2 December checkpoint update:** Independent review ACCEPTED C1 at `2deb946`.
PILOT-011 records its limits and the recommendation for foundation-only P3 plus
P2/C2 reconciliation. Explicit product-owner execution authorization is now
recorded by PILOT-012 for foundation-only P3 and P2/C2 reconciliation. See
`NEXT-STAGE-CONTRACTS.md`; BL-02 stays in P5.7 behind C2 and specific
written C3 authorization. P3.5 must expose its failure, and P3 cannot close fully
green while BL-02 remains unresolved. No P5 or donor integration is authorized.

---

## 1. Principle: the agent does the work, evidence and the owner decide

| Activity | Done by the implementation agent | Requires the owner / independent reviewer |
|---|---|---|
| Planning, task contracts, design notes | Yes | Approve phase plans and contract freezes |
| Writing production code and tests | Yes | — |
| Running unit / contract / integration tests | Yes | — |
| Running real Firecracker/KVM tests | Yes, on a host you authorize | Provide the host; review results |
| Security, crypto, tenancy, KVM, release claims | Prepares evidence | **Approves** — the agent never approves its own work (AGENTS.md rule 10) |
| Ratifying ADRs, approving contracts | Drafts | **Decides** |
| Generating production signing keys, secrets | Never | You generate and hold them |
| Merging to `main`, releasing, deploying production | Prepares and can execute when explicitly instructed | **Authorizes each time** |
| Pilot acceptance (M1/M2) | Assembles evidence packet | **Accepts or blocks** |

"Production testing done by the agent" therefore means: the agent runs the real-KVM, staging and pilot test suites and produces the evidence packet; you (and, for security-sensitive items, an independent reviewer) accept it.

---

## 2. Roles (owner decision D-01 — approved)

| Role | Proposed |
|---|---|
| Product owner | You |
| Single implementation agent | The agent described in this runbook (Codex CLI agent). Owns all production code, tests, fixes and evidence generation. Supersedes the DeepSeek assignment in AGENTS.md and the Sonnet assignment in the agent-workspace runbooks. No second agent makes competing production-code changes |
| Independent reviewer | ChatGPT (GPT-6), review-only: reviews sensitive diffs, test results and evidence. Not an implementation agent. Mandatory for Tier 3 changes (auth, RLS, source custody, sandbox, egress, credentials, signing). Self-review is never independent approval |
| Human security reviewer | You, or someone you name, for signer, tenancy and real-KVM acceptance |

---

## 3. Environments

| Tier | Machine | What it can prove | Status today |
|---|---|---|---|
| **T1 — Local dev** | This WSL2 workstation (x86_64, 12 vCPU, 7 GB RAM, VT-x present) | Unit, contract, Go CLI, control plane with real PostgreSQL, runner protocol, offline verifier | Go 1.25.5, PostgreSQL 16.16, pnpm 9.12.0, CPython 3.11/3.12 installed (PILOT-008). **Missing:** working Docker, `/dev/kvm`, Firecracker/jailer (not authorized) |
| **T2 — Dev KVM** | Same WSL2 with nested virtualization enabled | Firecracker boot, vsock, cgroup/netns plumbing — **development evidence only** (nested, non-representative host) | Not available: `/dev/kvm` absent; no `.wslconfig` |
| **T3 — Acceptance KVM host** | Owner-authorized Linux x86_64 bare metal (or a cloud VM with nested-virt/bare-metal KVM) | Gate B, M1 acceptance (`REAL_KVM_TESTED`) | **Missing — D-10** |
| **T4 — Staging pilot** | Owner host: control plane + Postgres + one KVM runner | Deployment, restore drill, staging M1 run | Built in P13 |
| **T5 — Pilot** | Design-partner KVM host + self-hosted control plane | Pilot operation | P14 |

Rules:
- T2 results are labelled `DEV_KVM (nested WSL2)` and can never close Gate B or M1.
- Docker/bwrap/namespace runs are labelled `DEV_ONLY` and never count as microVM evidence.
- If T3 is unavailable, P8/P10 stay **BLOCKED**; work continues on everything else.

### 3.1 One-time setup (owner actions)

| # | Action | Why |
|---|---|---|
| S1 | **Approved (PILOT-007) and done (PILOT-008):** Go (official, checksum-verified), pnpm, PostgreSQL 16, Python 3.11/3.12 via uv — inside the WSL development environment only. **Firecracker and jailer are NOT authorized by S1**; their installation belongs to P8.1 and needs separate owner approval for a specific authorized host | Toolchains were missing |
| S2 | **Not approved yet.** Leave `.wslconfig` unchanged. If later approved: `[wsl2]` `nestedVirtualization=true`, then `wsl --shutdown`; results are DEV_KVM only and never real-KVM acceptance | Optional dev Firecracker work |
| S3 | Provide T3 access (SSH to a dedicated test host, no production data, no shared credentials) | Gate B / M1 |
| S4 | **Approved.** Clean worktree from `origin/main`; the existing checkout is preserved untouched (no reset/clean/stash/overwrite) | Clean baseline |
| S5 | Fix Docker Desktop WSL integration or confirm Docker is not needed (Postgres runs natively instead) | Some legacy CI jobs use Docker |

### 3.2 Workspace layout

```text
<repo>          existing checkout (left untouched)
<repo>/.worktrees/impl-<task-id>   one worktree per task, from the base SHA (`.worktrees/` is listed in .git/info/exclude)
<repo>/.worktrees/.toolchains/     Go, pnpm, PostgreSQL 16, uv-managed Python (not committed)
/tmp/workflo-env/                              Postgres data dir and build caches (ephemeral)
```

---

## 4. The per-task loop

Every work package in the master plan runs through the same loop.

1. **Contract** — write the task contract (master plan §5.3) in the tracker/issue: base SHA, allowlist, acceptance commands, evidence class, stop conditions.
2. **Inspect** — read only the relevant source and tests; record current behavior.
3. **Red** — add or identify a failing test that captures the requirement (or reproduce the defect).
4. **Implement** — smallest coherent change inside the allowlist.
5. **Local checks** — formatter, linter, type checker, unit tests for the touched module.
6. **Integration** — affected contract/integration suites (real Postgres where relevant).
7. **Negative/security tests** — required for any boundary change.
8. **Self-review** — `git diff --stat`, `git diff --check`, allowlist check, secret scan of the diff.
9. **Evidence** — save commands, exit codes, counts and artifact digests (§5).
10. **Handoff** — PR/branch with the report; independent review for Tier 3.
11. **Fix** — address confirmed findings; rerun the exact failing case plus regression suite.
12. **Close** — update `docs/pilot/DECISIONS-AND-STATUS.md` with status and evidence class.

Stop rules: two bounded attempts on an unexplained failure, then a diagnostic note; stop immediately on ADR conflict, secret exposure risk, need to weaken a gate, or need for an undecided contract.

---

## 5. Evidence handling

```text
docs/pilot/evidence/<task-id>/
  REPORT.md            task contract + result summary
  commands.log         exact commands with exit codes
  results/*.txt|xml    test outputs (junit where available), bounded
  SHA256SUMS           digests of every artifact referenced
```

- Large or binary artifacts (VM images, receipts bundles) are stored outside Git with their digests recorded in `SHA256SUMS`.
- No secrets, tokens, customer source or private keys in evidence.
- Every report states the environment class: MOCK / LOCAL_INTEGRATION / DEV_KVM / REAL_KVM / OFFLINE_VERIFIED.

---

## 6. Owner checkpoints — nine checkpoints, C0 to C8 (work pauses at each)

| Checkpoint | After | You decide |
|---|---|---|
| C0 | This runbook + master plan | Approve roles (D-01), environments, setup S1–S5 |
| C1 | P1 baseline report + disposition matrix | Accept dispositions (keep/harden/rewrite/freeze) |
| C2 | P2 contract drafts | Ratify ADR-0015…0020; approve `/v2`, runner protocol, CLI contract |
| C3 | Each Tier 3 task (auth, RLS, runner identity, signer, network) | Approve before implementation; review after |
| C4 | P8 Gate B evidence | Accept/reject real-KVM evidence |
| C5 | P10 M1 evidence packet | M1 ACCEPTED or BLOCKED |
| C6 | P12 release candidate | Authorize release |
| C7 | P13 staging | Authorize pilot deployment |
| C8 | P14 pilot report | M2 acceptance; P15 priorities |

Between checkpoints the agent proceeds autonomously through READY tasks.

---

## 7. Sequenced first tasks (ready once C0 passes)

| Task | Phase | Objective | Output / acceptance |
|---|---|---|---|
| P0-01 | P0 | **DONE** — clean worktree `impl/p0-baseline` from `origin/main` `6391996`; original checkout preserved (hash evidence) | `git worktree list`; base SHA in status log |
| P0-02 | P0 | **DONE** — AGENTS.md (outside the Turborepo block), master context and 32 historical staffing docs aligned with D-01 | Commit `697a246`; review pending |
| P0-03 | P0 | **Committed and pushed** on `impl/p0-baseline` (`697a246`, plus correction commit). **Outstanding:** documentation review PR creation and review | PR with both files |
| P1-01 | P1 | **DONE** — toolchains installed with provenance notes | `baseline/BASELINE-REPORT.md` §1 |
| P1-02 | P1 | **DONE** — Rerun schema export check + schema tests | Counts vs reported 312 |
| P1-03 | P1 | **DONE** — Rerun Go CLI suite (`-race`, vet, gofmt, cross-builds) | Counts; binary digests |
| P1-04 | P1 | **DONE** — Rerun Python CLI, control plane, worker, worker-engine, sandbox-runtime smoke | Counts vs reported baselines |
| P1-05 | P1 | **DONE** — Real PostgreSQL RLS integration test with non-owner, no-BYPASSRLS role | Pass/fail + DB role evidence |
| P1-06 | P1 | **DONE** — Dashboard lint/build; TS contracts/events tests | Counts |
| P1-07 | P1 | **DONE** — CI workflow audit (17 workflows) | `CI-AUDIT.md` |
| P1-08 | P1 | **DONE** — Script audit (`scripts/`, root installers) | `SCRIPT-AUDIT.md` |
| P1-09 | P1 | **DONE** — Security spot audit (OAuth sealing, startup guards, direct inference, voice keys) | Severity-ranked findings |
| P1-10 | P1 | **DONE (proposed)** — component disposition matrix | `baseline/DISPOSITION.md` → checkpoint C1 |
| P2-01 | P2 | **DRAFT** — `/v2` + runner protocol, error registry, SourceSpec V2, CLI contract, pilot profile (prose draft; OpenAPI and golden fixtures follow C2 approval) | `contracts/M1-INTERFACE-DRAFT.md` → checkpoint C2 |

P3 (CI/script rewrite) starts after P1-07/P1-08 and runs alongside P2.

---

## 8. Reporting cadence

- **Per task:** report in the format of master plan §9.4 (SHA, changed files, commands, pass/fail/skip, environment class, digests, gaps).
- **Per phase:** short phase report with gate status and remaining blockers.
- **At each checkpoint:** a decision memo listing exactly what you must approve and the evidence behind it.

---

## 9. Constraints you should know

1. **No KVM here today.** Firecracker work beyond fakes needs S2 (dev only) and S3 (acceptance).
2. **Network is sandboxed.** Every toolchain or package download needs your approval.
3. **Model usage metering.** The $7.50 ledger covers metered API calls. This agent session's own usage is not visible to it; reconcile it from your billing console if it counts toward the cap.
4. **Self-approval is prohibited.** Security, crypto, tenancy, KVM and release claims need you or an independent reviewer.
5. **Secrets stay with you.** Production signing keys, KEKs, GitHub App secrets and partner credentials are generated and held by you; the agent works with test keys only.
6. **Nested WSL2 KVM is not acceptance evidence.** It accelerates development only.
