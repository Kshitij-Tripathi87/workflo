# GATE-1 — Real run loop, honestly labelled (development profile)

**Status:** DRAFT — proposed for owner review. **Implementation status:
NOT_STARTED.** No production code is authorised by this draft.
**Decision recorded:** none yet (owner decisions in §7 are open)
**Prepared:** 21 December 2026, from `main` baseline
`c3c8441cd913269363d3a966f160391edabce831`
**Tier:** 3 — touches sandboxing/egress, source custody and receipt
signing. Independent review (GPT-6, review-only) and the human/security
review required by the execution runbook remain mandatory.
**Writer authority:** `AGENTS.md` under owner decision PILOT-007 is the
single authoritative staffing statement: the Codex CLI agent is the sole
production writer; ChatGPT (GPT-6) is review-only. `AGENTS.md`'s standing
authorisation covers routine pilot execution, but this contract still
requires its §7 owner decisions before implementation begins, because it
freezes a new external entry point (GitHub Action → control plane) and a
new claim surface (development-only receipts shown to external projects).

Parent plan: `docs/business/FINAL-PLAN-CUSTOMERS-SECURITY-AND-SCALE.md`
(Gate 1). Companion corrections: agents catalogue and current status in
`docs/product/WORKFLO-PRODUCT-ARCHITECTURE-RUN-GUIDE.md` §§8, 12.

## 1. Goal and honest-labelling invariant

A developer opens a pull request in a real repository and receives a real
verification result: the repository's own tests plus the fixed security
probes execute in the **development** sandbox profile against the exact
head commit, evidence is collected, a deterministic QA classification is
produced, and a **development-only** receipt is issued that
`workflo verify` checks offline.

Invariants that may not be weakened to reach this goal:

1. **Development-only means development-only.** Every receipt, badge,
   status text and evidence packet produced under this contract carries
   trust `development_only` (non-microVM). No UI text, commit status or
   documentation may call this "strict", "trusted", "isolated" or
   "verified" without the development qualifier. Gate B (real KVM /
   Firecracker) is Gate 2 and is **not** satisfied by anything here.
2. **Four dimensions stay separate:** Execution, QA, Trust, Receipt
   (plus Mission). Missing evidence renders as missing
   (`Not evaluated` / `Unverified` / `Unavailable` / `Inconclusive`),
   never as a pass. A completed mission never advances any of the four.
3. **Exact commit, idempotent.** The run binds the full 40-character head
   SHA. Replaying the same idempotency key with the same input returns
   the original run; the same key with different input conflicts.
4. **No fallback confusion.** The development runner is the only runner
   this contract uses, and it is never presented as a fallback path for
   strict production runs (ADR-0022: strict runs have no fallback).
5. **Source custody.** Repository code executes only inside the existing
   development sandbox (no network, resource-limited, read-only root,
   tmpfs workspace, canary, verified teardown). Credentials for the
   control plane stay outside the sandbox. No hosted model receives
   source under this contract; the deep/aggressive model tiers are out
   of scope (real-model acceptance is not established —
   `P4_ACCEPTANCE.md` Gates 4–5 unproven).

## 2. Entry prerequisites (Gate 0 dependency)

Gate 1 engineering may proceed in parallel, but **no external pilot may
be invited on the result until Gate 0 closes**. The following are
prerequisites for the Gate 1 exit test to be presented as pilot-ready,
and each must be evidenced, not asserted:

- **SEC-08 / SEC-04:** API-key lookup and the six tables without RLS
  remediated per the drafted contract, with PostgreSQL negative tests
  passing with zero skips under the restricted runtime role. (At HEAD,
  no CP001-A/SEC evidence packet is recorded in the repo; `DECISIONS-AND-
  STATUS.md` ends at PILOT-013, 2 December.)
- **HARD-01:** production mode fails closed on mistyped/weak
  configuration instead of falling back to development settings.
- **CP001-A evidence packet + independent review** for the token
  lifecycle work, recorded with exact SHAs.
- **Compose path proven on a Docker-capable machine** if the pilot
  install instructions rely on it; otherwise the pilot install path is
  the proven launcher path only, and the docs must say so.

If any prerequisite is still open at Gate 1 exit, the exit test may be
recorded as **DEVELOPMENT_LOOP_PROVEN / PILOT_NOT_READY** with the open
items listed. It may not be recorded as a pilot pass.

## 3. Scope

### In scope

1. **GitHub Action → control plane.** Extend the existing root Action
   ("Workflo QA Tests", `action.yml`) — or add a sibling control-plane
   mode to it — so a CI step can submit an idempotent run for the exact
   head SHA to an authenticated control plane and report the outcome as
   a **GitHub commit status** (not the Checks API, which requires a
   GitHub App; that remains planned, C5 in the workflows catalogue).
   The standalone local-sandbox mode of the Action must keep working
   unchanged for existing users; the new mode is additive.
2. **Development execution path.** A run admitted through the control
   plane is executed by the existing development profile: repo tests +
   fixed probes inside the no-network sandbox, canary, host-observed
   teardown verification, evidence hashing/binding
   (`apps/sandbox-executor`, `apps/worker-engine`, `supervisor/`,
   `packages/sandbox-runtime` as they exist today). The `workflo run-dev`
   local path remains the reference for the pinned-check semantics.
3. **Deterministic outcome reconciliation.** Execution state from the
   control plane/runner protocol; QA classification by deterministic
   rules over validated evidence only (missing/invalid evidence →
   `inconclusive`); trust fixed at `development_only` for every run
   this contract can produce; receipt state from the signed envelope.
4. **Governed agent runtime completion for the two profiles this loop
   needs** (Day 3 already shipped the supervisor + Admission Inspector):
   - ToolGateway fixes are **already closed at HEAD** (redirect
     revalidation; bounded incremental hashing) — this contract adds
     regression tests to the Gate 1 suite, not new fixes, unless a test
     reopens them.
   - Register the **Test Executor** and **QA Reconciler** as governed
     profiles (immutable, digest-pinned, capability-granted, budgeted)
     *only if* the execution path needs them to launch/classify; if the
     deterministic pipeline suffices, record that decision and do not
     add profiles for show. Source Ingestor and Evidence Collector
     profiles remain planned (Gate 2+).
5. **Dashboard Runs detail.** Extend the existing panel (no new screens,
   no Agents screen) so an executed development run shows the four
   separate states with real values, evidence digests, and explicit
   `Unavailable`/`Not measured` states where evidence is absent. Mission
   activity stays in the same panel (Day 3 pattern).
6. **Offline verification.** `workflo verify --receipt … --pubkey …
   --evidence …` exits 0 on the issued development receipt and 1 on a
   tampered receipt / mismatched evidence / wrong key. This is an
   acceptance test, run by someone other than the implementer where
   possible.

### Out of scope

- Firecracker/KVM, Gate B, DS-04-A handshake, assignment-signature
  verification (Gate 2).
- GitHub App / Checks API / webhooks receiver (planned C5).
- Deep/aggressive model tiers, hosted inference, any model-backed
  classification (P4 Gates 4–5 unproven).
- Merge/deploy automation of any kind. Verification only; a green
  result never merges, deploys or dismisses required reviews by itself.
- New dashboard screens, marketing site, voice/DataHub work.
- Pricing, packaging or Marketplace submission (Gate 3 concerns; the
  Action metadata may be prepared but not published under this contract).

## 4. Path allowlist (proposed — freeze at issue)

Freeze exact paths in the issued task contract before edits. Proposed:

- `action.yml`, `.github/workflows/` (Action wiring + one example
  consumer workflow under `ci-templates/` if needed)
- `apps/workflo-cli/src/workflo_cli/` (submission/status client path for
  the Action mode; no change to `run-dev` semantics)
- `apps/control-plane/app/` (admission/status surfaces the Action uses;
  migrations only if additive and RLS-covered)
- `apps/sandbox-executor/`, `apps/worker-engine/`, `supervisor/`,
  `packages/sandbox-runtime/` (execution-path wiring only; no weakening
  of sandbox controls)
- `apps/dashboard/app/Dashboard.tsx` (Runs detail panel only)
- `packages/workflo-schema/` (only if a contract field is genuinely
  missing; schema export must be regenerated and committed)
- Tests alongside each area above; evidence under
  `docs/pilot/evidence/GATE-1/`

Explicitly untouched: `frontend/`, `backend/`, `action/` (Cortex
Autopilot), `packages/workflo-datahub` (NO-TOUCH per PILOT-010),
`apps/agent-cli` (FREEZE per PILOT-010), signing-key generation/storage,
production credentials and deployment configuration.

## 5. Functional contract (acceptance-relevant behaviour)

1. Action step receives: control-plane origin, project API credential
   (from CI secrets, never hard-coded), repository URL/identity, full
   head SHA, idempotency key derived deterministically from
   repo+SHA+workflow run attempt policy (§7, decision D3).
2. Control plane authenticates, resolves org/project, checks role,
   resolves the **pinned** policy, recomputes its digest, enforces
   resource limits, and creates run+attempt+outbox atomically
   (existing admission path). Replays/conflicts follow invariant 3.
3. The development runner executes the declared profile for that exact
   SHA. Any infrastructure failure (sandbox start, clone, canary,
   teardown) yields an explicit infrastructure failure state — never a
   QA pass, never a silent retry into a weaker path.
4. Evidence (test report, probe results, canary result, teardown proof,
   lifecycle events) is hashed, bound and sealed; the receipt is signed
   and labelled non-microVM / `development_only`.
5. The Action polls/waits boundedly, then sets **one commit status**
   whose text names the three dimensions separately (e.g. "Workflo:
   executed · QA passed · trust development-only"), links the run, and
   exits non-zero only on QA `failed` (policy decision D4). `inconclusive`
   and `not_evaluated` are neutral-but-visible, never green.
6. Dashboard and API read-backs show the same four states; a third party
   with only the receipt + public key + evidence bundle can verify
   offline (invariant §1.5 test).

## 6. Acceptance criteria

Gate 1 is accepted only when **every** item is evidenced in
`docs/pilot/evidence/GATE-1/` with exact base/implementation SHAs,
commands, exit codes and pass/fail/skip counts:

- [ ] **Exit test (owner-witnessed):** a real external repository
      (not a fixture), a real pull request, result available within a
      few minutes of the Action step completing, on the exact head SHA.
- [ ] Issued receipt verifies offline (exit 0); tampered receipt,
      tampered evidence and wrong public key each exit 1.
- [ ] Replay: same idempotency key + same input returns the original
      run (one execution); same key + different input conflicts.
- [ ] Negative paths evidenced: canary breach, teardown failure,
      malformed/oversized evidence, expired grant, cross-project and
      cross-org reads denied under real PostgreSQL RLS (zero skips).
- [ ] Dashboard Runs detail shows Execution/QA/Trust/Receipt separately
      for the executed run, and `Unavailable`/`Not evaluated` (never
      pass) for an admitted-but-not-executed run.
- [ ] Commit status text carries the development-only label; no surface
      (status, receipt, dashboard, docs) claims strict isolation,
      security, or correctness of the code under test.
- [ ] Full affected suites green: control-plane (real PostgreSQL),
      worker-engine/sandbox, schema contracts + TypeScript parity,
      dashboard lint/typecheck/build, CLI tests. No skipped security
      checks; any skip is named with its reason in the report.
- [ ] Gate 0 prerequisites (§2) either closed with evidence or listed
      as open with the result classed `DEVELOPMENT_LOOP_PROVEN /
      PILOT_NOT_READY`.
- [ ] Independent GPT-6 review of the exact implementation SHA +
      human/security review sign-off (Tier 3). Implementer does not
      self-approve.
- [ ] Evidence packet includes `SHA256SUMS`, commands log, JUnit/result
      files, the sample receipt + evidence bundle (synthetic repo), and
      an explicit statement that production and strict trusted execution
      remain **NO-GO**.

A green unit suite, a mock runner, or a fixture-repository run alone is
**not** Gate 1 acceptance.

## 7. Open owner decisions (block implementation start, not drafting)

- **D1 — Canonical execution entry:** reuse the sandbox-executor
  development profile as the Gate 1 runner, or wire the `worker/` host
  runner first? (Recommendation: sandbox-executor profile behind the
  control plane; `worker/` remains Gate 2 foundation.)
- **D2 — Credential model for the Action:** project API key in CI
  secrets (recommended for Gate 1) vs short-lived OIDC exchange
  (defer; note as pilot limitation).
- **D3 — Idempotency-key derivation** in CI (e.g.
  `repo + head SHA + workflow + attempt`): re-runs of the same workflow
  attempt must replay; new pushes must not collide.
- **D4 — Commit-status failure policy:** fail the CI job only on QA
  `failed` (recommended), or also on `inconclusive`? Whichever is
  chosen, `inconclusive` must never render green.
- **D5 — Budget/schedule:** team size and duration are unknown to this
  draft (the parent plan's "2–4 weeks" is an estimate, not a
  commitment). Owner to confirm resourcing and the KVM-host/reviewer
  lineup for Gate 2 in parallel (§2 of the parent plan).

## 8. Stop conditions

Stop and report BLOCKED (do not route around) if any of these is
required: weakening RLS, egress, filesystem or sandbox controls;
labelling development evidence as strict isolation; storing chain-of-
thought or raw prompts; executing customer code outside the sandbox;
adding a second lifecycle/queue/orchestration service; or merging this
work without the §6 reviews. A missing prerequisite (§2) blocks the
*pilot-ready* claim, not the loop's development.

## 9. Evidence packet

`docs/pilot/evidence/GATE-1/` containing `REPORT.md` (scope, environment
class, SHAs, acceptance table mapping §6 items to artifacts, Gate 0
status, limitations), `commands.log`, suite result files, dashboard/
browser journey record, sample `receipt.json` + evidence bundle +
`verify.log` (valid and tampered runs), and `SHA256SUMS`. No secrets,
real customer source beyond the agreed exit-test repository's public
artifacts, signing keys, tokens or raw private logs may be committed.
