# Current Workflo implementation to Deployment Assurance target

The inventory below records the pre-implementation baseline. The subsequent
deployment action implementation and outstanding qualification are tracked in
[M1 implementation map](../deployment-assurance/M1_IMPLEMENTATION_MAP.md) and
[M1 acceptance matrix](../deployment-assurance/M1_ACCEPTANCE_MATRIX.md).

Audit date: 8 December 2026 (Asia/Calcutta). Inspected candidate: `impl/m1-verified-evidence` at `d0e1d39385ea86370a53c0d61f18d2ff052c57b0`, initially clean. This is a source audit and local verification, not pilot qualification. The other checkout, `../source`, is at `678fdd98af25a6425f134206d3c9c85e08cf424e` and was preserved.

**Critical provenance gap:** neither checkout contains `contracts/assurance.py` or `test_assurance_contracts.py`. `git log --all -- .../assurance.py` in this checkout has no entries. The reported circular-import fix, 60 tests, three failures and `evaluate_assurance` therefore cannot be inspected here. No replacement assurance package or guessed wire schema was created. Supply the candidate SHA/patch and its parent before accepting the contract gate.

Classifications describe the work needed, not test maturity: REUSE (already owns the responsibility), EXTEND (add behavior to its owner), INTEGRATE (connect existing owners), REPLACE (requires a migration), NEW (missing), BLOCKED (external prerequisite). Every subsystem below has one primary classification. Related infrastructure blockers do not turn source-code presence into readiness.

## Repository boundaries and findings

`PRODUCT_BOUNDARIES.md` and `docs/agent-workspace/WORKFLO-PILOT-MASTER-CONTEXT.md` establish `apps/control-plane`, `worker`, `apps/worker-engine`, `packages/workflo-schema` and `apps/dashboard` as Workflo owners. `backend/` and `frontend/` serve Cortex Autopilot; their contracts, receipts and screens are not substitute Workflo implementations. `packages/db` and TypeScript contracts must not become a second Python control plane or authored schema.

There is substantial reusable M1 code: OAuth admission, PostgreSQL transactional run/attempt/dispatch intent, Ed25519 runner authentication, nonce storage, fenced leases, pinned Git source execution, worker evidence, independent observation input and receipt publication. Its existence does not establish a deployment adapter, remote Kubernetes observer or assurance evaluator. `IndependentKVMObservation` is a signed input model, not an implemented independent observer.

Local test evidence is indexed in [EVIDENCE_INDEX](../deployment-assurance/EVIDENCE_INDEX.md). Unless explicitly listed there, tests below are identified acceptance assets, not newly executed results.

## 1. Control plane — EXTEND

- Current paths/responsibility: `apps/control-plane/app/api/v2_authorization.py` authenticates native OAuth principals and project access; `services/m1_admission.py` validates pinned run submissions; `/v1/runs` remains compatibility API.
- Target/reuse: preserve this API owner and additive `/v2` behavior; admit scoped agent assurance operations through the same tenant and durable boundaries.
- Missing/changes: assurance request models, immutable contract resolution, allowed deployment targets and adapter policy. Preserve existing callers; do not reinterpret test-run authorization as deployment permission.
- Dependencies/security: identity registry, recovered assurance contract, PostgreSQL/RLS; derive tenant from authenticated principal and reject cross-project requests before effects.
- Existing tests: `test_identity_binding.py`, `test_run_subresource_authz.py`, `test_v2_authorization_postgres.py`, `test_m1_admission_postgres.py` under `apps/control-plane/tests`.
- Acceptance/evidence: wrong tenant/scope/version/target denied; valid request returns persisted ID; record request digest, contract digest, authorization decision and audit event. Status: IMPLEMENTED_UNVERIFIED for assurance admission; M1 code exists.

## 2. Agent identity and signed requests — EXTEND

- Current paths/responsibility: `services/m1_trust.py::RunnerRegistration`, `services/m1_runner_claims.py::authenticate_runner/begin_operation`, `db/models.py::M1RunnerNonce`; configured runner keys, approval expiry, project binding, signed path/body claims and durable nonce consumption.
- Target/reuse: reuse Ed25519 verification, expiry/replay patterns and tenant scope for a distinct submitting agent principal. Human, agent, runner, observer and receipt signer remain distinct authorities.
- Missing/changes: persistent agent registration/revocation, contract scopes, key versions/expiry and deployment-request envelope. Runner enrollment is not agent enrollment.
- Dependencies/security: owner-controlled enrollment authority and trust-key custody; no self-enrollment grants or private keys in agent prompts/guest.
- Existing tests: `test_m1_runner_claims_postgres.py`, `test_v2_authorization_postgres.py`; worker `test_m1_assignment.py` tests assignment verification.
- Acceptance/evidence: signature/body/path substitution, expired/revoked key, replay and foreign contract denied; concurrent replay consumes nonce once. Save public key ID, scope decisions and negative-test results. Status: NOT_STARTED for submitting agents.

## 3. Contract definitions and evaluation — BLOCKED

- Current paths/responsibility: `packages/workflo-schema/src/workflo_schema/contracts/{canonical,lifecycle,outcomes,runspec,policy,events,evidence,receipt,agentic,patch,m1_lease,m1_evidence}.py`; authored Pydantic contracts and deterministic helpers.
- Target/reuse: integrate the existing assurance candidate in this package, retain legacy root exports and existing v1 contracts; generated JSON Schema remains derived.
- Missing/changes: requested `assurance.py`, its tests and parent SHA are unavailable. No implementation or semantics of `evaluate_assurance` can be claimed. Obtain original files, reproduce exact failures, then extend exports/generation with parity fixtures.
- Dependencies/security: candidate provenance and frozen expectation/observation rules. Evaluator must be pure, deterministic and unable to turn unknown/missing evidence into success.
- Existing tests: schema `test_contracts_v1_{core,golden,schemas,receipt_patch}.py`, `test_agentic_contracts.py`, enums and legacy API tests. 312 package tests pass; 24 generated schemas match; fresh installed public imports pass.
- Acceptance/evidence: original 60-test run with tracebacks, parent comparisons in isolated worktree, full transition matrix, fixed golden I/O, serialization/digest parity and clean installed imports for assurance. Status: BLOCKED; P1 remains open.

## 4. Database and migrations — EXTEND

- Current paths/responsibility: `apps/control-plane/app/db/models.py` contains `M1Run`, `M1RunAttempt`, `M1DispatchIntent`, runner presence/nonces/leases and progress; `bootstrap_schema.py` creates tables and applies `db/rls/001_tenant_rls.sql`.
- Target/reuse: persist assurance action, immutable contract reference, admission facts, observations, QA and receipt references in this database, using existing run/attempt ownership where semantics fit.
- Missing/changes: agent/contract/observation records, assurance-specific joins and incremental upgrade migrations. `create_all` does not perform arbitrary existing-table upgrades; Cortex Alembic migrations do not own Workflo.
- Dependencies/security: schema-owner migration role distinct from forced-RLS runtime role; additive migration and backfill/recovery plan before deployment.
- Existing tests: `test_postgres_rls_integration.py`, `test_production_database_guard.py`, M1 PostgreSQL tests.
- Acceptance/evidence: rollback leaves neither action nor dispatch intent; upgrade existing database, tenant-query isolation and restore drill. Save migration revision, SQL and database-role checks. Status: IMPLEMENTED_UNVERIFIED for assurance persistence.

## 5. Durable dispatch/outbox — EXTEND

- Current paths/responsibility: `services/m1_admission.py::admit` commits run/attempt/dispatch/audit in one transaction; `m1_runner_claims.py` handles signed claims and fenced lease updates. Older `db/durable.py` and `services/dispatch_service.py` implement `/v1` dispatch/retry. `db/queue.py` is explicitly development-oriented.
- Target/reuse: extend M1 intent/claim machinery for authorized operation types; do not route new durable work only through the in-memory queue or create another dispatcher.
- Missing/changes: contract/adapter/target bindings, recovery policy for uncertain deployment effects, idempotent operation IDs. Reconcile v1 and M1 behavior deliberately; never automatically replay a deployment after unknown completion.
- Dependencies/security: persisted admission and attempt fencing; worker cannot expand target scope or reuse expired authority.
- Existing tests: `test_durable_dispatch.py`, `test_m1_admission_postgres.py`, `test_m1_runner_claims_postgres.py`.
- Acceptance/evidence: API/worker crash and restart, duplicate delivery, stale fencing, bounded retries and no second active operation. Save database IDs and lease/recovery trace. Status: IMPLEMENTED_UNVERIFIED for assurance dispatch.

## 6. Agent orchestration — INTEGRATE

- Current paths/responsibility: `apps/worker-engine/src/workflo_worker/agent_runner.py` has bounded task and planner loops; `packages/sandbox-runtime/src/sandbox_runtime/planner.py` is host-side development planning; `contracts/agentic.py` models missions/plans/capability grants.
- Target/reuse: existing guest loop consumes an admitted plan and produces untrusted observations within explicit budgets. Deterministic workflow does not require a paid LLM.
- Missing/changes: connect recovered assurance scopes to the existing plan/profile/grant registry; no new orchestrator service.
- Dependencies/security: worker assignment, tool authorization and local model policy. Agent observations cannot advance trusted lifecycle or sign receipts.
- Existing tests: worker-engine `test_agent_runner.py`, `test_agent_adversarial.py`; schema `test_agentic_contracts.py`.
- Acceptance/evidence: budget exhaustion, unauthorized tool/target, malformed plan and planner failure produce bounded outcomes; save plan/profile digests and tool records labelled self-reported. Status: IMPLEMENTED_UNVERIFIED for assurance integration.

## 7. LLM gateway — INTEGRATE

- Current paths/responsibility: `apps/control-plane/app/api/v1/inference.py` builds bounded observation prompts server-side; `core/config.py` provides upstream base URL/model/key. Guest `model/llamacpp_runtime.py` supports local inference; `model/cloud_llm.py` also supports direct environment-provided cloud keys.
- Target/reuse: local deterministic checks first; any hosted inference must use the metadata-only gateway with server-held keys and approved provider routing.
- Missing/changes: reconcile direct cloud client and gateway custody before permitting hosted assurance workloads; bind provenance to admitted contract and enforce budget. Existing direct-client code is not proof of acceptable production key custody.
- Dependencies/security: approved provider/base URL, privacy guard, spend cap and runtime egress; no customer source/provider secret enters an unapproved model path.
- Existing tests: control-plane `test_inference_gateway.py`; worker-engine `test_no_log_guard.py`, `test_llamacpp_runtime.py`, `test_executor_llamacpp.py`.
- Acceptance/evidence: source-bearing payload, extra fields and secret exposure rejected; absent provider fails explicitly; save sanitized hashes and custody/egress test results. Status: IMPLEMENTED_UNVERIFIED; no paid calls made in this audit.

## 8. Tool registry and MCP — EXTEND

- Current paths/responsibility: guest `agent_tools.py::ToolGateway` implements five governed tools, path/host allowlists and JSONL records; `contracts/agentic.py` contains tool definitions and grants; `packages/contracts/src/tool-gateway.ts` is a separate TypeScript contract surface.
- Target/reuse: adapt admitted contract capabilities to existing tool enforcement; keep execution inside approved sandbox.
- Missing/changes: no production MCP execution bridge surfaced in inspected Python paths. If required later, add an adapter to existing tool gateway with fixed server/tool identities rather than another registry authority.
- Dependencies/security: scoped grants, sandbox network policy and tool schema parity; model tool selection never grants authority.
- Existing tests: worker-engine `test_agent_tools.py`, `test_agent_adversarial.py`, TypeScript `packages/contracts/tests/tool-gateway.test.ts`.
- Acceptance/evidence: traversal/symlink/SSRF and unregistered tool denied; record allowed/denied calls without secrets. Status: IMPLEMENTED_UNVERIFIED for assurance tooling; MCP bridge NOT_STARTED.

## 9. Sandbox manager — REUSE

- Current paths/responsibility: `worker/src/workflo_worker_host/{manager,firecracker_client,admission,network,slice,guest_supervisor}.py` owns strict host execution. `apps/sandbox-executor`, `supervisor` and `packages/sandbox-runtime` are Docker/namespace development paths.
- Target/reuse: the existing host manager is the only strict microVM owner. Deployment adapter targets must be separately authorized disposable resources; no second Firecracker manager.
- Missing/changes: bind any new operation policy to existing assignments and qualification evidence; actual host behavior still requires qualification.
- Dependencies/security: approved runtime hashes, KVM host, host resource/egress enforcement, independent teardown; development execution is not a production fallback.
- Existing tests: worker `test_manager.py`, `test_admission.py`, `test_network.py`, `test_slice.py`, `test_guest_supervisor.py` and `integration/test_kvm_boot.py`.
- Acceptance/evidence: genuine VM boot, bounded execution, egress denial, forced termination and all teardown probes; save host identity and artifact hashes. Status: IMPLEMENTED_UNVERIFIED on this audit host, not REAL_KVM_TESTED.

## 10. Build/test runner and QA — EXTEND

- Current paths/responsibility: `worker/src/workflo_worker_host/{m1_source,m1_guest,workload}.py`, guest worker `executor.py` and adapters; `contracts/m1_evidence.py::PinnedPytestResult` binds source/profile, output/JUnit hashes and QA exit mapping.
- Target/reuse: QA against admitted full revision or artifact digest; reuse pinned pytest profile and source acquisition.
- Missing/changes: assurance QA-required/optional policy, explicit linkage to deployed artifact and freshness, and disallow reuse from another revision/attempt.
- Dependencies/security: contract, immutable source/artifact and guest boundary; raw output remains untrusted and bounded, credentials remain host-side.
- Existing tests: worker `test_m1_pinned_source.py`, `test_workload.py`, `test_guest_runtime.py`; worker-engine `test_executor.py` and integration tests.
- Acceptance/evidence: moved branch cannot change source; swapped artifact/revision fails; required missing QA prevents qualified decision, optional absent QA remains explicit. Save source/profile/artifact/output/JUnit digests. Status: IMPLEMENTED_UNVERIFIED for assurance QA binding.

## 11. Firecracker/KVM host qualification — BLOCKED

- Current paths/responsibility: existing worker host above and `scripts/linux` qualification tooling; accepted ADR-0022 defines strict isolation.
- Target/reuse: qualify the existing host on an authorized Linux x86_64/KVM machine, not emulate production using Windows/Docker.
- Missing/changes: this audit runs on Windows; no authorized acceptance host or KMS/HSM signing command was supplied to this task. Historical host claims are not requalification.
- Dependencies/security: owner-authorized host, immutable images/binaries, isolated runner/observer/signer credentials and resource probes.
- Existing tests: `worker/tests/integration/test_kvm_boot.py`; release/teardown verification scripts.
- Acceptance/evidence: real boot, profile pass/fail, independent observation, enforced cleanup, offline receipt verification and three reproducible runs. Status: BLOCKED; no production isolation or compliance claim.

## 12. Remote observer — NEW

- Current paths/responsibility: worker host lifecycle/protocol observations and `IndependentKVMObservation`/`SignedKVMObservation` models exist; `m1_signer.verify_observation` validates signed inputs. M1 publication tests fabricate independent observations with test keys.
- Target/reuse: independent customer-plane deployment watcher with registered source identity, heartbeat, target UID/resourceVersion and authenticated bounded event ingestion. Reuse canonical evidence/digest primitives.
- Missing/changes: no Kubernetes watch/remote deployment observer producer was found in active Python paths. Implement under the customer data-plane boundary only after contract recovery and interface review; signed input acceptance alone is not real observation.
- Dependencies/security: read-only cluster identity, approved target selectors, clock/sequence policy, durable ingest and network trust. Runner/agent cannot assert their own effects as independent observations.
- Existing tests: `test_m1_verified_evidence_postgres.py` exercises synthetic observation publication, not watches.
- Acceptance/evidence: real disposable deployment, disconnected watch/resync, heartbeat expiry, duplicate/reordered events, forged source and cross-target events. Save independently collected events and source key/cluster identity. Status: NOT_STARTED for deployment observation.

## 13. Deterministic reconciliation — NEW

- Current paths/responsibility: lifecycle/outcome helpers, `m1_evidence` binding validators and signer equality checks exist. `packages/sandbox-runtime/judge.py` is development QA judging, not deployment reconciliation.
- Target/reuse: recovered `evaluate_assurance` should own pure expected-versus-observed decisions; reuse contract and evidence validators rather than LLM judging.
- Missing/changes: no deployed assurance evaluator/observation correlation was available. Specify exact target, revision, time-window, completeness and conflict rules against the recovered candidate before wiring.
- Dependencies/security: immutable contract snapshot, trusted observer, QA artifact binding and stable deterministic clock input. Missing/stale/conflicting events cannot yield success.
- Existing tests: v1 golden outcome tests; no assurance golden cases available.
- Acceptance/evidence: golden success/mismatch/unknown/timeout/conflict cases, input permutation/idempotent replay and cross-run substitution; retain exact canonical input/output and evaluator version. Status: NOT_STARTED in available candidate.

## 14. Evidence storage and provenance — EXTEND

- Current paths/responsibility: `contracts/evidence.py`, `contracts/m1_evidence.py`, `workflo_schema/m1_files.py`, `sandbox_isolation/evidence_binding.py`; host evidence spool, canonical hashes and publish-once files; `services/m1_publications.py` scopes API reads.
- Target/reuse: extend immutable attempt-bound manifests with contract/request/agent/observer/deployment/QA/reconciliation references.
- Missing/changes: deployment provenance and raw QA artifact retrieval/retention policy; durable customer storage, recovery and object-store qualification. Current API worker evidence projection includes an empty artifacts list; hashes do not establish stored bytes are retrievable.
- Dependencies/security: authorized storage and per-tenant retention, immutable finalization, manifest-to-bytes verification, no source/secrets in metadata.
- Existing tests: isolation `test_evidence_binding.py`, worker-engine `test_p4_release_evidence_tools.py`, M1 publication PostgreSQL test.
- Acceptance/evidence: missing/tampered/cross-run bytes rejected, retention/access enforced, restart/restore preserves immutable objects. Save manifests, digest index, access tests and restore result. Status: IMPLEMENTED_UNVERIFIED for assurance evidence.

## 15. Signer and offline verifier — EXTEND

- Current paths/responsibility: `packages/sandbox-isolation/src/sandbox_isolation/m1_signer.py` verifies independent signed KVM inputs and delegates signing to an external command; `apps/control-plane/app/services/m1_publications.py` validates publication against persisted run/evidence. Go `apps/workflo-cli-go/internal/cli/{receipt,evidence}.go` verifies v5 offline; Python `verify_receipts.py` serves legacy v1–v4.
- Target/reuse: extend evidence-backed receipt validation for assurance contracts and decisions; preserve explicit trust anchors and distinct keys.
- Missing/changes: assurance receipt format/bindings and negative vectors unavailable; do not feed v5 into the legacy verifier and interpret unsupported version as signature breakage. `worker/assignment.py::verify_signature` delegates to a two-argument callback and is not standalone cryptographic verification; M1 instead uses `m1_assignment.verify_claim` with actual signature bytes.
- Dependencies/security: independently administered observation and receipt keys, trusted offline anchors, external KMS/HSM command and canonical DSSE payload. A provider string alone is not proof of KMS/HSM custody.
- Existing tests: isolation `test_verifier.py`, `test_receipt_attacks.py`, `test_key_revocation.py`, `test_transparency.py`; worker `test_m1_assignment.py`; Go CLI tests and M1 publication PostgreSQL tests.
- Acceptance/evidence: altered payload/signature/key, wrong domain/type, cross-run evidence, forged observer, stale/missing teardown and unavailable signer all fail closed; separately run offline verifier against authentic bundles. 95 isolation tests (including eight new synthetic M1 checks) and 31 selected worker contract/protocol tests pass locally. Status: IMPLEMENTED_UNVERIFIED for assurance trust; reported signature failure remains unresolved pending candidate.

## 16. Frontend and API integration — EXTEND

- Current paths/responsibility: `apps/dashboard/app/page.tsx` is a home shell, `app/voice/page.tsx` a voice QA surface; `lib/api.ts` is a generic JSON fetcher and old run summary/status type. Home links to projects/runs/settings do not establish implemented pages. No eleven-screen Workflo console was found.
- Target/reuse: retain `apps/dashboard`; eventually show persisted action identity, agent/contract, QA, reconciliation, evidence and separate execution/QA/trust axes.
- Missing/changes: authenticated persisted action journey, generated assurance types, evidence/receipt displays and errors. Cortex `frontend` is not a donor Workflo console by default.
- Dependencies/security: qualified API/contract workflow first, tenant-safe auth, no keys in browser, explicit unknown/unverified states.
- Existing tests: `.github/workflows/dashboard.yml` builds dashboard; control-plane `test_voice.py`, `test_web_run_integration.py` are API tests, not browser qualification.
- Acceptance/evidence: browser traverses same persisted ID through API and offline trust result; refresh/retry/foreign tenant/absent receipt handled truthfully. Save browser trace, API IDs and accessibility results. Status: NOT_STARTED for assurance console; no screen expansion performed.

## 17. Customer data plane and regional infrastructure — BLOCKED

- Current paths/responsibility: `worker/` is customer host foundation; `infra/` contains reference deployment manifests classified legacy by product boundaries; local evidence publication uses directories. Control-plane deployment files exist but are not availability evidence.
- Target/reuse: customer-owned execution and observer; control-plane metadata separated from customer source/evidence; approved region and key custody, object storage, recovery.
- Missing/changes: supplied deployment owner/host, supported regional topology, qualified object storage, managed key custody, backups/restore, monitoring and incident runbooks.
- Dependencies/security: owner infrastructure decisions, tenant residency, least privilege and revocation; no new hosted fleet or regional promises from legacy manifests.
- Existing tests: startup/database guard and RLS integration suites; host acceptance and recovery evidence remain separate.
- Acceptance/evidence: customer-host deployment, private-source custody, revocation, backup restore, regional failure drill where promised; record resources/regions and measured recovery. Status: BLOCKED for production qualification; January scope remains open.

## Stable integration ownership and interfaces

This is a proposed additive design for review against the missing assurance contract, not an implemented API or schema freeze. Existing `/v1` and `/v2/runs` remain compatible. Use the same database and execution owners. Prefer extending run/attempt records with an operation type and immutable assurance references; if action semantics require a separate record, give it an explicit foreign key to the existing attempt/dispatch mechanism rather than a second queue.

| Boundary | Owner → consumer | Stable required binding and behavior |
| --- | --- | --- |
| Agent registration | Control-plane identity authority → admission | Agent ID, tenant/project, public key ID/version, contract/version scopes, target/operation scopes, expiry/revocation. Registration cannot be performed by an untrusted agent to grant itself authority. |
| Signed submission | Agent → control plane | Versioned canonical envelope: identity/key, project, contract ID/version/digest, operation/target, pinned revision/artifact, method/path/body digest, issued/expiry times and nonce. Signature domain must be explicit and distinct from runner/receipt domains; exact wire format awaits candidate. |
| Contract resolution | Contract store → admission | Resolve immutable snapshot by authorized project and digest; reject unknown/disabled version, target or capability. Bind normalized request digest; never resolve a mutable latest contract during execution. |
| Admission transaction | Control plane → database/outbox | Verify authentication and authorization; atomically consume nonce and persist action/run, attempt, contract/request digests, audit and intent. Idempotency and replay have distinct semantics; identical authorized idempotent retry returns persisted ID, conflicting body returns conflict. |
| Approved assignment | Control plane → existing worker | Signed operation/adapter version, target scope, contract/request digests, exact source/artifact, attempt, deadline, budget and fenced lease. Worker validates signature and pins before effects. Agent instructions cannot expand this scope. |
| Deployment operation | Existing worker → approved adapter | Structured typed command with operation ID and preconditions; adapter credential is narrow and customer-side. Persist result/uncertainty; no autonomous production merge/deploy. Initial acceptance target is explicitly disposable. |
| Observation ingestion | Independent observer → control plane/evidence | Signed source/cluster identity, action/target UID, revision/artifact, sequence/resourceVersion, observed time, heartbeat and event digest. Deduplicate durably, authenticate source and correlate exact admitted target. Worker result is separate evidence. |
| QA execution | Existing guest runner → evidence validator | Same attempt and pinned revision/build, QA profile/contract digest, result/output/JUnit hashes, timestamps. Required absent or mismatched QA blocks qualification. Optional absent QA is explicitly represented. |
| Reconciliation | Evidence validator → pure evaluator | Immutable expected contract plus validated observations and QA, explicit evaluation time/version. Canonical deterministic decision and reason codes; no network/model calls or mutable external state. |
| Receipt assembly | Control-plane reference set → isolated signer | Signer independently validates persisted admission, contract/request/agent binding, observer provenance, QA, deterministic decision and evidence hashes. Signer denies incomplete/inconsistent input; control plane/agent cannot request an arbitrary payload signature. |
| Offline verification | Exported bundle → existing CLI verifier | Receipt and explicit trust anchors plus contract/request/evidence snapshots; verify canonical bytes/signatures/domains, hashes, scope, decision reproducibility and limitations without API/network. New receipt fields need backward-compatible versioning and shared Python/Go vectors. |
| Console projection | Persisted API → dashboard | Same action/run/attempt IDs; agent/contract identities, expected/observed effects, QA, reconciliation and separate trust state. Pending observation or signature stays pending; never turn worker-reported completion into verified receipt. |

## Dependency-ordered next tasks

1. Recover assurance candidate and exact parent; preserve both trees, capture exact 60-test failures and reproduce each on parent in the required disposable worktree. Resolve duplicate-keyword/model-validation causes from actual tracebacks, not guesses. Treat any receipt-path signature defect as a release blocker.
2. Add candidate clean-install/import, serialization, enum/transition, canonical digest, deterministic evaluator and schema-consumer vectors. Compare package and relevant regressions; qualify P1 only with evidence.
3. Extend existing control plane for agent registration/revocation and signed scoped admission, with real PostgreSQL atomic nonce/action/outbox tests. Freeze wire interfaces against recovered models before coding them.
4. Reuse M1 worker leases and QA; implement one approved disposable deployment adapter and independent observer producer, then reconcile real effects and bind QA to the deployed artifact.
5. Extend isolated signer/offline vectors; complete persisted dashboard journey only after trust behavior is demonstrated. Three reproducible disposable runs, frozen SHA and limitations precede the December 15 demonstration. Multi-region, real KVM, custody and recovery remain distinct qualification gates.
