# Workflo — Six-Day Product Closeout Plan
## Three implementation days + three dedicated verification days

**Prepared:** 13 December 2026  
**Target window:** 14–19 December 2026  
**Implementation:** 14–16 December · Days 1–3  
**Testing and acceptance:** 17–19 December · Days 4–6  
**Branch:** \`sprint/five-day-product\`  
**Verified planning baseline:** \`cf9b3b5f0c9181c516bdd6d4b9f9cc5193b0b909\`  
**Product owner:** Workflo founder  
**Production implementation writer:** Codex CLI, one writer only  
**Independent technical reviewer:** GPT-6, review-only

---

# 1. Executive decision

The next six days are a **product closeout**, not another architecture exploration sprint.

The goal is to turn the existing project-to-admission journey into one coherent product workflow:

> Connect a repository → configure a verification policy → submit an exact revision → admit a run → execute a bounded verification workflow → evaluate QA → preserve evidence → inspect the result.

The product must make it clear what actually happened. It must not confuse an admitted run with an executed run, a passing QA result with trusted isolation, or an agent report with independently verified evidence.

## 1.1 What “done” means on 19 December

The target is a controlled pilot candidate with:

- Authenticated Owner/Admin/Developer/Reviewer workspace access.
- Project and repository configuration with honest connection status.
- Immutable, digest-addressed verification policy.
- Exact commit validation and durable, idempotent run admission.
- One deterministic, bounded verification mission using the existing Workflo runtime and ToolGateway.
- A supported development verification profile capable of running the agreed deterministic checks against an exact source revision.
- Actual test results, logs, evidence metadata and a clear QA outcome.
- Durable run, mission and activity history.
- A professional, responsive existing dashboard experience.
- A repeatable local startup and, where Docker-capable CI permits, a verified self-hosted Compose profile.
- A complete regression, adversarial and browser acceptance report.

This is **pilot-ready development functionality**, not production trust qualification.

## 1.2 Current baseline truth

The sprint branch currently ends at \`cf9b3b5\`. Day 1 and Day 2 implementation/evidence exist. Day 3 currently has a committed execution brief, but no Day 3 implementation or evidence packet.

Day 2 evidence records:

- 52 focused PostgreSQL/workspace tests passed.
- 40 agent/ToolGateway/adversarial tests passed.
- 13 dashboard preflight checks passed.
- 5 launcher checks passed.
- 9 browser journey checkpoints passed and 5 previous smoke checkpoints passed.
- Dashboard lint, typecheck and build passed.
- Dashboard CI and Worker Engine CI passed on implementation commit \`e5e2c066733bf6330654ebbf9cd6ebd294e9045d\`.
- The Worker Engine Docker job was skipped.
- The full control-plane backend suite was not rerun.
- No real runner was enrolled; the Day 2 admission stayed queued.
- The admission inspector checked unsigned-record internal consistency only. It did not verify source, execute tests, establish isolation or create a trusted receipt.

Do not promote any of those limitations into completed product features by changing labels or dashboard copy.

---

# 2. Product scope and priorities

## P0 — must finish before the testing phase

1. **Project and identity:** stable organization/project membership, role-aware access and revocation.
2. **Repository and revision:** clear repository configuration state; exact full commit SHA; verify that the requested revision can actually be acquired before claiming a source-backed verification run.
3. **Policy:** immutable policy digest bound to repository, approved profile, image/runtime identity, resource ceilings and execution mode.
4. **Admission:** idempotent, tenant-scoped run/attempt creation; no duplicate attempts on replay.
5. **Execution:** one supported deterministic verification path on the development runner profile. Do not run customer code on the control-plane process.
6. **Agent runtime:** deterministic Mission Supervisor, one registered built-in profile, typed plan, scoped tool grants and enforced budgets.
7. **QA and evidence:** real test exit status, JUnit or equivalent structured results, bounded logs, artifact digests and deterministic QA reconciliation.
8. **Trust:** execution mode and trust status remain separate from QA. Development namespace/bwrap execution is never presented as Firecracker/KVM trust.
9. **Run inspection:** actual status, attempt, policy, activity, QA result, evidence and limitations visible in the existing Runs experience.
10. **Repeatability:** startup, smoke test, persistence across restart and documented recovery.

## P1 — finish only after P0 is stable

- Improve visual hierarchy, mobile behavior and accessibility in the existing Overview, Projects and Runs screens.
- Better loading, empty, error, stale and permission-denied states.
- Exportable, integrity-checkable evidence manifest.
- Clear operator diagnostics for unavailable runner, source access, timeout and budget exhaustion.
- Docker/Compose application packaging, only if the full profile can be built and exercised in Docker-capable CI.

## Explicitly out of scope for this six-day closeout

- New navigation areas, workflow canvas or public Agent Builder.
- Marketplace, customer-authored plugins or arbitrary agent bundles.
- Multi-agent parallelism or autonomous agent delegation.
- Model-generated execution plans or open-ended autonomous coding.
- Hosted model access to private source, secrets or raw logs.
- Automatic patch application, merge, deployment or release.
- Billing, analytics, team marketplace or broad provider integrations.
- Production signing or key custody changes.
- Claiming production isolation or trusted receipts without the accepted KVM and independent verification gates.

Scope is frozen after the third implementation day. New ideas go into a post-closeout backlog unless they block a P0 acceptance criterion.

---

# 3. Product architecture to preserve

Do not redesign the system during closeout. Complete the existing architecture.

\`\`\`text
Dashboard / CLI
      |
      v
Authenticated Control Plane
      |
      +---- PostgreSQL: organizations, projects, policies,
      |                  runs, attempts, missions, events, evidence refs
      |
      v
Admission + deterministic Mission Supervisor
      |
      +---- immutable policy + profile registry
      +---- typed mission + deterministic plan
      +---- capability grant + budget manager
      |
      v
Authorized development runner
      |
      +---- exact source acquisition / source snapshot
      +---- fixed verification profile
      +---- bounded ToolGateway
      +---- approved deterministic tests
      |
      v
Evidence collection + deterministic QA reconciler
      |
      v
Run history, mission activity, QA and evidence in dashboard
\`\`\`

### Component ownership

- \`apps/control-plane\`: identity, tenant scope, policy, admission, durable lifecycle and API authority.
- \`packages/workflo-schema\`: canonical versioned contracts and JSON Schema source.
- \`apps/worker-engine\`: bounded worker/agent execution and ToolGateway.
- \`packages/sandbox-runtime\`, \`supervisor/\`, \`apps/sandbox-executor/\`: development/CI execution only where existing code supports it. Never call these strict production isolation.
- \`worker/\`: customer-host Firecracker foundation; do not claim full qualification without real KVM acceptance.
- \`apps/dashboard\`: existing product shell and run/project experiences.
- Existing \`run_events\`, PostgreSQL tenant context and RLS: reuse where possible. Do not invent another event store or queue.

One authoritative lifecycle remains in the control plane. The browser and agents are never lifecycle authorities.

---

# 4. Six-day schedule

## Day 1 — Monday, 14 December
### Close the agent-runtime foundation

**Outcome:** one deterministic, registered, bounded mission can be compiled and executed locally through governed tools.

Implementation sequence:

1. Fetch the sprint branch and verify the exact baseline. Create/reuse only the dedicated sprint worktree. Preserve all other worktrees and release branches.
2. Read \`AGENTS.md\`, \`PRODUCT_BOUNDARIES.md\`, the Day 3 brief and the relevant schema/runtime tests.
3. Add failing regression tests for ToolGateway redirect handling and large-file reads.
4. Fix HTTP redirect handling. Revalidate every redirect before sending the next request; reject external, scheme-changing, userinfo, private/metadata and disallowed destinations.
5. Bound file reads and hashing. Reject oversized files or stream the digest with bounded memory; do not reread the entire file into memory.
6. Close the existing Pydantic contract gaps: mission/plan/registry/profile/tool/role/task/output-schema bindings, full commit requirement at the admission boundary and aggregate budget ceilings.
7. Implement the single Workflo-owned built-in registry profile \`admission-inspector/1.0.0\`, with no model, no shell and only the necessary read-only tool.
8. Compile a deterministic \`admission_consistency_v1\` plan. Same input must yield the same canonical plan digest.
9. Implement the sequential Mission Supervisor and runtime budget manager. Enforce call, elapsed-time, output, log, retry and concurrency limits before side effects.

**Exit checks:**

- Redirect canary proves the prohibited target is never contacted.
- File-size/memory regression is closed.
- Schema, Python and TypeScript contract tests pass.
- Unknown/revoked profiles, unregistered tools, invalid task types, escalated budgets and cross-scope plans are rejected.
- The supervisor is deterministic, sequential and idempotent.
- No model call or shell execution is possible for this profile.

**Do not** add UI or general agent registration on this day.

## Day 2 — Tuesday, 15 December
### Complete the actual verification execution path

**Outcome:** an admitted exact source revision can run one supported, bounded verification profile and produce real QA evidence in a clearly labelled development environment.

Implementation sequence:

1. Recheck the source acquisition path and its trust boundary. Use an exact full commit SHA; never execute a moving branch or tag.
2. Implement or finish a narrowly scoped source adapter. For this closeout, support public GitHub HTTPS repositories only unless an already-approved private repository credential broker exists and can be used without exposing a reusable credential to the agent.
3. Verify that the requested commit exists and is reachable in the configured repository before materializing a source snapshot.
4. Materialize source into the existing development sandbox/runner boundary. Do not execute untrusted repository code on the control-plane host.
5. Use one fixed, versioned profile (initially the existing Python/pytest profile). No arbitrary shell command or model-generated command.
6. Apply the pinned timeout, output, log, disk and other supported limits. Unsupported host resource measurements must be reported as unavailable.
7. Run deterministic checks and collect real process exit status, structured test results, bounded logs and artifact hashes.
8. Add a deterministic QA reconciler:
   - valid test report + zero failed tests → QA passed;
   - test failures → QA failed;
   - missing/invalid/incomplete evidence → QA inconclusive or partially verified;
   - infrastructure/setup failure → execution infrastructure failure, not product QA failure.
9. Connect run attempt and mission/task lifecycle to the actual runner events. Preserve idempotency, cancellation and retry semantics.
10. Keep development execution explicitly \`DEV_ONLY\`; trust remains unverified. No KVM or trusted receipt claims.

**Required fixtures:**

- Known passing repository.
- Known failing test.
- Missing commit/source.
- Malformed test report.
- Timeout.
- Oversized output/log.
- Runner unavailable or interrupted.

**Exit checks:**

- Exact SHA is verified before execution.
- The approved test profile executes in the development runner boundary.
- Real process/test result is collected and bound to the correct run/attempt.
- QA is derived from validated structured evidence, not an agent assertion.
- All failure fixtures produce correct, distinct outcomes.
- Source or runner failures fail closed; no fake success and no silent fallback.

**Scope guard:** if private repository authentication is not already safe and usable, clearly gate private repositories. Do not improvise token storage or put credentials into prompts, worker environment variables or logs.

## Day 3 — Wednesday, 16 December
### Finish product integration, UX and packaging

**Outcome:** a user can complete and inspect the end-to-end verification workflow without developer tools or manual database inspection.

Implementation sequence:

1. Persist mission, plan snapshot/digests, task states, capability/budget usage, action events and evidence metadata in PostgreSQL.
2. Reuse append-only, project-scoped \`run_events\` where appropriate. Any new tenant table requires forced RLS, correct foreign keys and non-owner runtime-role tests.
3. Add authenticated, same-origin, allowlisted mission/profile/activity API routes. No catch-all proxy and no browser-side privilege decisions.
4. Add idempotent mission start and safe duplicate-request behavior.
5. Extend the existing Runs detail view—not a new screen—to show:
   - execution state and current attempt;
   - QA result and reason;
   - trust status and execution environment;
   - policy, commit and profile digests;
   - mission/task progress and bounded activity events;
   - budget used/ceiling, with unavailable resource measures labelled;
   - test summary and evidence artifacts;
   - receipt status and why it is unavailable.
6. Improve Projects setup copy so configured repository, provider-connected repository and verified commit are distinct states.
7. Complete loading, empty, failure, permission-denied, timeout and stale-data UX. Validate keyboard use, focus, responsive layout and screen-reader labels.
8. Make the local startup and smoke workflow reproducible. If Docker-capable CI exists, build and start the application Compose profile there. Do not call Compose validated if only YAML parsing succeeded.
9. Produce an operator guide and a known-limitations section.

**Exit checks:**

- One browser journey covers project → policy → exact commit → run → execution → QA → evidence → run detail.
- Dashboard reads persisted server state, never invented placeholders.
- App restart preserves run, mission, events and evidence metadata.
- Cross-tenant detail access is denied.
- Lint, strict typecheck, production dashboard build and relevant backend/worker tests pass.
- Feature freeze begins after this day.

---

# 5. Dedicated testing phase

No planned feature work during Days 4–6. Only defect fixes necessary to satisfy an existing acceptance criterion are allowed. Every fix needs a reproducing test and rerun of the affected regression suite.

## Day 4 — Thursday, 17 December
### Contracts, backend, tenancy and security verification

**Primary owner:** Codex runs the suites and repairs defects. GPT-6 independently reviews sensitive diffs and evidence.

Test groups:

1. **Contracts:** canonical digests, schema export, TypeScript parity, strict unknown-field rejection, invalid plan, cyclic DAG, profile revocation, scope and budget escalation.
2. **Identity and authorization:** Owner/Admin/Lead/Developer/Reviewer role matrix, project membership, invitations, revoked access, session revocation, idempotency and non-enumerating 404 behavior.
3. **PostgreSQL:** migrations from a clean database, migration checksum, restricted runtime role, tenant context, RLS read/write boundaries, append-only event rejection, foreign-key integrity and rollback.
4. **ToolGateway:** redirect hops, DNS/IP and private-address cases, path traversal, symlink escape, oversized files, bounded output, malformed arguments, unknown tools and duplicate/replay attempts.
5. **Budgets:** call budget includes denials; elapsed deadline; output/log budget; cancellation; no post-budget side effect; no model fallback.
6. **Mission/runtime:** repeated plan determinism, exactly-once mission creation under retry, task transition validity, and separation of agent mission completion from run outcome.

**Day 4 exit:** all P0 contract, backend, tenancy and ToolGateway tests pass. Any failing security boundary blocks the phase.

## Day 5 — Friday, 18 December
### Full end-to-end, browser, reliability and product acceptance

Test against the real local application and real PostgreSQL/Redis, not mocked API responses.

Run the complete journey separately as Owner/Admin and Developer:

1. Create project and configure repository.
2. Pin a policy and verify its digest after reload.
3. Confirm exact source commit availability.
4. Submit a run; verify duplicate replay returns the same logical run/attempt.
5. Start the permitted mission and verify registry/profile/plan binding.
6. Observe actual runner activity and bounded tool calls.
7. Inspect test result, QA classification and evidence digest.
8. Verify trust remains development-only/unverified.
9. Revoke project access and confirm all subsequent reads/writes are denied.
10. Restart the application and confirm persistence.

Reliability matrix:

- Passing, failing, malformed, missing-source and timeout fixtures.
- Runner process termination and interrupted execution.
- Repeated submit/start requests and concurrent duplicate requests.
- Cancel before start and during execution.
- Redis unavailable and PostgreSQL unavailable: fail closed, no process-local fallback.
- Stale UI, pagination and run-history refresh.
- Evidence file missing, corrupted or scope-mismatched.
- Browser viewport: desktop, tablet and mobile.
- Keyboard-only navigation, focus order, form labels, status announcements and contrast.

**Day 5 exit:** all user journeys and failure paths have accurate states, with no lost or cross-tenant data.

## Day 6 — Saturday, 19 December
### Clean-room regression, installation, release-candidate decision

1. Re-run all relevant existing control-plane, worker, schema, dashboard and security suites—not only the newly added focused tests.
2. Run every GitHub Actions workflow relevant to the touched surfaces. Record skipped jobs and why they were skipped.
3. Run a fresh-profile installation/startup test from the written guide, with no reliance on developer shell state.
4. Verify migration from the previous supported schema state and restart/recovery behavior.
5. Run bounded performance and resource tests: concurrent admissions, duplicate submissions, activity pagination, queue/runner saturation and budget stop behavior.
6. Check evidence checksums and ensure all references resolve.
7. Inspect final diff, changed-file allowlist, generated schema diff, secrets scan, dependency changes, migration reversibility/compatibility and documentation.
8. GPT-6 reviews final architecture, auth/RLS, source acquisition, egress, ToolGateway, evidence and trust claims. Human security review remains required for production-sensitive acceptance.
9. Produce a release-candidate report with passed/failed/skipped counts, environment, exact SHAs, CI links, known issues and go/no-go decision.

**Day 6 exit:** release candidate can be accepted for controlled pilot use only if every P0 gate passes. No production deployment or trust claim is implied.

---

# 6. Required product semantics

Never collapse these into one “success” badge.

| Dimension | Allowed states | Authority |
|---|---|---|
| Execution | queued, running, completed, failed, cancelled, interrupted, blocked, timed_out | Control plane / trusted runner protocol |
| QA | not_evaluated, passed, failed, inconclusive, partially_verified | Deterministic QA reconciler over validated evidence |
| Trust | unverified, development_only, verification_pending, independently_verified, rejected | Trusted evidence/teardown/signing authority |
| Mission | pending, ready, running, completed, failed, blocked, cancelled, timed_out | Deterministic Mission Supervisor |

Examples:

- Tests pass in a development namespace: Execution=completed, QA=passed, Trust=development_only.
- Tests fail in a development namespace: Execution=completed, QA=failed, Trust=development_only.
- Runner cannot start: Execution=failed/blocked, QA=not_evaluated or inconclusive, Trust=unverified.
- Agent mission completes its analysis while the run is queued: Mission=completed; Execution=queued; QA=not_evaluated; Trust=unverified.
- Missing or invalid evidence: QA=inconclusive/partially_verified; never infer a pass.

Only the trusted host/evidence authority can advance trust. An agent report cannot do it.

---

# 7. Agent design for the closeout

Do not create a fleet of autonomous agents. Deliver a reusable governed runtime with one deterministic workflow.

| Component | Responsibility | Authority |
|---|---|---|
| Mission Supervisor | Build and sequence the admitted mission | Owns task lifecycle; cannot grant beyond policy |
| Admission Inspector | Verify run, attempt, policy and admission-event consistency | Read-only |
| Source Ingestor | Acquire exact configured revision through approved source adapter | Read-only source access |
| Test Executor | Launch the fixed approved verification profile in the development runner | Executes only declared profile |
| QA Reconciler | Interpret structured test reports and infrastructure classification | Deterministic; owns QA classification |
| Evidence Collector | Hash, classify, bind and persist outputs | Metadata and artifact intake only |

Rules:

- All agents use typed input/output contracts and static tool registration.
- Every tool invocation passes the ToolGateway.
- Capability grants are run/attempt/task scoped and expire.
- Budgets clamp to the minimum of policy, mission, profile and task ceilings.
- Unknown tools, paths, endpoints and roles are denied.
- No agent can modify its own registry entry, policy, capability grant, budget, run state, QA result, trust state or receipt.
- No chain-of-thought is stored. Persist action type, bounded summary, digests, status, duration and resource counters.
- No multi-agent parallel execution in this closeout.
- Model inference is disabled unless a separately approved, pinned, privacy-safe local model profile already exists and passes its own gates. Hosted source-bearing inference is not part of this six-day scope.

---

# 8. Security and release gates

## Must pass before controlled pilot acceptance

- Tenant isolation and authorization matrix.
- Immutable policy and exact commit binding.
- No execution on control-plane host.
- Fixed development runner profile and fail-closed runner behavior.
- ToolGateway redirect/path/output/resource protections.
- Mission/profile/tool registry digest and capability scope validation.
- Budget enforcement before side effects.
- Durable append-only activity and evidence metadata.
- Correct separation of execution, QA, mission and trust state.
- Evidence integrity checks and no secret leakage.
- Restart, cancellation, retry and failure-state correctness.
- No unapproved changes to existing release/qualification branches.

## Remain production NO-GO until independently closed

- Approved bare-metal or otherwise representative Linux KVM acceptance host.
- Real Firecracker/jailer boot and guest execution.
- Authenticated host/guest protocol and capability delivery.
- Default-deny network enforcement proven on the host.
- Independent teardown of VM, cgroup, network, vsock, disk and process resources.
- Production signer/key custody and offline receipt verification.
- External ingress/TLS qualification and production recovery/restore.
- Independent human security review, including SEC04-08.
- Production operational monitoring, alerts and rollback acceptance.

Do not weaken these requirements to make the closeout report green.

---

# 9. Daily working protocol

## Single-writer discipline

- Codex CLI is the only production-code writer.
- GPT-6 reviews; it does not write competing code.
- No parallel coding agents or simultaneous edits to the sprint worktree.
- Preserve all existing qualification/release worktrees.
- Work only on \`sprint/five-day-product\`.
- Do not merge to \`main\`, deploy, release, change production credentials or perform destructive external operations.

## Daily start

1. Fetch remote branch.
2. Record current HEAD and confirm clean sprint worktree.
3. Read this plan and the relevant source files.
4. Check current implementation and tests before changing anything.
5. Create a failing test for each fix or requirement.

## Daily close

1. Run the focused suite.
2. Run affected integration tests.
3. Run security/adversarial tests for boundary changes.
4. Run lint, strict types and build for changed surfaces.
5. Inspect the diff and secret scan.
6. Commit and push the task increment.
7. Record exact commands, exit codes, pass/fail/skip counts and artifact hashes.
8. Report completed, incomplete and blocked criteria. No inferred passes.

## Testing-phase freeze

From 17 December onward:

- No new product features or screens.
- No architecture refactors.
- No changing schemas without a demonstrated P0 defect and a compatibility test.
- Bug fixes only when linked to a reproducing acceptance failure.
- Every fix must be regression-tested.
- If a P0 gate cannot be closed, document the blocker and reduce the pilot claim rather than hiding it.

---

# 10. Final acceptance checklist

A controlled pilot candidate is accepted only when every P0 line has evidence.

- [ ] Owner/Admin can configure a project and policy.
- [ ] Developer can access only assigned projects and submit exact revisions.
- [ ] Repository/commit connection status is truthful and source acquisition is verified before execution.
- [ ] Policy digest and run admission are durable and idempotent.
- [ ] The fixed mission is deterministic, bounded and registered.
- [ ] Tool permissions and budgets are enforced before side effects.
- [ ] A real supported development verification profile executes the exact admitted revision.
- [ ] QA is computed from validated test artifacts.
- [ ] Evidence is bounded, hashed, scoped and survives restart.
- [ ] Run/mission history is inspectable in the existing dashboard.
- [ ] Execution, QA and Trust remain separate and truthful.
- [ ] Negative authorization, cross-tenant and adversarial tool tests pass.
- [ ] Browser journey passes on desktop and mobile.
- [ ] Clean-profile startup and smoke workflow pass.
- [ ] All relevant CI and regression suites pass or explicitly explain any skipped job.
- [ ] Final evidence packet and known-limitations report are complete.
- [ ] Independent review findings are resolved or explicitly block the relevant acceptance claim.

---

# 11. Evidence deliverables

Create one evidence directory per day:

\`docs/pilot/evidence/CLOSEOUT-DAY-1/\` through \`CLOSEOUT-DAY-6/\`.

Each directory contains:

- \`REPORT.md\` — objective, environment, acceptance table, exact SHAs, limitations.
- \`commands.log\` — exact commands and exit codes.
- JUnit/XML or machine-readable test summaries.
- Browser journey checkpoints.
- Safe synthetic mission/plan/activity/evidence fixtures.
- Migration/schema/contract digests where applicable.
- \`SHA256SUMS\` for every referenced artifact.

The final directory must additionally include:

- \`FINAL-ACCEPTANCE.md\`
- \`KNOWN-LIMITATIONS.md\`
- \`INSTALL-AND-OPERATE.md\`
- \`RELEASE-DECISION.md\)

No credentials, customer source, private logs, access tokens or signing keys in Git evidence.

---

# 12. Delivery decision

At the end of 19 December, report one of these outcomes:

**PILOT_CANDIDATE_ACCEPTED**  
All P0 acceptance criteria pass. Controlled non-production pilot use may proceed within documented development-profile restrictions.

**PILOT_CANDIDATE_ACCEPTED_WITH_LIMITATIONS**  
Core journey passes, but explicitly scoped P1 items or unavailable integrations remain. Users are told exactly what is unsupported.

**PILOT_BLOCKED**  
A P0 correctness, security, tenancy, evidence or reliability gate fails. Do not present the product as ready.

In all three cases, **production remains NO-GO** until the independent KVM, teardown, signer, recovery, ingress and security gates are accepted.

The closeout succeeds by shipping one dependable, honest end-to-end product journey—not by maximizing feature count.
