# Deployment Assurance execution status

## M1 qualification update

The independent image QA producer, evidence API, signer revalidation and console
readback are implemented. On local PostgreSQL 16.16, both formerly skipped
security cases passed with a non-owner role and forced RLS. The Next.js
production build passed. Headless Edge rendered the action, QA and receipt
responses exported by that database integration test and distinguished receipt
unavailability from reconciliation. The browser test replayed the responses
through mocked transport. See [qualification evidence](M1_QUALIFICATION.md).

Hosted CI subsequently confirmed both PostgreSQL security cases and the
forced-RLS regression on `ab4cbcc247e043626ffeece2fe24ea501688e738`.
The [hosted run](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48117129102)
passed all 202 control-plane tests without skips. The remaining operational gate
is a real image QA run and disposable Kubernetes rollout with managed signing
custody. The historical implementation report below retains the earlier status.

## Deployment action M1 implementation

The fresh, narrow deployment contract is implemented and wired through
enrollment, signed admission, PostgreSQL persistence, leased execution, a
restricted Kubernetes adapter, signed independent observations, deterministic
reconciliation, a DSSE signing and offline verification path, and console
readback. The previous 60-test report remains historical. See the
[M1 implementation map](M1_IMPLEMENTATION_MAP.md),
[acceptance matrix](M1_ACCEPTANCE_MATRIX.md), and [demonstration runbook](M1_DEMO_RUNBOOK.md).

Live PostgreSQL, Kubernetes, signing custody and browser workflow qualification
remain open. Required QA fails closed pending an authenticated producer with
source-to-image provenance. Live observer heartbeat qualification, persisted browser
session and streaming history are still open. The history below describes the
earlier baseline and the evidence available at that time.

Updated: 8 December 2026, Asia/Calcutta. Source: `impl/m1-verified-evidence` at `d0e1d39385ea86370a53c0d61f18d2ff052c57b0`. Starting checkout was clean; existing source files were preserved. No production code or security semantics changed. Changes consist of repository-backed architecture/integration documentation, reproducible verification tools/evidence and eight synthetic M1 signer regression tests.

## Contract stabilization — BLOCKED

The supplied request describes an assurance module, circular-import change and a 57/60 test result. Neither `org-workflo` nor `source` contains `packages/workflo-schema/src/workflo_schema/contracts/assurance.py` or `test_assurance_contracts.py`. The available `contracts/__init__.py` exports existing v1/agentic contracts, without assurance exports. Available Git history in `org-workflo` has no entry for the requested assurance path. There is consequently no verified candidate/parent pair for baseline reproduction.

Requested the candidate branch/SHA/checkout while continuing independent work. Do not discard or reconstruct the missing module from prose. The following remain unfulfilled until it is recovered:

| Requested check | Current result |
| --- | --- |
| Complete original 60-test suite, three names and full tracebacks | BLOCKED: suite and failure artifacts unavailable. Reported 57/60 is not reproduced. |
| Compare all three failures against original parent in isolated worktree | BLOCKED: candidate and original parent unknown; no guessed baseline was substituted. |
| Duplicate-keyword failure root cause | UNKNOWN: need actual callsite and traceback. No inference that it is a fixture error or pre-existing defect. |
| Model-validation failure root cause | UNKNOWN: need rejected input, validation details and applicable schema version. No weakened validator. |
| Signature-verifier failure root cause | UNKNOWN and explicit assurance trust/release blocker until candidate receipt-path impact is determined. Available baseline trust tests passing does not clear that failure. |
| Assurance clean imports, round trips, enum/state matrix, evaluator golden I/O and contract/request digests | BLOCKED for assurance; available baseline checks listed below pass. |
| Existing export/consumer compatibility | 312 existing schema tests and 24 generated-schema checks pass on available checkout. Not evidence of missing assurance compatibility. |

## Available contract and trust checks — LOCAL_INTEGRATION_TESTED

| Check | Result | Exit |
| --- | --- | --- |
| Full existing schema package | 312 passed, 0 failed/skipped; 3 warnings | 0 |
| Generated JSON Schema parity | 24 schemas up to date | 0 |
| Fresh non-editable installed schema, Python `-I` | 27 module import entries, 416 public exports resolved, 5 outcome JSON round trips; assurance absent | 0 |
| Isolation/receipt package, including 8 new M1 signer checks | 95 passed, 0 failed/skipped | 0 |
| Selected worker assignment/protocol/M1 checks | 31 passed, 0 failed/skipped | 0 |
| Selected control-plane identity/authorization/dispatch/gateway and M1 publication | 65 passed, 0 failed, 1 skipped; 2 warnings | 0 |

Final selected pytest total: **503 passed, 0 failed, 1 skipped** (not a full monorepo run). The PostgreSQL M1 publication test explicitly skipped because `WORKFLO_TEST_POSTGRES_URL` was absent. SQLite regression checks do not qualify PostgreSQL atomicity/RLS, real KVM, independent host observation or managed key custody.

The initial shared-venv schema run imported the older `source` checkout, so it is retained but excluded from accepted counts. The checkout-pinned rerun proves the intended origin. Initial isolation run had 23 passes/64 setup errors due to access denied on the inherited Windows pytest temp directory. The verification harness redirects temp storage into the writable workspace; all 95 tests then pass. No test/assertion was suppressed. Logs preserve the initial errors.

The clean install was built from this checkout, offline, into `../.cache-m1/assurance-clean` with six installed distributions including workflo-schema 1.1.1 and Pydantic 2.14.4; no shared editable package was used for its import check.

Final artifact review validates local documentation links, Python syntax, selected JUnit counts and SHA-256 hashes. Optional `python -m ruff check packages/sandbox-isolation/tests/test_m1_signer.py` could not run because Ruff is not installed in the shared environment (exit 1, `No module named ruff`); this is not a lint pass.

## Signature trust investigation

Inspected `sandbox_isolation/{receipt_signer,verify_receipts,m1_signer}.py`, control-plane `services/m1_publications.py`, worker `assignment.py`/`m1_assignment.py` and Go `internal/cli/{receipt,evidence}.go`.

- Legacy receipt verification and v5 DSSE verification are different paths. A legacy unsupported-version result must not be mislabelled as proof that v5 crypto is broken.
- `SandboxAssignmentV1.verify_signature`, agent profile registry and capability-grant verification helpers delegate to injected callbacks without passing signature bytes as an argument. They are not self-contained signature verifiers; callback trust/captured signature context must be audited before reusing them for assurance admission. This inspection is not a reproduction of the reported failure.
- Existing M1 worker code calls `m1_assignment.verify_claim`, which validates an actual signed canonical assignment. The selected tests exercise signature/scope/lease behavior but use synthetic keys and mocked host execution.
- Added `packages/sandbox-isolation/tests/test_m1_signer.py`: valid observation and worker binding; forged signature/cross-project worker rejection; re-signed wrong runner, same observer/worker identity, future observation and wrong signature domain rejection; independent DSSE verification, payload tampering and idempotent publication; wrong signing key cannot publish; observer cannot also sign the receipt. Eight pytest cases pass. Keys are ephemeral test keys, and the test's `provider='kms'` is a label only, not KMS qualification.
- No signature-validation production fix is justified by current evidence. The missing candidate's trust gate remains open. The database-backed M1 publication test is still unexecuted in this environment.

## Architecture map and contract integration design — completed source audit

[CURRENT_TO_TARGET_MAP](../architecture/CURRENT_TO_TARGET_MAP.md) classifies 17 major subsystems and documents paths, responsibilities, reusable components, gaps, changes, dependencies, security boundaries, existing tests, acceptance and evidence. It defines ownership/interfaces across registration, signed admission, transactional outbox, approved execution, independent observation, QA, reconciliation, isolated signing, offline verification and console projection.

Material findings: existing M1 admission/leases/QA/evidence/signing should be extended; no duplicate control plane, orchestrator or microVM runtime is needed. A signed KVM observation input model does not implement an observer producer. A deployment observer/evaluator and assurance admission were not found. Workflo dashboard contains only home and voice pages here; the reported eleven-screen console is unavailable. Cortex Autopilot is a separate product and was not extended.

## Pilot gates and next implementation task

| Gate | Status on this candidate |
| --- | --- |
| P1 Contracts | BLOCKED — missing assurance candidate and original failure evidence |
| P2 Identity | NOT_STARTED for submitting agent identity; runner infrastructure exists |
| P3 Execution | IMPLEMENTED_UNVERIFIED for assurance; M1 persistence/leases exist |
| P4 Observation | NOT_STARTED for deployment observer/reconciliation; not real-host qualified |
| P5 Trust | BLOCKED for assurance failure analysis; available synthetic tests pass |
| P6 Application | NOT_STARTED for assurance persisted browser journey |
| P7 Security | IMPLEMENTED_UNVERIFIED; PostgreSQL, host/custody/recovery qualification outstanding |

Next implementation task: **recover the actual assurance candidate and its parent, reproduce its complete suite, diagnose each failure and add assurance-specific compatibility/golden/trust vectors**. Then extend existing control-plane agent identity and contract admission with real PostgreSQL nonce/action/outbox atomicity tests. Do not begin broad agent/frontend expansion first.

December 15 remains a demonstration target, not an acceptance claim. No production pilot readiness, multi-region availability, strict KVM isolation, compliance or January 7 delivery completion is established here. Evidence and exact commands: [EVIDENCE_INDEX](EVIDENCE_INDEX.md).
