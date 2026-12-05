# M1 Interface Definitions — DRAFT for Checkpoint C2

**Task:** P2-01 (draft only) · **Base:** `6391996` · **Status:** **DRAFT — NOT APPROVED. Nothing may consume these definitions until the owner approves D-08/D-09 and ratifies ADR-0015…0020.**  
**Sources:** `docs/agent-workspace/API-CONTRACT-FREEZE-M1.md`, `CLI-PRODUCT-SPEC.md`, `MILESTONE-01-*.md`, ADR-0016/0017/0018/0020, current code (`workflo_schema.contracts.*`, `workflo_cli/exit_codes.py`, `apps/workflo-cli-go`).  
**Compatibility rule:** `/v1` routes, `RunRequest`/`RunStatus`, `SourceSpecV1`, `SandboxAssignmentV1` and receipt v1–v4 verification remain unchanged.

Items marked **[DECISION]** need an owner choice.

---

## 1. Principals

| Principal | Credential | May call | May not |
|---|---|---|---|
| User (CLI) | Workflo `/v2` audience OAuth device-flow access token (`Authorization: Bearer`) | User routes in §5, subject to §3b | Runner endpoints; act for another project |
| Runner | Registered Ed25519 key with short-lived signed request tokens (§6.1) | `/v2/runner/claims` and heartbeat and completion for its own leases | Create runs; read other runners' attempts |
| API key | Existing `X-API-Key` | `/v1/*` only | Any `/v2` route |
| Operator | Verified user with `workflo:runners:manage` and current personal-project owner authority (§3b) | Enrollment-token management (§6.0) and runner revocation (§6.2) | Authenticate as a runner or operate on another project |

Scope (organization/project) is always derived server-side from the principal. Client-supplied IDs are lookup keys, never authority. Unauthorized resource IDs return `404 RESOURCE_NOT_FOUND`.

## 2. Common conventions

- JSON request bodies use `Content-Type: application/json`. The implemented heartbeat and completion routes accept at most 64 KiB. The claim route takes an empty body.
- Every response carries `X-Correlation-Id`; clients may send `X-Request-Id`.
- Mutations that create state require `Idempotency-Key` (1–128 chars, `[A-Za-z0-9._:-]`). Fingerprint = `sha256` of the canonical JSON body (ADR-0016). Same key + same fingerprint → original response (`200`, header `Idempotent-Replay: true`); same key + different fingerprint → `409 IDEMPOTENCY_CONFLICT`. Scope: (project, principal). Retention ≥ 24 h **[DECISION]**.
- Timestamps: ISO-8601 UTC, millisecond precision, `Z` (ADR-0016).
- Digests: `sha256:<64 lowercase hex>`.
- IDs: opaque strings with prefixes `run_`, `att_`, `rnr_`, `sbx_`, `corr_`.
- Pagination (lists): `?limit=` (1–100, default 20) + opaque `cursor`; response `next_cursor`.

## 3. Error envelope and registry

```json
{"error": {"code": "INVALID_COMMIT_ID", "message": "Commit must be a full 40-character lowercase SHA-1.", "retryable": false, "correlation_id": "corr_01J…"}}
```

Messages are fixed server strings: no exception text, secrets, tokens, URLs with credentials or guest-controlled content.

| Code | HTTP | Retryable | Meaning |
|---|---|---|---|
| `UNAUTHENTICATED` | 401 | no | Missing, invalid, expired, revoked or wrong-kind credential |
| `FORBIDDEN` | 403 | no | Authenticated but lacks the route scope or required operator authority. This check precedes resource lookup. |
| `RESOURCE_NOT_FOUND` | 404 | no | Absent or not visible to principal |
| `INVALID_REQUEST` | 400 | no | Schema/validation failure |
| `INVALID_COMMIT_ID` | 400 | no | Not a full 40-hex SHA-1 |
| `SCHEMA_VERSION_UNSUPPORTED` | 400 | no | Unknown `schema_version` |
| `PAYLOAD_TOO_LARGE` | 413 | no | Body exceeds limit |
| `IDEMPOTENCY_KEY_REQUIRED` | 428 | no | Missing header on a mutation |
| `IDEMPOTENCY_CONFLICT` | 409 | no | Key reused with different body |
| `INVALID_STATE` | 409 | no | Transition not allowed (e.g. cancel completed run) |
| `QUOTA_EXCEEDED` | 429 | yes | Project quota |
| `RATE_LIMITED` | 429 | yes | `Retry-After` set |
| `SERVICE_UNAVAILABLE` | 503 | yes | The required M1 service for an authorized operation is unavailable |
| `REPOSITORY_ACCESS_DENIED` | 403 | no | Repository not authorized for project |
| `PROFILE_NOT_APPROVED` | 422 | no | Unknown/unapproved profile version |
| `POLICY_REJECTED` | 422 | no | Policy bundle invalid or not approved |
| `IMAGE_DIGEST_NOT_APPROVED` | 422 | no | Guest/runtime digest not on allowlist |
| `RUNNER_INELIGIBLE` | 422 | yes | No eligible strict runner for profile |
| `NO_CAPACITY` | 503 | yes | Eligible runners exist but no capacity (run stays queued only if `queue_if_busy`) |
| `RUNNER_REVOKED` | 403 | no | Runner credential revoked |
| `ENROLLMENT_TOKEN_INVALID` | 401 | no | Expired/used/unknown enrollment token |
| `LEASE_EXPIRED` | 409 | no | Lease no longer valid |
| `STALE_ATTEMPT` | 409 | no | Attempt superseded/terminal |
| `FENCING_TOKEN_INVALID` | 409 | no | Generation mismatch |
| `SEQUENCE_INVALID` | 409 | no | Heartbeat/event sequence gap or replay |
| `EVIDENCE_INVALID` | 422 | no | Manifest/scope/digest validation failed |
| `RECEIPT_INVALID` | 422 | no | Receipt envelope/signature/binding invalid |
| `TEARDOWN_NOT_VERIFIED` | 422 | no | Completion lacks a complete host teardown record |
| `INTERNAL_ERROR` | 500 | yes | Unexpected; correlation ID only |

## 3a. Authentication endpoints (reuse, no new auth surface in M1)

**D-AUTH-1 / C2-08 (owner decision, 4 December 2026):** M1 retains the existing `/oauth/*` device flow and the native client ID `workflo_cli`. Existing V1 authentication routes remain available for their current consumers. `/v2` uses bearer authorization on its resource routes.

The OAuth POST requests use `application/x-www-form-urlencoded`.

| Step | Existing endpoint and form fields | Native CLI behavior |
|---|---|---|
| Request device code | `POST /oauth/device/authorize` with `client_id` and space-separated `scope` → `device_code`, `user_code`, `verification_uri`, `verification_uri_complete`, `expires_in`, `interval` | `workflo auth login` requests the code and displays the user code and same-origin verification URL. |
| User approval | `GET`/`POST /device` on the control plane. The user signs in via `/login` and approves `user_code`. | Open the browser or print the URL with `--no-browser`. The CLI never collects the user's password. |
| Poll for token | `POST /oauth/token` with `grant_type=urn:ietf:params:oauth:grant-type:device_code`, `device_code`, and `client_id` → `access_token`, `token_type`, `expires_in`, `refresh_token`, `scope` | Poll at the server-provided interval while authorization is pending. Back off on `slow_down` if returned. Terminal OAuth errors stop polling. The current server deletes a denied device code, so a later poll returns `invalid_grant`. |
| Refresh | `POST /oauth/token` with `grant_type=refresh_token`, `refresh_token`, and `client_id` → the same token fields, including a rotated refresh token | The native refresh helper stores the replacement in the OS credential vault. Automatic refresh on `/v2` requests is future integration. |
| Revoke | `POST /oauth/revoke` with `token`, `token_type_hint=refresh_token`, and `client_id` → `200` | `workflo auth logout` attempts revocation and removes the local credential even if the server cannot confirm revocation. |

The Go client currently requests `openid`, `profile`, `offline_access`, `workflo:runs:create`, `workflo:runs:read`, `workflo:receipts:read`, and `workflo:projects:read`. It persists refresh credentials only in the OS credential vault. If the vault cannot save a new login, the client attempts revocation and returns an error. `workflo auth status` checks local credential presence without contacting the server. Future `GET /v2/me` (§5.1) checks server-side identity.

§3b defines authorization for the new `/v2` resource routes. Existing token lookup and reuse findings (SEC-01, SEC-03) remain P5 work. Any review of overlapping legacy routes (SEC-02) must preserve the selected `/oauth/*` native surface.

## 3b. D-AUTH-2 — M1 user and operator authorization

**Decision for the M1 contract, 4 December 2026.** The table lists all user and operator routes specified for this slice. Required scopes on the same row are conjunctive. The normal CLI login retains its current scopes. It can use `workflo:runs:create` to submit or cancel a run in its own personal project. Reading a receipt requires `workflo:receipts:read`. Reading evidence requires both run and receipt read authority because it exposes the artifacts separately from the signed receipt.

| Method and route | Required scope(s) | Project or resource binding |
|---|---|---|
| `GET /v2/me` | `workflo:projects:read` | Return the authenticated subject and its current personal project. |
| `GET /v2/projects` | `workflo:projects:read` | List only the bound personal project. |
| `POST /v2/runs` | `workflo:runs:create` | Body project must match. Runner or pool selectors must belong to that project. |
| `GET /v2/runs/{run_id}` | `workflo:runs:read` | Lookup by server-bound project and run ID. |
| `POST /v2/runs/{run_id}/cancel` | `workflo:runs:create` | Apply cancellation and idempotency checks to the scoped run. |
| `GET /v2/runs/{run_id}/receipt` | `workflo:receipts:read` | Resolve the receipt through the scoped run. |
| `GET /v2/runs/{run_id}/evidence` | `workflo:runs:read`, `workflo:receipts:read` | Resolve evidence through the scoped run and attempt before issuing any download URL. |
| `POST /v2/runner-enrollments` | `workflo:runners:manage` + owner | Body project and any pool selector must belong to the current personal project. |
| `GET /v2/runner-enrollments` | `workflo:runners:manage` + owner | Query enrollment metadata only in the bound project. |
| `DELETE /v2/runner-enrollments/{id}` | `workflo:runners:manage` + owner | Lookup by bound project and enrollment ID. |
| `POST /v2/runners/{id}/revoke` | `workflo:runners:manage` + owner | Lookup by bound project and runner ID. |

**User access token.** Accept `Authorization: Bearer <access_token>` exclusively. A token must have a valid signature from the control plane, issuer `cortex-control-plane`, audience `workflo-v2`, client `workflo_cli`, an expiry, and a unique token ID (`jti`). Only a completed native `/oauth/*` device authorization, or refresh within that device session, may issue this audience. Bind the token ID and token digest to an active persisted session. Its subject, client, organization and project must match the signed claims and the current user-to-personal-project binding. Resolve effective scopes from the intersection of the signed and stored scopes. Require fresh device login for sessions issued before this audience and binding exist. API-key headers, browser login tokens, refresh tokens, runner credentials and enrollment tokens cannot authenticate a user route.

**Operator authorization.** The device-consent screen shows the actual requested scopes and the bound personal project. The server grants `workflo:runners:manage` only when the current owner explicitly approves that grant. The standard login and requests with omitted scopes exclude this scope. Verify the current owner binding on every operator call using the server's user, project and organization records. A scope on its own, a caller-supplied role, and the V1 `admin` API-key scope confer no operator authority. Shared projects and delegated operators require a later membership contract.

**Token lifetime and revocation.** A `/v2` access token expires 15 minutes after issuance. Reject it at the earlier of the signed expiry and stored access expiry. A native device session has an absolute refresh deadline of 30 days from its first grant. Refresh rotates the credential atomically, preserves the session identity and deadline, and can retain or reduce scopes. Rotation retires the old access and refresh pair. Reuse of a rotated refresh credential invalidates the session family. Serialize refresh per saved CLI session. After an authentication `401`, the CLI can refresh once and retry the same request with its original idempotency key. A `403` or `404` ends the request, and a definitive refresh rejection requires a new login. Logout, user or project invalidation, and session revocation take effect on the next authorization check. Check persisted state per request so a still-signed token cannot survive revocation. Existing V1 token behavior follows its compatibility contract.

**Isolation and errors.** Authenticate first (`401 UNAUTHENTICATED`), then check route scope and operator authority (`403 FORBIDDEN`). That denial is the same for existing and missing IDs. Next, scope lookups and mutations to the authenticated project. Absent or foreign project, run, runner, enrollment, receipt and evidence identifiers return the same `404 RESOURCE_NOT_FOUND` response. Perform these checks before idempotency lookup or issuing artifact access. Bind PostgreSQL transaction-local RLS context from verified server state before tenant reads or writes, including on each new transaction. Keep the database query explicitly project-scoped and use a non-owner runtime role without RLS bypass. Bind any later tool or MCP invocation to the same user, project, scope and audit rules. Keep credentials in the authenticated transport and keep them out of tool arguments, outputs and audit events.

[Authorization acceptance cases](D-AUTH-2-ACCEPTANCE.md) cover the route matrix and negative cases. Runner credential selection remains in §6.1.

## 4. Source identity — `SourceSpecV2` (new; V1 unchanged)

| Field | Type | Rule |
|---|---|---|
| `provider` | `"github"` | Only value accepted for M1 |
| `repository` | string | Canonical `owner/name`, `^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$` |
| `clone_url` | string | `https://github.com/<owner>/<name>(.git)?`; no userinfo, query, fragment |
| `requested_ref` | string? | Convenience label (branch/tag) recorded for display only |
| `object_format` | `"sha1"` | Reserved for future `sha256` |
| `commit` | string | `^[0-9a-f]{40}$`; all-zero rejected |
| `snapshot_digest` | digest? | Set by runner after acquisition; never by client |

## 5. User API (`/v2`)

### 5.1 `GET /v2/me`
→ `200 {"user_id","display_name","project":{"project_id","name"},"scopes":[…],"token_expires_at"}`. M1 supports one personal workspace/project (D-12).

### 5.2 `GET /v2/projects`
→ `200 {"items":[{"project_id","name","role":"owner"}],"next_cursor":null}` for the bound personal project. The role is derived from server state.

### 5.3 `POST /v2/runs` (Idempotency-Key required)

Request:

```json
{
  "schema_version": "2",
  "project_id": "prj_…",
  "source": {"provider": "github", "repository": "owner/repo", "clone_url": "https://github.com/owner/repo", "requested_ref": "main", "object_format": "sha1", "commit": "<40 hex>"},
  "profile": {"id": "python-pytest", "version": "1.0.0"},
  "policy": {"id": "pilot-default", "digest": "sha256:…"},
  "runner_selector": {"runner_id": "rnr_…"},
  "resources": {"vcpu": 2, "memory_mib": 2048, "disk_mib": 4096, "timeout_seconds": 900},
  "inference": {"mode": "disabled"},
  "queue_if_busy": true
}
```

Rules: `project_id` must equal the principal's project (else 404). `runner_selector` is exactly one of `runner_id` or `pool_id`. Resources must be within policy maxima. `inference.mode` must be `disabled` for M1. Server re-validates repository authorization and commit existence before admission **[DECISION: does the server resolve/verify the commit via GitHub in M1, or trust the client-resolved SHA and let the runner fail with REPOSITORY_ACCESS_DENIED/INVALID_COMMIT_ID at acquisition?]**.

Response `201` (or `200` on idempotent replay):

```json
{
  "run_id": "run_…", "attempt_id": "att_…", "project_id": "prj_…",
  "state": "ADMITTED",
  "source": {"repository": "owner/repo", "commit": "<40 hex>"},
  "profile": {"id": "python-pytest", "version": "1.0.0", "image_digest": "sha256:…"},
  "policy_digest": "sha256:…",
  "idempotency_key_digest": "sha256:…",
  "created_at": "2026-12-01T10:00:00.000Z",
  "correlation_id": "corr_…"
}
```

Never returns `EXECUTING`/running at admission.

The admission implementation requires a trusted strict authority to bind repository access and commit existence, the approved profile and its pinned image, the immutable policy bundle, and a fresh eligible runner in the requested project. The provider also checks capacity and quota before approval. The control plane enforces the approved resource limits, deny-all networking and disabled inference, then commits the run, initial attempt, strict dispatch intent and audit event together. A replay returns the original admission identifiers and current correlation ID. An unavailable authority or unverified strict PostgreSQL store returns `503` before creating any records.

Strict dispatch intents are stored separately from the V1 compatibility outbox under forced project RLS. The opt-in authority resolves the project allowlist and pinned policy from operator-controlled configuration, verifies the exact GitHub SHA, and checks capacity and fresh signed runner presence. The claim service rechecks the current configuration when it consumes an intent. Host eligibility evidence remains an operator registration input. The runner's signed poll establishes liveness for its registered key.

### 5.4 `GET /v2/runs/{run_id}`

```json
{
  "run_id": "run_…", "state": "EXECUTING", "cancel_requested": false,
  "attempts": [{"attempt_id": "att_…", "number": 1, "state": "EXECUTING", "runner_id": "rnr_…", "sandbox_id": "sbx_…", "started_at": "…"}],
  "outcome": null,
  "source": {…}, "policy_digest": "sha256:…",
  "receipt_available": false,
  "updated_at": "…"
}
```

`state` uses the ADR-0017 lifecycle (§8). `outcome` (when terminal) is `RunOutcomeV1`: `execution_status`, `cancelled`, `qa_verdict`, `trust_status`, `evidence_validation`, `teardown_verification`, `receipt_status`, plus derived `is_clean_success` and `is_full_pass`.

### 5.5 `POST /v2/runs/{run_id}/cancel` (Idempotency-Key required)
→ `202 {"run_id","state","cancel_requested":true}`. Cancellation is an intent; the response never claims the VM stopped. Terminal runs → `409 INVALID_STATE`. Pre-provisioning cancellation edge **[DECISION D-04]**.

### 5.6 `GET /v2/runs/{run_id}/receipt`
→ `200` raw stored DSSE envelope bytes (`application/vnd.workflo.receipt.v5+json`), byte-identical to what was signed; `404` until available.

The pilot read path accepts externally published receipts from a read-only directory. Configure `M1_RECEIPT_PUBLICATION_DIR` and `M1_RECEIPT_PUBLIC_KEY_PATH` with absolute paths and mount the publisher's Ed25519 public PEM separately. The publisher writes a raw envelope to `<run_id>.json` atomically after independent verification. The API verifies the signature and scopes it to the run, attempt, sandbox, source, policy, and runtime. Development, assignment, and registered runner keys cannot authorize publication. Invalid publications return `503` from the receipt route and remain unavailable in status. The API does not possess the receipt private key or issue receipts from worker reports.

For bundled publication, set `M1_EVIDENCE_OBSERVER_KEY_PATH` to the separate Ed25519 public PEM that verifies the KVM observations. The control plane rechecks the observation, compares the worker evidence with the PostgreSQL completion record, and re-derives the receipt payload before serving it. Receipt and evidence are read through the same project boundary.

### 5.7 `GET /v2/runs/{run_id}/evidence`
The implemented read path returns `404` until the latest attempt records a completion. It then returns `200` with `run_id`, the guest `manifest_digest` and `worker_bundle_digest` when present, and a `worker_observation` with attempt, timestamp, QA, and teardown check results. Free-form diagnostics are excluded. `/v2/runs/{run_id}/evidence/worker-bundle` exports canonical worker metadata for authorized recovery. `/v2/runs/{run_id}/evidence/bundle` returns the published, receipt-bound metadata bundle. Both routes require run and receipt read scopes. The downloadable bundle contains the typed guest report, output digests and sizes, and the independently signed KVM observation. Raw stdout and JUnit bytes are outside this metadata protocol.

## 6. Runner protocol V1 (`/v2`)

### 6.0 Operator issues an enrollment token

| Endpoint | Principal | Request | Response |
|---|---|---|---|
| `POST /v2/runner-enrollments` (Idempotency-Key required) | Operator (§3b) | `{"project_id","pool_id"?,"label","expires_in_seconds"(300–3600, default 900),"max_uses":1}` | `201 {"enrollment_id","enrollment_token","expires_at","project_id","pool_id"}` — token returned **once**, stored server-side only as a hash |
| `GET /v2/runner-enrollments` | Operator | — | List metadata (no token values): id, label, created_by, expires_at, used_at, revoked_at |
| `DELETE /v2/runner-enrollments/{id}` | Operator | — | `204`; revokes an unused token |

CLI: `workflo runner enrollment create --project ID [--pool ID] [--ttl 15m]` prints the token once and the command to run on the runner host (`workflo-runner enroll --token …` or the Python runner equivalent in M1). Tokens are single-use, short-lived, bound to project/pool, never logged, and every issue/use/revoke is an audit event.

### 6.1 Runner authentication (D-RA — Ed25519 for the configured pilot)

| | Option A: mTLS client certificate | Option B: Ed25519 key + signed request tokens |
|---|---|---|
| Enrollment output | Control plane (internal CA) signs a CSR → short-lived client cert (e.g. 24 h) + renewal endpoint | Control plane records runner public key; runner signs short-lived (≤5 min) JWS tokens (`sub=runner_id`, `aud`, `iat`, `exp`, `jti`) per request |
| Transport | TLS client auth at the reverse proxy / app | Ordinary TLS + `Authorization: Runner <jws>` |
| Revocation | Short cert lifetime + server-side deny list | Server-side key revocation checked on every request; `jti` replay cache |
| Operational cost | Needs CA, cert rotation, proxy config | No CA; simpler self-hosting; replay protection is app-level |
| Key custody | Private key on runner host, never sent | Same |

The configured pilot uses option B. Runner public keys, projects, pools, approved image digests, resource limits and eligibility deadlines come from the operator's trust manifest. Removing a runner or rotating its key takes effect on the next request. Keep each runner identity and key bound to its original project. The enrollment and operator API remain separate work.

For `POST /v2/runner/claims`, send `Authorization: Runner <compact JWS>` with `alg=EdDSA`, `typ=workflo-runner+jwt`, and claims `sub` (runner ID), `aud=workflo-m1-claims`, integer `iat` and `exp`, a fresh `jti`, `method=POST`, and `path=/v2/runner/claims`. Use HTTPS and an empty request body and query string. Sign with the registered runner key and set expiry at most five minutes after issuance. The database consumes the nonce once. A valid `204` poll establishes presence for 60 seconds. Keep polling while idle to remain eligible for admission.

Heartbeat and completion use the same signed header with the exact attempt route as `path` and an additional `body_digest` claim. Compute `body_digest` as `sha256:` followed by the lowercase hex SHA-256 of the exact JSON request bytes. Send `Content-Type: application/json` and omit the query string. The server checks runner registration and project scope before looking up the lease. Sequence numbers start at 1 and increase by exactly 1 across heartbeat and completion. An expired lease or incorrect fencing token returns `409 LEASE_EXPIRED`. An out-of-order sequence returns `409 SEQUENCE_INVALID`. A missing attempt or a lease belonging to a different runner or project returns `404 RESOURCE_NOT_FOUND`.

| Endpoint | Purpose | Key rules |
|---|---|---|
| `POST /v2/runners/enroll` | Exchange one-time token for runner identity | Token single-use, ≤ 1 h expiry, bound to project/pool; body carries runner public key + capability report; returns `runner_id` and credential metadata |
| `GET /v2/runners/me` | Identity, pool, eligibility, revocation/drain state | Runner principal only |
| `POST /v2/runners/me/capabilities` | Update capability/capacity report | Fields below |
| `POST /v2/runner/claims` | Claim one eligible attempt | Implemented as a non-blocking poll. Returns `204` if none. One exclusive unresolved lease per runner. |
| `POST /v2/attempts/{id}/heartbeat` | Confirm and renew lease | Implemented. Requires `fencing_token` and `sequence`. Returns `200` with `fencing_token`, `lease_expires_at`, and `cancel_requested`. The first heartbeat transitions `ADMITTED` to `PROVISIONING`. |
| `POST /v2/attempts/{id}/events` | Append typed lifecycle/evidence metadata events | `RunEventV1` (ADR-0020), per-attempt monotonic `sequence_number`; duplicate (same seq + digest) idempotent; gap/replay → `SEQUENCE_INVALID` |
| `POST /v2/attempts/{id}/complete` | Record the worker's completion report | Implemented. Requires the lease holder, an earlier heartbeat, `fencing_token`, `sequence`, and `result`. Returns `200` with `attempt_id` and `completion_status: "recorded"`. |
| `POST /v2/attempts/{id}/fail` | Classified infrastructure failure | Current lease holder; retryable classes create a NEW attempt after fencing |
| `POST /v2/runners/me/drain` | Stop new claims | Idempotent |
| `POST /v2/runners/{id}/revoke` | Operator revokes runner | Immediate denial of claims/heartbeats/completions |

**Capability report:** `os`, `arch`, `kernel`, `kvm: {present, rw}`, `firecracker: {version, sha256}`, `jailer: {version, sha256}`, `guest_images: [digest]`, `cgroup_v2`, `nftables`, `vsock`, `capacity: {vcpu, memory_mib, disk_mib, slots}`, `runner_version`, `protocol_versions`, `strict_eligible` (derived server-side, never trusted from runner alone **[DECISION: which capability claims require attestation vs self-report in M1]**).

**Claim response:** `assignment` (signed, immutable), `lease`, and `signature`. The implemented `m1-claim-v1` assignment binds the run, attempt, sandbox, project, runner, pinned source, profile and image, frozen policy bundle, resource ceilings, issue time and lease. The detached Ed25519 signature covers `workflo-m1-runner-assignment-v1` followed by a NUL byte and the canonical JSON assignment. The key ID is the `sha256:` digest of the raw Ed25519 public key. The worker verifies against explicitly configured assignment public keys, checks that the two lease copies agree, and confirms the lease via heartbeat before provisioning. The Firecracker adapter binds the verified claim to local kernel and rootfs pins and passes a point-of-use verifier to the host manager. `PinnedRepositoryAdapter` selects the source mirror using the signed project and repository (§7). The following draft illustrates a possible expanded wire format:

```json
{
  "assignment": {
    "assignment_version": "1",
    "run_id": "run_…", "attempt_id": "att_…", "sandbox_id": "sbx_…", "project_id": "prj_…",
    "source": {SourceSpecV2 without snapshot_digest},
    "profile": {"id": "python-pytest", "version": "1.0.0", "argv": ["python", "-m", "pytest", "-q", "--junitxml=/workflo/out/report.xml"], "workdir": "/workflo/src", "env_allowlist": ["PYTHONHASHSEED"]},
    "guest": {"kernel_digest": "sha256:…", "rootfs_digest": "sha256:…", "runtime_image_digest": "sha256:…"},
    "policy_digest": "sha256:…",
    "resources": {"vcpu": 2, "memory_mib": 2048, "disk_mib": 4096, "pids_max": 512, "timeout_seconds": 900, "output_bytes_max": 1048576},
    "network": {"egress": "deny_all"},
    "capabilities": [],
    "nonce": "base64url(32 bytes)", "issued_at": "…", "expires_at": "…"
  },
  "assignment_signature": {"keyid": "…", "alg": "ed25519", "sig": "base64"},
  "lease": {"fencing_token": 7, "lease_expires_at": "…", "heartbeat_interval_seconds": 10}
}
```

Assignment canonicalization per ADR-0016; signature over canonical bytes with the **assignment key** (distinct from the receipt key). Relationship to existing `SandboxAssignmentV1` **[DECISION: extend V1 compatibly vs new V2 model]**.

**Worker completion report:** `result.status` is `reported`, `blocked`, or `execution_failed`. A `reported` result carries a QA verdict, an evidence digest and an eight-check teardown report attributed to the host worker. The API stores the report immutably and exposes `worker_completion_status: "recorded"` through the project-scoped run status. An identical completion can be retried with a fresh request nonce and the same sequence. Conflicting completion data and later heartbeats return `409 INVALID_STATE`. Completion or lease expiry keeps the runner slot fenced until safe recovery is available. Independent lifecycle finalization, evidence and teardown verification, and DSSE receipt issuance remain pending.

## 7. Host ↔ guest protocol

The worker retains the existing message types and framed transport. For M1, `RUN_CAPABILITY_DELIVERED` adds an optional `pinned_source` object with `format`, `commit`, `artifact_digest`, `artifact_bytes`, `profile`, and `version`. The capability digest covers these fields. The host stages a Git pack from an operator-provisioned, project-scoped bare mirror and attaches it as the third, read-only virtio drive. The current format `git-pack-sha1-v1` contains the pinned commit and current tree only. The guest verifies the drive mode, SHA-256 and Git object integrity, resolves the pinned commit, and materializes regular blobs without checkout filters or credentials. The adapter caps expanded source at 32 MiB and 4,096 tree entries and rejects links, submodules, LFS pointers and selected credential paths.

The guest image provisions `/dev/vdc`, Git, pinned Python and pytest, and a writable supervisor workspace. The `python-pytest` version `1.0.0` profile launches pytest with isolated Python imports, disables plugin autoload, drops to a dedicated unprivileged UID/GID, and enforces the capability deadline and a 1 MiB combined stdout/stderr and JUnit limit. The existing evidence message carries the source binding, exit status, and output digests and sizes. The host checks these bindings before submitting a worker completion report. Independent evidence and teardown verification still govern trust and receipt issuance.

## 8. Lifecycle (ADR-0017, pending ratification)

`CREATED → ADMITTED → PROVISIONING → SOURCE_ACQUISITION → PREPARING → EXECUTING → EVALUATING → COLLECTING_EVIDENCE → TEARDOWN → VERIFYING_TEARDOWN → SIGNING → COMPLETED`; terminals `REJECTED`, `INFRASTRUCTURE_FAILED`, `EXECUTION_FAILED`, `TEARDOWN_FAILED`, `ATTESTATION_FAILED`; `CANCEL_REQUESTED` from the four active states → `TEARDOWN`. Authorities: admission (control plane), orchestrator (control plane from runner-reported, validated events), user (cancel request). Guest messages never drive transitions.

## 9. Pilot profile and policy

| Item | Draft value |
|---|---|
| Profile | `python-pytest@1.0.0` |
| Interpreter | CPython 3.12.x pinned in rootfs (digest recorded) **[DECISION 3.11 vs 3.12]** |
| Dependencies | M1: none installed in sealed stage; fixture repo uses stdlib + pytest preinstalled in image. Dependency preparation stage deferred |
| argv | `["python","-m","pytest","-q","-p","no:cacheprovider","--junitxml=/workflo/out/report.xml"]` |
| Env | Empty except `PYTHONHASHSEED=0`, `PYTHONDONTWRITEBYTECODE=1` |
| Limits | 2 vCPU, 2048 MiB, 4096 MiB disk, 512 PIDs, 900 s, 1 MiB stdout+stderr each |
| Exit mapping | pytest 0 → QA `pass`; 1 → `fail`; 5 (no tests) → `inconclusive`; 2/3/4 or timeout → `inconclusive` with execution `completed`; guest crash → `execution_failed` |
| Network | `deny_all` |
| Policy bundle | `pilot-default`, 12 ADR-0019 components with digests; produced in P2 after ratification |

## 10. Native CLI contract (D-09)

### 10.1 Commands (M1)

| Command | Purpose | Network |
|---|---|---|
| `workflo --help` / `--version` | Help; version, commit, platform, protocol versions | none |
| `workflo doctor [--control-plane URL] [--runner]` | Client readiness; optional health probe; runner eligibility report | optional |
| `workflo auth login [--no-browser]` / `status` / `logout` | Device flow, local credential status, and revocation plus local removal | login/logout only |
| `workflo run --repo URL --ref REF --profile ID@VER (--runner ID \| --pool ID) --test [--wait] [--output-dir DIR] [--dry-run] [--json] [--yes]` | Resolve full SHA, show plan, submit with idempotency key | yes (except `--dry-run`) |
| `workflo status RUN_ID [--json] [--watch]` | Run + attempts + three outcomes | yes |
| `workflo cancel RUN_ID` | Cancel intent | yes |
| `workflo logs RUN_ID [--follow]` | Bounded sanitized events | yes |
| `workflo evidence download RUN_ID --output-dir DIR` | Receipt + evidence | yes |
| `workflo verify --offline --receipt FILE --evidence DIR --trust-key FILE [--json]` | Offline verification; v5 + v1–v4 | **never** |

Existing Go behaviour (`run --dry-run --test` offline preview, `doctor --control-plane`, `--allow-insecure-loopback`) is preserved.

### 10.2 Exit codes

The native pilot implements live `run` with `--test`, `--policy-id`, `--policy-digest`, exactly one of `--runner-id` or `--pool-id`, and an explicit `--idempotency-key`. It resolves the authenticated project through `/v2/me` and supports optional `--vcpu`, `--memory-mib`, `--disk-mib`, and `--timeout-seconds`. Run submission returns admission information. `status <run-id> [--json]` reports the latest attempt and verified outcome when a receipt is published. `evidence <run-id> --json` reads the observation metadata. `evidence <run-id> --output <file>` and `receipt <run-id> --output <file>` save original bytes to new files. `verify --offline --receipt <file> --trust-key <PEM> --evidence <file> --observer-key <PEM>` verifies the receipt, embedded evidence, and independent observation. `--signature-only` remains available for v5 receipts without a bundle. Verified QA findings exit `1`; evidence or signature failure exits `4`. An OS lock serializes live credentials from refresh through the request, as rotation retires the previous access token.

Proposal: keep the Python CLI's established numbering (`workflo_cli/exit_codes.py`) for compatibility and add codes above 6.

The current Go `auth` commands return `6` for authentication errors. The table below is a proposal for the broader M1 CLI. C2 must resolve that numbering with the existing Go and Python behaviors before adopting it.

| Code | Name | When |
|---|---|---|
| 0 | `OK` | Command succeeded; for `run --wait`/`verify`: clean success **and** QA pass |
| 1 | `QA_FINDINGS` | Execution completed and trust verified, QA `fail`/`warn`/`inconclusive` |
| 2 | `POLICY_REJECTED` | Admission/policy/profile/image rejection |
| 3 | `EXECUTION_FAILED` | `execution_failed` / `infrastructure_failed` outcome |
| 4 | `TRUST_FAILED` | Trust not `verified_clean`, teardown/attestation failure, or offline verification failure — **overrides any QA pass** |
| 5 | `USAGE_OR_CONFIG_ERROR` | Bad flags, config, unsupported command |
| 6 | `INFRASTRUCTURE_ERROR` | Local environment cannot satisfy the request (e.g. doctor ineligible) |
| 7 | `AUTH_ERROR` | Not logged in, token expired/revoked, forbidden |
| 8 | `CONNECTIVITY_ERROR` | Control plane unreachable, TLS failure, timeout |
| 9 | `CANCELLED` | Run ended cancelled (after verified teardown) or user interrupt |
| 10 | `INCOMPLETE` | `--wait` timed out or state unknown |

**[DECISION]** confirm reuse of 0–6 semantics; note Python `EXIT_VERIFIED_WITH_FINDINGS=1` maps to `QA_FINDINGS`.

### 10.3 JSON output

`--json` writes exactly one JSON object to stdout, schema `workflo.cli.<command>.v1`, with `schema`, `ok`, `exit_code`, `data`, `error` (`{code,message}` using §3 codes or CLI codes `CLI_USAGE`, `CLI_CONFIG`, `CLI_AUTH`, `CLI_CONNECTIVITY`). Human output goes to stdout; diagnostics to stderr; tokens never printed.

### 10.4 Configuration

`~/.config/workflo/config.json` (OS-appropriate path), `{"schema_version":1,"control_plane":"https://…","default_project":null,"default_runner":null}`; unknown fields rejected; credentials only in OS credential store (disclosed 0600 file fallback). Relationship to Python CLI `workflo.yaml` / `~/.workflo/config.yaml` **[DECISION: migrate or keep separate]**.

## 11. Golden fixtures to produce after approval (P2.11)

- Requests/responses for every endpoint above, including each error code.
- Idempotent replay and conflict pairs.
- Assignment + signature vectors (test key).
- Receipts: legacy v1–v4 samples (existing) and v5 valid/tampered/wrong-key/incomplete-teardown.
- CLI transcripts (human and JSON) for each command and exit code.

## 12. Decisions requested at C2

1. Runner credential mechanism D-RA (§6.1 Option A mTLS vs Option B signed request tokens).
1a. D-AUTH-1 / C2-08 and D-AUTH-2 are recorded in §3a–§3b. Implementation and acceptance remain tracked separately.
1b. Enrollment-token issuance contract (§6.0): TTL bounds, single-use, operator scope.
2. Server-side commit verification in M1.
3. Evidence location (runner-local vs uploaded).
4. Pre-provisioning cancellation edge (D-04).
5. Assignment model: extend V1 vs new V2.
6. Capability attestation vs self-report in M1.
7. Python 3.11 vs 3.12 in pilot guest.
8. CLI exit-code table (§10.2) and config relationship to the Python CLI.
9. Limits: body sizes, idempotency retention, default resources.
10. Ratification of ADR-0015…0020 (prerequisite).
