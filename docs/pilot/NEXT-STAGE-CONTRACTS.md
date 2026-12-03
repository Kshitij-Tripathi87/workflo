# P3 and P2/C2 next-stage contract drafts

Prepared 2 December 2026 from baseline `2deb9469de97fcbc67a2da6547bbd5e13190c65c`.
Authority: execution runbook, implementation master plan and PILOT-011.
Status: **P3 FOUNDATION / P2 RECONCILIATION AUTHORIZED (PILOT-012)**; individual
task contracts must still freeze their actual base, scope and commands. CI-09
is issued as GitHub issue #99 at base `221d713`.
Independent C1 review is ACCEPTED at that baseline. This document does not
ratify C2, approve C3 or integrate donor code.

One implementation owner: Codex CLI agent. Independent reviewer evaluates the
exact resulting SHA; the owner decides scope and acceptance. P3 and P2 may be
interleaved by this single writer. Each issued task must freeze its actual base
SHA, branch/worktree, budget reservation and acceptance commands before edits.
The baseline above is the inspected source, not an automatically assigned base
for future implementation commits. Issue/tracker publication is still pending.

## Shared no-touch paths and stop conditions

Preserve the original checkout, local AGENTS.md and its uncommitted changes.
Use a clean task branch/worktree; no resets, stashes, cleanup or reconciliation
of the original checkout. Preserve the accepted P1 evidence packet unchanged.
No marketing-site, adjacent Cortex/DataHub or frozen agent-CLI development.
No production auth/RLS/runner/signer changes, donor integration, ADR ratification,
privileged-host installation, merge, deployment or release under these drafts.

Stop on an authorization/contract conflict, secret exposure risk, a proposed gate
weakening, or two unexplained failed attempts. Record actual commands, cwd,
versions, exits, pass/fail/skip counts, artifacts and digests per runbook §5.
Baseline and development evidence cannot establish production assurance.

## P3-CI09 — trustworthy Vitest failure propagation

Dependencies: owner-authorized P3; actual immutable task base recorded on issue.
Allowed production-adjacent changes: only
`packages/db/tests/global-setup.ts`, `packages/events/tests/global-setup.ts`,
`packages/executor/tests/global-setup.ts`, their three `vitest.config.ts` files,
and a focused regression harness under `tests/verification/ci-09/`.
Issued-contract amendment (#99): `turbo.json` may add the two shared lifecycle
helpers to existing `globalDependencies` so their changes invalidate cached checks.
The existing workspace job in `.github/workflows/ci.yml` also runs the process-
exit/cleanup regression harness after frozen installation; no existing gate changes.
Evidence allowlist: `docs/pilot/evidence/P3-CI09/`; task-status documentation.
No package runtime source, migrations, API/security logic or dependency upgrades.

Acceptance: the same deliberately failing test must exit nonzero through direct
Vitest in each affected package and through root `pnpm check`; passing tests
must still pass. Verify PostgreSQL startup/teardown and no leaked child server
after success or failure. Retain unmodified-setup red evidence and repaired
results, including actual OS exits. Freeze exact harness invocations after
inspecting the installed dependency and bundled Turbo docs; do not guess its
exit-hook behavior or mask real failures. Evidence class: LOCAL_INTEGRATION.

## P3.5 — expose mandatory real-PostgreSQL failures

Dependencies: owner-authorized P3; trustworthy failure propagation.
Allowed paths: `.github/workflows/control-plane.yml`,
`apps/control-plane/tests/test_postgres_rls_integration.py`, a test-only fixture
`apps/control-plane/tests/postgres_ci_setup.sql` if needed, and
`docs/pilot/evidence/P3.5/` plus task-status documentation.
No `app/services/api_key_service.py` or production transaction/helper changes.

Acceptance: provision real PostgreSQL; create separate owner and non-owner,
NOSUPERUSER/NOBYPASSRLS runtime roles; bootstrap the existing schema/RLS; grant
only required runtime access. The required CI job fails if its database or URL
is missing. Check the expected policy identities explicitly, then exercise the
repository test with FORCE RLS enabled. Log role/table/policy evidence and actual
exits. The known BL-02 failure must remain red and visible; do not change it to
a passing expected-failure assertion. Do not merge a red required check into
main. Mark this task's infrastructure and the overall P3 exit separately:
infrastructure may be implemented, but **P3 is not fully green until BL-02 is
resolved under P5.7 approvals**. Evidence class: LOCAL_INTEGRATION.

## Active task tracking

- #99 / PR #100: CI-09 implementation at `0670bbb`; five workflows/twelve jobs
  passed. Independent acceptance pending.
- #101: P3.5 PostgreSQL infrastructure, frozen base `0670bbb`, isolated branch
  `impl/p3-postgres`. Local suite 185 passed/one BL-02 failure/no skips, exit 1.
  Publish as a draft and inspect exact-head CI. No BL-02 production fix permitted.
- Overall P3 remains incomplete and red while BL-02 is unresolved under P5.7.

## Remaining P3 scopes to issue separately

P3.6 is now issued as #105 on `impl/p3-scans`, base `f17be77`: local regressions
pass, actual secret/dependency finding gates stay red and source-only inventories
retain unresolved coverage. Evidence in `evidence/P3.6/`; exact-head CI and review
pending. C2 decisions are separately proposed in PR #104, without ratification.

P3.1/P3.2 is issued as #107 on `impl/p3-repro`, base `5804391`: scoped hashed
Python CI setup and meaningful check/baseline targets are locally tested. Official
current Go distribution identity verifies; historical provenance remains qualified.
Real-PG BL-02, uncached executor readiness failures, scan findings and Node runtime
variance remain OPEN; no overall green P3 or production-security acceptance.

| Work | Proposed paths | Acceptance required before closure |
| --- | --- | --- |
| P3.1 provenance and frozen dependencies | Toolchain/setup scripts, relevant lockfiles and CI setup only; exact paths frozen on issue | Artifact-specific official toolchain checksums/provenance; dependency versions and frozen installs; no unsupported retrospective provenance claim |
| P3.6 scanning and SBOM | Security workflow and scoped scan/SBOM configuration only | Dependency/secret scans fail on deliberate synthetic findings; SBOMs identify actual CLI, runner and guest components available at that phase; incomplete components remain explicit |
| P3.2 scripts/build reliability | Named bootstrap/check/baseline scripts and Makefile only, frozen on issue | Reproducible documented commands; failures propagate; no unavailable KVM result promoted to success |
| cgroup follow-up triage | Evidence and task contract only initially | Reproduce the reviewer-reported compatible-mode attachment failure; classify development vs strict enforcement and obtain the applicable boundary authorization before repair |

These rows are scoping drafts, not permission to edit a broad directory. No
major-version migration, scan suppression or security-boundary repair is implied.

## P2/C2 — reconcile contracts before implementation

Initial allowlist: `docs/pilot/contracts/`, this tracker, task-status documents
and proposed amendment text for ADR-0015–0020. Preserve accepted ADR statuses,
canonical schema/runtime source, V1 snapshots and P1 evidence. Owner ratification
is distinct from drafting; golden contract fixtures need an exact task allowlist
before creation. Evidence class: DOCUMENT_REVIEW, not implementation testing.

Reconcile and present explicit decisions for:

1. `/oauth/*` vs `/v1/auth/*`, scopes, refresh/storage and credential-vault behavior.
2. Atomic Run + RunAttempt + DispatchOutbox admission versus queued-run-only donors.
3. Runner identity/enrollment, request replay protection, leases/fencing and
   capability-report limits; authenticate reports without claiming host attestation.
4. Source identity, authorization, full SHA, evidence transfer, lifecycle,
   assignment naming (existing SandboxAssignmentV2 is agentic), receipt/signing
   separation, offline trust anchors and CLI output/exit precedence.
5. Exact-commit compatibility assessment of #78/#96/#97 without cherry-picking
   or merging them; preserve the current Go foundation and offline preview.

Deliver a decision matrix, proposed contract text/fixtures and V1 compatibility
criteria for the owner and independent reviewer. Unresolved choices stay open;
no production integration may consume an unapproved draft.

## P5.7 / BL-02 — blocked handoff only

Required dependencies: C2 ratification and **specific written C3 owner approval**.
Then issue an exact transaction-helper/service/test allowlist, prove positive API-
key creation/validation and negative tenant isolation under FORCE RLS, exercise
pooled alternating/absent/wrong contexts, and obtain independent review.
P3.5 exposing this defect does not authorize its repair. P5 and donor integration
remain outside the present execution authorization request.
