# Workflo System Design Rebaseline v2

## 1. Scope and baseline

Base 7fab4af59ede328a20a60960d9d367694ac196af, clean main. Branch pilot/windows-verification-preview. The December preview is a single local operator checking committed JSON or TOML manifests. A clone of a GitHub repository is a local input. Remote installation authorization, delegated fetch and execution of user code are separate milestones.

| Surface at base | Status | Decision |
|---|---|---|
| apps/control-plane/app/main.py and api/v1/runs.py | Implemented API key admission, status, cancellation and artifacts | Preserve V1, including its ownership checks. Its executor and credentials do not match a Windows manifest check. |
| /oauth and Go client | Incomplete M1 submission | Retain refresh revocation and device flow. No credential conversion. |
| apps/dashboard/app/page.tsx | Missing linked projects, runs and settings pages | Replace landing cards with preview console. Keep voice route. |
| demo/13-dec-2026 vs main | Separate action, reconciliation and signer services with SQLite tests | No UI or runner bridge. Do not import demo identities, database changes or assurance signatures. |
| worker and apps/worker-engine | Incomplete strict path | No /dev/kvm here. Real guest, teardown and independent signing blocked. |
| PostgreSQL tenant proof | Blocked for local preview | No RLS assurance from SQLite. |
| llama.cpp runtime and agent_tools.py | Existing guest mechanisms, no preview broker | Optional metadata-only advisory planning. No guest tools or cloud_llm import. |

## 2. C4 context and containers

An operator trusts the installed launcher and explicitly selects local Git roots. The browser shares one loopback origin with the FastAPI preview process. FastAPI serves a Next static export, authenticates the operator and owns SQLite. A bounded reader examines immutable Git objects. A local model can advise on check order only. The production Go client and web client instead submit through OAuth to FastAPI and PostgreSQL. An enrolled customer runner claims assignments and owns the guest boundary. A separate verifier checks evidence before signing.

## 3. Components and authority

Keep one control plane with separate development entry point. Identity sets owner, project service resolves a configured repository, policy validation fixes scope, admission commits intent, a single consumer records results, evidence export returns only owner-scoped snapshots. Production services add integrations, policy registry, dispatch, leases, events, signer and audit. Browser inputs cannot choose an owner, executable or provider URL.

## 4. Interface freeze

Retain /v1 and /oauth unchanged. Reserve /v2/{me,workspaces,orgs,members,projects,repositories,integrations/github,policies,provider-profiles,consents,runs,runners,agent-profiles,agent-missions,audit,usage} for OAuth users. POST /v2/runs takes project, repository, full SHA, immutable policy and profile, plus Idempotency-Key. Return 202 queued and run/attempt IDs. GET /v2/runs/{id} projects status with events, attempts, findings, evidence and receipt subresources. POST /v2/receipts/verify uses explicit trust. Target only.

Runner protocol v1 uses POST /v2/runner/{enroll,heartbeat,capabilities,leases/claim,revoke} and /v2/runner/leases/{id}/{heartbeat,events,artifacts,complete,fail}. Enrollment exchanges a single-use scoped grant for a distinct short-lived service identity. Bind signed assignment v1 to runner, attempt, policy, source, images, expiry, nonce and fence. Require current generation and increasing sequence. Reject user credentials, stale leases and cross-scope access. No /v1/runner alias.

Preview v1 lives exclusively under /v2/preview. GET health is public. Bearer required for GET state (repositories, projects, latest policies and paged run summaries), POST projects, PUT projects/{id}, POST policies (new revision), POST runs (project ID, commit, policy digest, consent and request key), GET runs/{id} (snapshot, events, findings and receipt). One attempt per accepted key. Same body replays, changed body conflicts. Pydantic request definitions drive FastAPI OpenAPI. No M1 runner endpoint enabled.

## 5. Data and migration

SQLite development state is local to the OS account. Serialize writes and enforce uniqueness on owner and request key. Preserve policy and repository snapshots across edits. Mark abandoned queued and running attempts interrupted and inconclusive. Production migration uses additive PostgreSQL tables, backfill, tenant composite keys and forced RLS under a non-owner role. Commit run, attempt and outbox together. Replay append-only events by attempt and sequence. Store immutable content-addressed blobs separately. Validate rollback and V1 projections before cutover.

## 6. Runner

Read committed regular blobs only. No checkout, repository hooks, dependency install or test execution in preview. ADR-0022 requires fresh pinned Firecracker/jailer, kernel and rootfs, default-deny egress, typed vsock and independent host teardown for strict runs. The host must quarantine on uncertainty. Retain Python host until incremental Go parity under ADR-0024.

## 7. Inference

Opt-in loopback llama.cpp receives approved category names only. One typed proposal, fixed token and time limits, zero hosted spend. Deterministic validation rejects new tasks. Future BYOK requires provider allowlist, explicit consent, redaction, metering and provenance before adapter dispatch. No fallback to cloud.

## 8. Agent contract

ADR-0023 remains Proposed. Mission v1 binds organization, project, run, attempt, repository, full commit, source digest, policy digest, registry digest, selected versioned profiles, compiled DAG digest, tool and grant digests, model artifact, idempotency key and resource/inference budgets. Supervisor schedules one ready stage at a time. Analyst inventories, planner proposes, QA executes granted checks, authorized security specialist evaluates only approved scope and evidence analyst summarizes. ToolGateway intersects registry, policy and task grants. No model may change outcomes, sign or expand grants. Preview planner has zero executable grants.

## 9. Memory and workflow

Discard transient prompts. Future project memory requires tenant, schema version, evidence reference, retention and explicit promotion. Never derive permissions from memory. Predefined workflow is admission → read → validate → record. Future compiler rejects cycles, unknown tools, unbounded retries and privilege expansion.

## 10. Dependencies

Next App Router, React, Tailwind, Lucide and Query remain the client. FastAPI and Pydantic own wire types. SQLAlchemy remains the PostgreSQL path. SQLite is local only. No new queue, runtime or orchestration framework.

## 11. Threats and evaluation

Restrict loopback host and origin, avoid credentials in URLs sent to servers, bound payloads and Git reads, reject missing policy or stale revision, and preserve uncertainty after interruption. Local signing shares the operator trust boundary. Measure invalid-plan rejection separately from deterministic pass/fail. Test missing manifests, malformed input, duplicate requests, cross-owner access, tampering and restart. Model quality requires held-out labeled cases before expansion.

## 12. Delivery order and file allowlist

1. This document and packages/workflo-schema/src/workflo_schema/preview.py freeze scope. Reject unknown fields and abbreviated SHA.
2. apps/control-plane/app/preview.py, preview_checks.py and tests/test_preview.py implement admission, checks and evidence. Verify owner, replay, restart and integrity.
3. apps/dashboard/app/{page.tsx,PreviewConsole.tsx,preview.css}, lib/preview.ts and next.config.js and the .gitignore export exclusion implement console and export. Verify lint, types, build and browser workflow.
4. scripts/{preview.py,preview-requirements.txt}, preview.ps1 and docs/pilot/WINDOWS-PREVIEW.md deliver setup, recovery and rehearsal. Verify real Windows separately.
5. Later work requires authorized PostgreSQL, GitHub installation, real KVM and independent review before production acceptance.
