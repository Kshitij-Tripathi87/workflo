# Workflo — Day 3 execution brief
## Deterministic mission orchestration, profile registry, capability enforcement, budgets, and durable agent activity

**Sprint branch:** `sprint/five-day-product`  
**Planning baseline:** Day 2 evidence commit `e997af14b9862c1f62532edc31a1aadd2c511774`  
**Day 2 implementation:** `e5e2c066733bf6330654ebbf9cd6ebd294e9045d`  
**Delivery class:** LOCAL_INTEGRATION_TESTED · development profile only  
**Implementation owner:** Codex CLI (sole production-code writer)  
**Independent reviewer:** GPT-6 (review-only)

---

## 1. Day 2 assessment and starting truth

Day 2 delivered a real authenticated Owner/Developer project-to-admission journey, exact-commit admission, idempotent replay, immutable policy pinning, project-access revocation, run history/timeline, an admission JSON export, and a local consistency inspector.

The evidence is explicit about what this agent does and does not prove:

- It uses the existing worker `execute_step` and `ToolGateway` for one fixed read, then recomputes the policy and admission digests.
- It rejects four internally inconsistent records, but the exported JSON is unsigned. A party that rewrites the entire record can recompute its digests.
- It does not authenticate the Git provider, prove that the commit exists, check out source, run application tests, use an LLM, boot a guest, verify teardown, or create a trusted receipt.
- The policy's image digest and pool UUID used in the browser journey were synthetic values. No runner was enrolled.
- The focused Day 2 PostgreSQL suite passed 52 tests; the agent/tool/adversarial suite passed 40; dashboard preflight passed 13; launcher safeguards passed 5; the browser journey passed 9 checkpoints; the prior browser smoke passed 5; lint/typecheck/build passed 3 checks.
- Dashboard CI and Worker Engine CI succeeded on implementation commit `e5e2c066733bf6330654ebbf9cd6ebd294e9045d`. The Worker Engine Docker job was skipped. The full control-plane backend suite was not rerun. No real Docker container, guest, KVM execution, production ingress, or trusted receipt is claimed.

### Source audit: what already exists

Reuse these foundations; do not build a parallel agent product:

1. `packages/workflo-schema/src/workflo_schema/contracts/agentic.py` defines `AgentProfileV1`, `AgentProfileRegistryV1`, `AgenticMissionV1`, `AgentTaskV1`, `AgentPlanV1`, `AgentCapabilityGrantV1`, `AgentActionEventV1`, `AgentExecutionRecordV1`, and `AgentArtifactRefV1`.
2. The same package already has canonical digests, a deterministic DAG topological sort, and `validate_plan_against_mission`. Python tests and a TypeScript mirror/test suite already exist.
3. `apps/worker-engine/src/workflo_worker/agent_runner.py` and `agent_tools.py` provide an in-guest task runner and a five-tool allowlist. `packages/sandbox-runtime` also has development orchestration foundations, but it must not become a second control-plane or a second production lifecycle engine.
4. `apps/control-plane/app/api/dispatch.py` already owns PostgreSQL-backed runner admission, project/policy scope, run attempts, and `run_events`.
5. The `run_events` table is already project-scoped with forced RLS and append-only UPDATE/DELETE policies. Reuse it as the run/attempt activity ledger where its contract is sufficient.

**The gap is integration and enforcement, not lack of schema names.** These agent contracts are not yet connected end-to-end to an admitted run, a runtime grant-aware ToolGateway, a deterministic mission supervisor, a durable mission result, and the existing run-inspection experience.

### Immediate ToolGateway findings to fix first

The source review identified two concrete resource/network guardrail defects in `agent_tools.py`:

- `_http` validates the initial URL, then calls the default urllib opener. Default urllib redirect handling can follow a redirect to a destination that was not checked by `_validate_http_url`. Add a redirect policy that revalidates every hop and denies external, scheme-changing, userinfo, private/metadata, or otherwise disallowed destinations before the redirected request is sent. Test with a local redirect server and a canary opener proving the prohibited target is never contacted.
- `_read_file` caps the preview but then calls `resolved.read_bytes()` again to hash the entire file. A large file can therefore bypass the intended memory bound. Enforce a clear maximum file size and calculate the digest incrementally with bounded reads (or reject oversized files). Add tests proving no unbounded whole-file read is used.

These are Day 3 prerequisites, not optional cleanup.

---

## 2. Day 3 product outcome

Deliver one **deterministic, development-only agent mission** attached to a real admitted Workflo run. The mission must be:

- Compiled and scheduled by a deterministic Mission Supervisor (not an LLM).
- Resolved against a Workflo-owned, immutable, digest-addressed profile registry.
- Validated against the admitted run, exact commit, organization, project, policy digest, attempt, profile, tool registry, and budgets.
- Executed sequentially through the existing ToolGateway with a short-lived, least-privilege capability grant.
- Bounded by enforced tool-call, elapsed-time, output, log, retry, and concurrency limits.
- Persisted to PostgreSQL with append-only action/activity events and a scoped evidence result.
- Visible inside the existing Runs detail experience, without adding a new dashboard section or weakening the existing run outcome model.

### The first supported mission

Implement only `admission_consistency_v1`:

1. Read the bounded, server-produced admission projection for the admitted run.
2. Validate the run/project/attempt/commit and policy binding against the server-side admission record.
3. Recompute the canonical policy and admission-event digests.
4. Verify the expected admission event and attempt binding.
5. Verify that an admission-only record does not claim application execution, QA success, trust verification, or a receipt.
6. Produce a bounded, typed report and evidence reference.

The result should say **internally consistent** or a specific bounded failure code. It must never say “source verified”, “tests passed”, “secure”, “isolated”, or “trusted”. The original run remains Execution=Queued, QA=Not evaluated, Trust=Unverified, Receipt=Unavailable until independent evidence changes those states.

This mission exercises the orchestration, registry, grant, budget, event, and evidence path without pretending that a queued run has executed customer code.

---

## 3. Architecture and responsibility boundaries

### 3.1 Deterministic Mission Supervisor

Implement the supervisor as a deterministic service in the existing Workflo control-plane/worker-engine boundary. It is not a model, planner prompt, or general-purpose autonomous orchestrator.

Responsibilities:

- Accept a known mission type and authenticated run context.
- Load the authoritative run, attempt, project, organization, pinned policy, and current registry snapshot.
- Construct an immutable `AgenticMissionV1`.
- Compile a known, versioned plan template into an `AgentPlanV1`.
- Validate all cross-object references before any tool call.
- Create one capability grant per task.
- Execute topologically in stable order with `max_parallel_tasks=1`.
- Enforce cancellation, idempotency, deadlines, retry ceiling, and budget accounting.
- Persist mission/task transitions and bounded action events.
- Finalize a mission result independently of the run's Execution, QA, and Trust dimensions.

The supervisor, not the agent, owns all lifecycle transitions. Guest/agent output is an observation only. It cannot complete a Workflo run, change a policy, approve a profile, assign tools, mark a finding verified, sign a receipt, or change trust state.

### 3.2 Profile registry and registration

Use a **Workflo-owned built-in registry** for Day 3. The only enabled profile is:

- ID: `admission-inspector`
- Version: `1.0.0`
- Role: a non-model deterministic role such as `ingestor` or `test_designer`
- Task type: `admission_consistency_v1`
- Model profile: none
- Model artifacts: none
- Tool set: the one narrowly required read-only admission-record tool
- Network-write tools: none
- Filesystem access: only the private admission projection/read scope
- Runtime bundle and input/output schema: pinned digests
- Default parallelism: one

Registry rules:

- Registration means inclusion in a reviewed, versioned Workflo-owned manifest. It does not mean an agent can register itself.
- Reject duplicate profile ID/version, duplicate tool IDs, unknown tool references, role mismatch, revoked profile digest, unknown task type, or digest mismatch.
- A profile version is immutable. Changes produce a new version and digest.
- No customer-supplied runtime bundle, arbitrary plugin, dynamic Python import, arbitrary entrypoint, shell tool, or model-provider registration in this sprint.
- No public Agent Builder UI or marketplace.

### 3.3 Mission and plan validation

Reuse the canonical Pydantic contracts and TypeScript mirrors. Do not invent alternate JSON formats.

Extend validation and tests where needed to enforce:

- Mission organization/project/run/source commit/policy digest match the authoritative admitted run.
- The plan binds the exact mission, run, attempt, source commit, policy digest, registry digest, and compiler version.
- Every task profile is selected by the mission, present in the registry, non-revoked, role-compatible, and approved for the task type.
- Every task tool is in both the profile and the registry, and that tool permits the task role.
- Task output schema digest matches the registered profile output schema.
- Every task budget fits within its profile grant; aggregate sequential use fits within the mission budget.
- Plan parallelism does not exceed the mission/profile ceilings; Day 3 is exactly one.
- Unknown dependencies, cycles, duplicate task IDs, duplicate tool grants, excessive node count, and cross-tenant references fail before execution.
- Exact run source identity is bound to the full 40-character commit SHA supplied at admission. Do not change the existing schema's versioned compatibility rules silently; validate the admitted run's stronger requirement at this boundary.

The mission planner must use fixed server-side templates for the supported task type. Do not accept a model-generated arbitrary DAG or arbitrary objective as executable instructions.

### 3.4 Capability grants and ToolGateway

Generate each grant server-side and bind it to:

- Organization, project, run, attempt, sandbox/development-execution identity, task, agent, profile digest.
- Policy digest, tool-registry digest, exact allowed tool IDs, filesystem scopes, and network-policy digest.
- Budget, nonce, issue time, and expiry.

The agent cannot mint, alter, widen, refresh, or sign its own grant. The gateway must validate the grant at the point of every tool invocation, immediately before any side effect.

Add a grant-aware gateway layer without breaking the existing `ToolGateway` public contract. Use a static, reviewed mapping from logical tool IDs to existing implementations. The mapping is not importable or extendable from task JSON.

For each call, enforce in this order:

1. Parse and schema-validate the tool name and arguments.
2. Resolve the exact active profile/task grant.
3. Check grant expiry, scope, nonce/replay state, role, and tool ID.
4. Check path/endpoint scope and the current network policy.
5. Check cancellation and the budget before invoking the tool.
6. Invoke the fixed implementation.
7. Bound and redact output; compute request/result digests.
8. Record allowed or denied action event with a monotonic sequence.

Default deny. Count denied attempts against the tool-attempt budget. Repeatedly denied requests must not permit unlimited work or hide from the activity ledger. HTTP POST is not included in this mission. Any future network-write tool requires a separate explicit approval path.

For this Day 3 local profile, the capability grant may be unsigned only when the execution mode is explicitly tagged `LOCAL_DEVELOPMENT_UNSIGNED`. Trust remains unverified. Any production/strict worker path must reject an unsigned grant; do not add or reuse production signing keys for this work.

### 3.5 Budget enforcement

Use `AgentBudgetV1` as the canonical wire contract and add a runtime budget manager.

The effective ceiling is the minimum across mission, profile, task, and operator policy. Enforce measurable budgets before side effects:

- Tool attempts (including denied attempts).
- Monotonic elapsed time / task deadline.
- Output bytes and log bytes.
- Retry count (zero for Day 3).
- Parallel tasks (one).
- Inference requests and tokens (both zero; no model call).

When a budget is exhausted, stop the mission deterministically, mark the task/mission `BLOCKED` or `TIMED_OUT` with a stable failure code, persist the event, and do not silently continue.

Do not claim CPU, memory, or disk enforcement if the local runtime does not enforce them. Report unavailable measurements as unavailable. The local workflow is data-only and must not execute repository code or shell commands.

### 3.6 Persistent activity and evidence

Use the existing PostgreSQL run/attempt authority. Prefer reusing the existing append-only, RLS-protected `run_events` ledger. If additional bounded agent event fields or mission state are necessary, add a minimal additive migration with:

- Tenant/project/run/attempt foreign-key binding.
- Forced row-level security with the existing dispatch project context.
- Append-only event policy (no UPDATE or DELETE).
- Unique monotonic sequence per attempt.
- Bounded, allowlisted summaries only; never persist raw prompts, chain-of-thought, secrets, raw file bodies, or arbitrary tool output.

Persist the mission snapshot and compiled plan/digests, registry snapshot digest, budget ceilings/usage, task execution records, action events, and a report artifact reference. Use existing artifact/evidence plumbing where it is genuinely suitable. If a local-only artifact file is needed, keep it in the private Workflo state directory, record its digest/size/media type, and label it DEVELOPMENT_ONLY. Do not expose local storage paths through the dashboard/API. Do not invent an object-storage service in Day 3.

Activity must survive application restart and be queryable by the authorized project members. Cross-project/cross-organization reads must return the existing non-enumerating denial behavior.

---

## 4. Run API and dashboard integration

Add only additive, versioned `/v2` API routes through the existing authenticated same-origin proxy. Reuse `actor`, `scope`, tenant context, and existing role permissions.

Suggested minimal surface (adapt to repository conventions):

- Registry read: list approved built-in profiles and registry digest.
- Mission create/inspect: create the fixed `admission_consistency_v1` mission for an already admitted run, with required idempotency key.
- Mission detail: show mission status, plan digest, profile/version, task states, budget ceilings/usage, and evidence references.
- Activity list: cursor/sequence-based event retrieval for the mission/run.

Permission rules:

- A project member needs `runs.submit` to create the inspection mission.
- A project member with `projects.read` may inspect only missions attached to a project they can read.
- No Developer can edit registry profiles, policy, tools, capabilities, or budgets.
- No user may provide their own allowed tool list, capability grant, model provider, runtime digest, or plan body.
- API admission is idempotent. A same-key/same-input retry returns the original mission; same key with different input returns a conflict.

In `apps/dashboard`, extend the existing Runs detail panel only. Show:

- Mission/profile/version and registry digest.
- Deterministic task list and current task state.
- Activity timeline with timestamps, tool IDs, allowed/denied result, bounded summary, and event digest.
- Budget used vs. enforced ceiling; explicitly label non-enforced CPU/memory/disk fields as unavailable.
- Evidence report identifier, digest, size, and development-only classification.
- Mission status separate from run Execution/QA/Trust/Receipt.

No new navigation section, Agent Builder, workflow canvas, or speculative analytics screen.

---

## 5. Required security fixes and adversarial tests

Before accepting the Day 3 mission runtime, add tests for:

### Tool boundary
- Internal URL redirect to external host is denied before the redirected host is contacted.
- Redirect chain cannot change to HTTPS, embed userinfo, reach private/metadata addresses, or bypass the allowed suffix.
- Oversized file is rejected or hashed incrementally with bounded memory; no whole-file reread.
- Symlink escape, traversal, encoded traversal, relative path, and disallowed root are denied.
- Unknown tool, malformed arguments, extra arguments, unsupported method, and network-write tools are denied.
- Every allowed/denied call is recorded exactly once with a monotonic sequence.

### Registry and mission
- Duplicate/unknown profile, duplicate/unknown tool, role/task mismatch, revoked digest, changed profile payload, and wrong registry digest.
- Plan references unselected profile, wrong schema digest, unknown dependency, cycle, excessive nodes, and parallelism above one.
- Cross-organization/project/run/attempt/profile/policy mismatch.
- Per-task or aggregate mission budget escalation.
- Same idempotency key/same input replay; same key/different input conflict.

### Capability and budget
- Expired grant, not-yet-valid grant, wrong run/attempt/task/sandbox, changed digest, replayed nonce, ungranted tool, widened path, widened endpoint, or changed role.
- Tool-attempt budget counts denials; elapsed deadline is checked before invocation; output/log caps are enforced.
- Model call is impossible for this profile; no fallback to a remote model.
- Budget exhaustion prevents subsequent tool side effects and produces a durable event.
- Cancellation prevents additional task/tool work.

### Persistence and authorization
- Mission, plan, activity, and evidence metadata survive restart.
- Project and organization RLS tests use the real restricted PostgreSQL runtime role.
- Attempt sequence is unique and monotonic under concurrent requests.
- UPDATE/DELETE of immutable activity records is denied.
- Non-member, revoked Developer, other project, and other organization cannot read the mission or events.
- Browser logout/revoked session behavior remains unchanged.

---

## 6. Implementation sequence

Work in small increments, each with a focused failing test first.

1. **Baseline and red tests:** fetch the sprint branch, verify the base SHA and clean worktree, inspect Day 2 paths, add redirect and large-file regression tests.
2. **Contract closure:** extend Python schema validation and TypeScript parity tests for the missing mission/plan/profile/grant bindings and aggregate budgets. Regenerate schemas from the Python authority.
3. **Registry/compiler:** add one immutable built-in profile, registry snapshot digest, and a deterministic compiler for `admission_consistency_v1`. Prove repeated compilation yields the same plan digest.
4. **Supervisor:** implement deterministic sequential task scheduling, idempotency, task lifecycle, cancellation, and stable failure codes. No model.
5. **Grant-aware gateway:** implement the static tool mapping, schema validation, grant checks, and runtime budget manager; preserve existing gateway behavior for legacy callers.
6. **PostgreSQL persistence:** persist mission snapshots, task states, action events, and evidence metadata; add only necessary additive migrations and RLS/append-only tests.
7. **API and proxy:** expose the minimal authenticated mission/registry/detail/activity routes. Update the same-origin proxy allowlist exactly; no catch-all forwarding.
8. **Dashboard:** add the agent activity panel to existing run detail. Do not add a new screen.
9. **Integrated browser acceptance:** create project/policy/run using the Day 2 journey, launch the inspection mission, inspect activity/evidence, restart, and verify persistence.
10. **Final hardening:** run affected suites and CI, inspect the full diff, secret scan, migration checksums, generated schema diff, and evidence hashes. Fix and rerun failures before pushing.

---

## 7. Acceptance criteria

Day 3 is **LOCAL_INTEGRATION_TESTED** only when all the following pass against real local PostgreSQL and the actual authenticated application:

1. One admitted run creates one deterministic, idempotent mission.
2. The registry resolves exactly one approved built-in profile and the profile/tool/registry digests are persisted.
3. The deterministic plan validates and binds the exact run, attempt, commit, policy, and registry.
4. The mission executes sequentially with a scoped read-only grant through the existing ToolGateway.
5. All tool calls and denials are budgeted and durably recorded; the external-redirect and large-file regressions are closed.
6. Mission/task statuses and bounded evidence report persist across application restart.
7. The existing run detail UI displays actual mission state, activity, budgets, and evidence digest.
8. Cross-project and cross-organization access is denied under real RLS.
9. Dashboard CI and Worker Engine CI pass; PostgreSQL integration, contract parity, adversarial, lint, typecheck, build, and Chromium journey pass.
10. The report includes exact base/implementation/evidence SHAs, commands, exit codes, pass/fail/skip counts, migration/schema hashes, and known limitations.

The mission can complete successfully while the parent run remains queued. Do not change the parent run's QA or trust outcome.

---

## 8. Hard non-goals and stop conditions

Do **not** implement during Day 3:

- Real Firecracker/KVM or guest execution; no KVM host is available/authorized.
- Repository checkout, test execution, arbitrary source inspection, shell, patch application, merge, deployment, or customer-code execution.
- Hosted LLM, local model packaging, model inference, agent-generated plans, or model fallback.
- Multi-agent concurrency, parallel DAG scheduling, speculative agents, automatic delegation, or self-registration.
- Customer-supplied profiles, marketplace/plugins, general Agent Builder UI, or a workflow canvas.
- Agent authority to change policy, capability, registry, role, budget, execution/QA/trust state, or receipts.
- Production signing, signer provisioning, key management, SEC04-08 closure, or changes to existing release branches.
- A new queue, scheduler service, object-storage service, or parallel orchestration framework.
- New broad dashboard screens or work in `backend/` and `frontend/` (adjacent Cortex product).

Stop and report a blocker if an implementation requires weakening RLS, egress, filesystem boundaries, startup guards, existing role permissions, or evidence/receipt requirements. A failed or unavailable capability must remain BLOCKED/UNVERIFIED, not be replaced by a mock.

---

## 9. Evidence packet and handoff

Create `docs/pilot/evidence/SPRINT-DAY-3/` containing:

- `REPORT.md` — scope, environment class, exact SHAs, acceptance table, limitations.
- `commands.log` — exact commands and exit codes.
- `postgres.xml`, `agent.xml`, `contracts.xml`, and dashboard/browser results where applicable.
- `journey.txt` — end-to-end checkpoints.
- `mission.json`, `plan.json`, `activity.jsonl`, and `inspection.json` with synthetic data only.
- `SHA256SUMS` — hashes for every evidence artifact.

No secrets, real customer source, signing keys, access tokens, or raw private logs may be committed.

Final delivery must include the sprint branch link, implementation SHA, evidence SHA, CI run links, passed/failed/skipped totals, and an explicit statement that production and trusted execution remain NO-GO.
