# C2 decision packet — proposed M1 contracts

**DRAFT FOR OWNER AND INDEPENDENT REVIEW. NOT RATIFIED.** Task #103; frozen base
`0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3`; branch `impl/p2-c2`.
PILOT-012 authorizes reconciliation, not security implementation. ADR-0015–0020
remain Proposed. Accepted ADR-0022/0024 remain authoritative. Nothing here
authorizes BL-02, P5, donor integration, a merge, privileged host setup or M1.

This packet proposes amendments to the existing [interface draft](M1-INTERFACE-DRAFT.md).
If approved, apply the decisions to that draft and the relevant ADRs in a new
scoped change, then issue the canonical schema/OpenAPI/golden-fixture task.
Until then, conflicting drafts remain unapproved and code must not consume them.
Source identities and numbered donor excerpts are in [P2 evidence](../evidence/P2-C2/REPORT.md).

## Decisions requiring an explicit recorded answer

All rows are **PROPOSED / OWNER DECISION PENDING**. Accept, amend or reject each
row; do not infer approval from C1, a passing workflow or approval to draft.

| ID | Proposed M1 decision | Existing conflict / acceptance needed |
| --- | --- | --- |
| C2-01 | Ratify ADR-0015 with Pydantic authored contracts in `packages/workflo-schema`, exported JSON Schema and validated web mirrors; preserve legacy consumers. Go CLI and incremental runner migration remain ADR-0024. | Ratification must not revive competing runtime stacks or move/delete frozen directories. `apps/agent-cli` FREEZE; `packages/workflo-datahub` NO-TOUCH. |
| C2-02 | Ratify ADR-0016 with the constrained canonical profile and chain amendments below. | Existing prose and serializers are not automatically cross-language compatible. Require golden bytes/digests before a new signer or Go verifier trusts them. |
| C2-03 | Ratify ADR-0017 lifecycle/outcome split. For the minimal pilot, reject cancellation in CREATED/ADMITTED with `409 INVALID_STATE`; retain the four active cancellation edges. | This explicitly limits queued cancellation. If the owner needs it in M1, approve a versioned edge plus a non-provisioned teardown/receipt schema before implementation; never invent eight passed VM checks for a VM that never existed. |
| C2-04 | Ratify ADR-0018 validation-before-signing and isolated receipt signer, with the custody/API correction below. | Select the actual signer provider, operator, trust-anchor distribution and revocation policy separately before P9/C3. No ephemeral/file-dev production key or signature-only assurance. |
| C2-05 | Ratify ADR-0019 immutable twelve-component policy bundle. Admit only an approved profile/policy/runtime digest. | Policy management authority remains separate from run creation. Caller-supplied digests are compared to server approval, not treated as approval. |
| C2-06 | Ratify ADR-0020 typed scoped events/findings/evidence, with the taxonomy correction below. | Strict registry, no hidden reasoning, immutable finalized evidence, deterministic verification of product-defect claims. |
| C2-07 | One personal workspace/project for M1, with server-resolved user/project authorization. | No automatic migration of historical org ownership; no enterprise invitation/membership expansion. A supplied org/project ID conveys no authority. |
| C2-08 | Use `/v1/auth/device/code`, `/device/token`, `/token/refresh`, `/token/revoke` as the native surface with `client_id=workflo_cli`. Preserve existing `/oauth/*` compatibility until a reviewed P5 migration. | #78 uses `/oauth/*`; #96/#97 use `/v1/auth/*`. No route deletion or token-representation conversion in P2/P3. |
| C2-09 | M1 user scopes: `run_tests` for create/cancel; `read_reports` for status/logs/evidence; explicit `admin` only for enrollment/revocation. `/v2` accepts Bearer user tokens, never API keys or runner credentials. | Donor `workflo:runs:create/read` names conflict. Approve one registry and a reviewed migration; unknown scopes fail closed. Proposed access TTL 15 min, device TTL 10 min, refresh absolute TTL 30 days with rotation/reuse revocation. These are new proposals, not observed server values. |
| C2-10 | Native OS vault is mandatory for persisted credentials in M1. Vault unavailable: explicit error; no automatic plaintext fallback. | The broader CLI spec permits a disclosed restricted-file fallback; this is a proposed M1 restriction. #78 has vault support; #96/#97 currently implement an unencrypted file store. Store access tokens in memory, refresh in the vault, bound to exact origin/profile; never print either. |
| C2-11 | Run + first RunAttempt + DispatchOutbox + idempotency identity persist atomically after authorization/source/policy checks. | Donor queued-only routes deliberately produce no attempt/outbox. They cannot satisfy durable admission. Preserve the V1 path while adding a separately reviewed strict dispatcher; no `SandboxExecutor` call from strict execution. |
| C2-12 | A separate `M1RunnerAssignmentV1`, not a renamed/reinterpreted `SandboxAssignmentV2`. | Existing V2 is an agentic successor. Preserve both old assignment schemas and explicitly version the M1 adapter/signature input. |
| C2-13 | Runner-held Ed25519 request credentials over TLS, with replay prevention, per-request revocation and operation binding below. | This selects proposed Option B, not mTLS, only if owner/security review accepts it. User auth, runner identity, assignment keys and receipt keys stay distinct. |
| C2-14 | Verify repository grant, canonical GitHub repository identity and full nonzero 40-hex SHA before admission. Reverify exact acquisition before provisioning. | Do not trust client resolution alone. No source archive passes through control-plane API; source broker credentials never enter guest, logs, assignment or receipt. |
| C2-15 | Evidence stays runner-local by default; authenticated bounded export is authorized by the control plane as described below. | No unauthenticated runner download URL or guest-controlled redirect. Decide deployment connectivity and transfer credentials before P7/P9. Hosted customer source/evidence uploads are not implied. |
| C2-16 | Capability self-reports authenticate the reporting runner only. Production eligibility additionally needs reviewed host evidence for the exact configuration. | No signed-report-as-attestation claim; KVM presence or a doctor result alone never proves enforcement. A missing authorized host keeps P8/P10 blocked. |
| C2-17 | Pinned CPython 3.12 + pinned pytest guest; no dependency install or repository setup hooks during sealed execution; inference disabled. | Guest artifact versions/digests require a separate reproducible image task. A version name is not artifact verification. Real KVM and independent teardown remain mandatory. |
| C2-18 | Freeze CLI additions and result precedence below while preserving current offline preview, doctor and module/toolchain identity. | New JSON envelope applies to new commands only; do not silently rewrite existing preview/doctor JSON. Preserve Python and legacy offline verification until parity acceptance. |
| C2-19 | Adopt the proposed pilot limits below with fail-closed caps and 24-hour idempotency retention minimum. | Profile defaults do not replace host enforcement. Exact post-expiry key behavior must be documented; never replay different intent under an active key. |
| C2-20 | Release M1/M2 through verified native archives initially; public npm distribution is a separately accepted M2 channel decision. Minimum private-source authorization becomes M2 scope if the partner repository is private. | No marketing claim or package-manager promise before tested release evidence. Broader GitHub publishing/dashboard/Go runner expansion remain later increments. |

## ADR amendments to review before ratification

### ADR-0015: authority and compatibility

Keep authored Pydantic models, exported schemas and mirrors distinct. A TS mirror
or Go request struct must fail compatibility checks if it diverges from the
approved version. Preserve `/v1` routes, `RunRequest`/`RunStatus`, SourceSpecV1,
old assignments, and v1–v4 receipt/ledger verification bytes. New strict source
rules belong to SourceSpecV2; no silent narrowing of legacy validation.

### ADR-0016: exact serialization and chain identity

The current Python serializer restricts object keys to ASCII and accepts Python
integers without a cross-language range bound. The ADR describes code-unit key
ordering and a JCS subset. Proposed new hashed-contract profile: ASCII object
keys; valid Unicode string values without normalization; integers bounded to
`[-9007199254740991, 9007199254740991]`, with larger exact values encoded as
explicit decimal strings; booleans/null allowed; floats and lone surrogates
rejected; duplicate JSON keys rejected before model parsing; UTF-8, compact
sorted keys. Absent and null remain distinct; each schema defines optional-field
serialization. This proposal does not retroactively change previously signed
bytes or the existing v1 serializer.

Name the new profile/version explicitly before adopting a tighter range. The
development v2 chain is `{"v":2,"event":event,"prev_hash":digest}`, with
`event_hash` stored alongside that body; the TS storage ledger remains a different
format. Freeze the exact new chain body, genesis, final count and external
checkpoint in fixtures. Do not claim interoperability by sharing the word JCS.
Vectors must include Unicode values, null/absent, key order, integer boundaries,
duplicate keys, invalid Unicode, float rejection and altered/self-consistent tails.

### ADR-0017: lifecycle and result authority

Use the recorded twelve-stage forward lifecycle and explicit failure terminals.
Admission is a durable control-plane action, not execution. Guest frames are
observations; only validated host/control-plane events advance product state.
Keep execution status, QA verdict and trust status independent. A deterministic
pytest failure can be trustworthy execution with QA fail; QA pass cannot repair
failed teardown or invalid evidence. No new queued cancellation edge is implied
by a generic cancel endpoint. Owner decision C2-03 must be reflected in fixtures.

### ADR-0018: signer boundary and receipt custody

Completion must first submit host observations, manifest and untrusted guest
report to the trusted validator. The isolated signer accepts only a scoped,
validated signing request; an ordinary runner cannot request arbitrary payload
signing. Store the resulting DSSE envelope immutably and serve byte-identical
bytes. A runner-supplied receipt is only a candidate until trusted validation;
the interface draft's completion body must not imply worker signing authority.

Select the envelope's exact DSSE pre-authentication encoding in vectors; do not
substitute a signature over a JSON digest. Likewise existing worker assignments
verify the UTF-8 prefixed digest string while the draft says canonical bytes.
Use a versioned/domain-bound M1 signing input with golden vectors; never switch
the bytes under an old schema. Assignment and receipt keys are distinct. Public
trust anchors are exported out of band, not trusted because included in a bundle.
Final acceptance requires isolated key custody, wrong-key/tamper/cross-attempt
denials and independent offline verification. KMS/HSM/provider choice stays open
until a concrete authorized deployment/security review; this packet creates no keys.

### ADR-0019: durable admission and idempotency

Before opening the admission transaction, resolve authorized exact source and
approved immutable profile/runtime/policy. In one database transaction persist
run, fresh attempt, dispatch intent and idempotency binding. Commit all or none.
Scope keys to `(project, user principal, operation)`; fingerprint the approved
canonical request body (not a donor's ad hoc `json.dumps`). A uniqueness race
must return the winning identity for an equal fingerprint and 409 otherwise.
No committed intent may disappear at process termination or outbox restart.
One active attempt/lease/capacity reservation must be enforced transactionally.
Admission replays return original admission identity and metadata, not a new
attempt or an inferred execution state. Include revoked/unauthorized replay tests.

### ADR-0020: events, findings and evidence

The ADR calls its finding taxonomy four categories but enumerates five. Proposed
correction: explicitly five (`verified_failure`, `candidate`, `inconclusive`,
`infrastructure_failure`, `not_tested`), preserving the current enumerated set.
Freeze the actual event registry with typed payload schemas and producer authority,
not prose counts alone. Per-attempt sequence is unique; same sequence and digest
replays idempotently, a changed digest or gap fails. Reject foreign tenant/run/
attempt/sandbox artifact references and duplicate or missing manifest entries.
Label guest evidence untrusted even when transmitted by an authenticated runner.
Validation establishes the stated scope, never defect-free code or full security.

## API and runner details to include in the approved contract

User mutations require an idempotency key. Project authorization is server-side;
unauthorized object lookup returns a non-disclosing 404. Insufficient known scope
may return 403. Freeze sanitized error-envelope codes from the interface draft;
OAuth retains its protocol error responses. Do not leak exception text or echoed
credentials. Give new endpoints correlated errors without changing old V1 errors.

Enrollment is single-use, project/pool-bound, 15-minute default and one-hour
maximum. Operator authorization and audit are mandatory; store only its hash.
Public-key enrollment proves possession; never convey a private key. Enrollment
tokens should enter the runner through a protected input, not a token-bearing
command line that appears in process listings or shell history.

Proposed signed-request claims include runner/key ID, audience, method, normalized
path, body digest, issued/expiry times and unpredictable one-time `jti`. Cap
validity at 60 seconds, clock skew at 30 seconds; verify algorithm/key/audience,
request binding and replay before mutation, checking revocation each time. Owner/
security review must freeze request canonicalization and replay-store semantics.
All heartbeat/event/fail/complete requests also bind run, attempt, runner, claim
generation and lease; no identity substitution through JSON fields.

Propose heartbeat every 10 seconds and lease TTL 30 seconds. Server time owns
expiry; an expired lease never resurrects. Claims atomically reserve capacity.
Fencing rejects stale writes but cannot physically stop a partitioned VM. The
runner must stop locally before a conservatively bounded expiry; lease uncertainty
quarantines capacity and prohibits replacement execution until host teardown is
established. Test partition, restart, cancellation, revocation and stale completion.
These durations are proposals, not evidence that current runtime enforces them.

Source acquisition rechecks repository grant, full object ID and bounded snapshot
digest before any VM boot. Avoid all repository setup/script execution on the host;
define traversal/symlink/submodule/LFS treatment explicitly in the approved source
inventory. If grant/revision verification cannot complete, fail admission or source
acquisition without provisioning; do not substitute another ref or development mode.

Runner-local evidence export needs a user-authorized, short-lived, single-attempt
download grant checked by the runner, with replay/expiry/revocation behavior frozen
before implementation. The control plane returns approved endpoint metadata only.
Require TLS endpoint identity, no credential forwarding to redirects, manifest-first
bounded transfer, safe relative output paths, digest checks and partial-download
handling. A transfer grant is not a user token and conveys no execute authority.
For a runner unreachable by the client, stop and make an explicit relay/upload
decision; do not silently change data custody. The control plane keeps approved
metadata and immutable receipts, not customer source by default.

## Native CLI additions and limits

Retain current `run --dry-run --test` offline syntax preview exactly: no Git,
network, authorization or policy claim. Online ref resolution belongs to a clearly
identified submission/plan flow; show resolved full SHA before submitting. Preserve
the current numeric-loopback opt-in and doctor health behavior. Keep current Go
module casing and 1.25.5 minimum; verify official artifact provenance separately.

New commands: device login/status/logout, run submission/wait, top-level status,
cancel intent, bounded logs, evidence download, offline verification. No unavailable
command may imply success. Keep existing preview/doctor JSON stable; new-command
JSON uses the proposed versioned envelope. A future envelope migration requires
an explicit compatibility/version decision. Config contains no credentials and
does not automatically import Python tokens/config; any later migration is opt-in.

Proposed terminal result precedence: a known receipt/evidence/teardown trust
failure -> 4; otherwise verified cancellation -> 9; verified execution/infrastructure
failure -> 3; trustworthy completed QA fail/warn/inconclusive -> 1; full pass -> 0.
Pending or missing terminal evidence -> 10 (incomplete), never 0. Admission/policy
rejection -> 2; usage/config -> 5; local environment -> 6; auth -> 7; connectivity
-> 8. Submission without wait exits 0 for accepted intent only and prints its
state, not a QA/trust result. Local interrupt exits 9 while stating remote state
is unknown; it never asserts VM termination. Freeze table-driven ambiguity cases.

Proposed caps: JSON request 64 KiB; claims/completion 1 MiB; individual host/guest
frame 1 MiB; bounded output 1 MiB per stdout/stderr; default 2 vCPU, 2048 MiB,
4096 MiB scratch, 512 PIDs, 900 seconds; deny-all sealed egress. Freeze artifact
inventory/count/total-transfer bounds in the profile before export implementation.
No unbounded log follow or unchecked archive extraction. The execution profile
must prove actual enforcement/removal on authorized real KVM before M1 acceptance.

## Exact donor comparison and proposed reuse

These are read-only source assessments, not reproduced donor tests or integration
approvals. Exact source SHA-256 values and numbered excerpts are retained. A later
donor update requires a new comparison.

| PR and frozen head | Source-level assessment | Proposed disposition |
| --- | --- | --- |
| #78 `140e373d3f37f642ba6b5ff389a68a20ffc12e8d` | Current module casing/Go 1.25.5; OS vault via go-keyring; bounded HTTP/origin checks; `/oauth/*`; preserves offline preview. | Prefer as a source of transport/vault/adverse-input tests after approval; adapt only to the approved endpoint/scope contract. No wholesale merge or claimed auth acceptance. |
| #96 `566a89557e000d74cf5ded20e3aefd5cbfd34bbb` | `/v1/auth/*`; file-only unencrypted credential store; lowercase module/Go 1.23; donor namespaced scopes; queued TestRun without attempt/outbox; ad hoc request fingerprint. Concurrency fixture sets RLS false and substitutes Bearer verification. | Consider isolated authorization/idempotency test cases after approved identity model; replace queued-only admission design with approved atomic service. Do not call its concurrency suite authenticated RLS proof. |
| #97 `9667c1d56cd91bd2e9751f1ffb1087e707037d5d` | Same principal contract conflicts and lowercased module/Go 1.23; queued-only admission and unencrypted file store. GitHub currently reports non-mergeable. | Reference only until compared with selected #96/#78 pieces. Do not cherry-pick both overlapping implementations. |

Recommended later approach: preserve the current native foundation; separately
authorize an exact-file integration task drawing on #78's client safety/vault and
selected #96 authorization tests, then implement approved admission against the
existing durable machinery. This is a proposal; no donor code is integrated here.

## Ratification and downstream task issuance

Record C2-01–20 answers, reviewer findings and approved ADR/contract versions in
the repository at exact reviewed SHAs. Unanswered or amended rows remain open.
Then produce versioned OpenAPI/canonical schemas and golden fixtures under an
exact allowlist, with V1 schema/response snapshots and legacy receipt verification.
Require Python/Go/TS parity where bytes cross languages, not simulated passing
vectors generated by the same implementation on both sides.

After C2, request specific C3 authorization for P5.7 BL-02 and other security
tasks, each with frozen base, no-touch paths, negative tests and independent
review. P3 may expose these failures but cannot fix them or claim an all-green
exit while they remain. Signing, runner enforcement and real-KVM execution still
block M1; host preparation does not authorize installation or privileged execution.
