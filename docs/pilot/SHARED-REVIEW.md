# Shared admission review

A Developer with a project grant can open a run and choose **Run admission inspection**.
The same operation is available through the Python CLI. Use a trusted control-plane HTTPS
origin and a user access token in WORKFLO_SHARED_TOKEN. Keep the token out of shell history.
Choose one UUID per inspection and retain it across retries.

```sh
workflo shared --origin "$ORIGIN" --org "$ORG" --project "$PROJECT" inspect "$RUN" --key "$KEY"
workflo shared --origin "$ORIGIN" --org "$ORG" --project "$PROJECT" evidence "$RUN"
```

Compare the returned mission ID, attempt, policy digest and development evidence digest
with the shared record. The CLI exits nonzero on incomplete paired review. The original
single-inspector API remains available by omitting the review=true parameter. Changing
modes with the same key conflicts. A successful review says only that the stored
inspector output matched the admitted record at read time. It cannot attest to source
execution, application QA, teardown, subsequent file integrity or a trusted receipt.

The coordinator routes one bounded artifact from admission-inspector to evidence-reviewer.
The reviewer gets neither a path nor any tool or inference grants. A process-local
single-use MAC authenticates the scope for 30 seconds. Database idempotency serializes
repeated submissions. The handoff is local and synchronous. Remote agent transport,
independent process isolation and general graph scheduling remain unqualified.

## Inference on an enrolled runner

Production always requires the project run_tests credential plus an enrolled runner
proof. Set INFERENCE_REQUIRE_RUNNER=true to require the same behavior in development.
The host can call LeaseSession.request_plan with a typed InferenceGatewayRequest whose
session_id equals the run UUID. Keep signing keys and API keys on the host.
A standalone unsigned planner cannot access production inference.
The signed request key binds attempt UUID, lease UUID and generation. Each fresh
signature can incur a new charge. Never automatically retry an ambiguous provider call.

The gateway checks the lease again after accounting. Cancellation can suppress an answer
while the request still incurs usage. The next reservation in that project reconciles
up to 64 abandoned events older than the greater of one hour and four provider timeouts.
Each becomes an estimate at the reserved amount, including for earlier months. A late
settlement cannot refund it. Inactive projects retain their reservations until another
request. These are monthly organization request and token limits. Provider pricing,
financial reconciliation and per-run spend quotas remain separate work.

## Regression

The Dashboard CI job runs scripts/local_restart_journey.py with WORKFLO_TEST_SHARED_CLI=1.
It creates synthetic Owner and Developer accounts, exercises PostgreSQL, Redis, TLS
and Chromium, compares CLI and dashboard mission responses, retries, restarts, cancels
and tests grant removal. Use a private disposable HOME. Local signing material belongs
only to this development stack. Never publish the state directory.
