# First shared QA run · Days 1–3

Start from draft #131 at `5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb` on the isolated branch `pilot/shared-qa-journey`. One writer. Keep the first profile at `python-pytest@1.0.0`. Each package ends in its own reviewable diff and evidence. Dates are targets. Day 1 remains open until the real host check passes.

## Day 1 · Contract, images and authenticated assignment

**1A — Bind the run.** In `packages/workflo-schema/src/workflo_schema/contracts/dispatch.py` retain Admission, Policy, Assignment, Lease and Stop. Extend the existing protocol additively with a bounded result carrying source and image digests, profile, exit code, counts, execution times and evidence references (kind, SHA-256, byte count, media type). Correlate through project, run, attempt, generation and lease. Persist derived results under the existing run. Require validated report data before awarding a QA pass to an execution. Treat older protocol summaries as unverified. Update `packages/workflo-schema/scripts/export_dispatch.py` and corresponding consumer types together. Preserve v1 and legacy v2 responses.

**1B — Reject bad assignments.** In `worker/src/workflo_worker_host/control.py`, validate principal, timezone-aware expiry, generation, nonzero SHA and agreement between admission and policy before handoff. Recompute the policy digest. Compare image, pool, profile, organization and project with independently configured local pins. The control plane signs the canonical Assignment body with a dedicated Ed25519 key; `X-Workflo-Assignment-Key-Id` and `X-Workflo-Assignment-Signature` bind that exact body. The runner must have the matching public key pinned locally and verify the signature before using any assignment field. Idempotent claim replay must return a freshly authenticated response. Production startup refuses an absent, malformed or reused signing key. Keep the host teardown credential outside the runner process. In `apps/control-plane/app/api/dispatch.py`, retain signed request checks, replay protection and fencing. Lease renewal during source acquisition and execution, sequence serialization and key rotation remain separate acceptance tasks.

**Assignment signer configuration.** Generate a dedicated Ed25519 keypair for the control-plane claim signer. Set `RUNNER_ASSIGNMENT_SIGNING_KEY_ID` and `RUNNER_ASSIGNMENT_SIGNING_PRIVATE_KEY_HEX` only in the control-plane secret manager. Provision the corresponding public key and identical key ID in the authorized runner's local trust configuration; do not retrieve the public key dynamically from the assignment being verified. The private key must not reuse JWT, KEK, login-proxy, API-token or receipt-signing material. Missing signer configuration returns `503 ASSIGNMENT_SIGNING_UNAVAILABLE`; it never downgrades to an unsigned assignment. Key overlap/rotation and KMS/HSM custody remain release requirements.

**1C — Start real services.** Use `apps/control-plane/Dockerfile`, `apps/worker-engine/Dockerfile` and the real health and migration checks in `scripts/local_workflo.py`. Add `scripts/qualify_shared_runner.py` with a private temporary environment and isolated databases on the authorized development host. It must start PostgreSQL, dedicated dashboard sessions, authenticated Redis, migration bootstrap, restricted runtime API, dashboard and one enrolled runner. Require production startup checks, /v1/health, a matching claim, two heartbeats at 15-second intervals within the 60-second lease, graceful drain and shutdown. Record image IDs, versions, migration inventory and redacted claim/renewal times. Never use a shared database or delete existing volumes.

From the repository root in the activated launcher environment run the existing checks below. Run Docker commands on the authorized host. The qualification script is a new deliverable.

```bash
bash scripts/local_mission_tests.sh
export PYTHONPATH=$(PYTHONPATH=scripts python -c 'from local_workflo import ENV; print(ENV["PYTHONPATH"])')
python -m pytest -q apps/worker-engine/tests/test_mission.py apps/worker-engine/tests/test_agent_tools.py --tb=short
docker build -f apps/control-plane/Dockerfile -t workflo-qa-api:local .
docker build -f apps/worker-engine/Dockerfile -t workflo-qa-worker:local .
python scripts/qualify_shared_runner.py --scenario readiness
```

## Day 2 · Execute one pinned fixture and recover safely

**2A — Host handler.** Add `worker/src/workflo_worker_host/pytest_handler.py` as the bounded handler for ControlClient.serve. Resolve only the authorized repository, fetch the exact SHA into a new workspace and verify the checkout. Reject a moving ref, source mismatch, expired lease or unavailable pinned image before execution. Start renewals during preparation and serialize sequence numbers across heartbeats, progress and artifacts. Lease loss must stop local work. Keep a durable cleanup record for host recovery.

**2B — Execution.** Adapt `apps/sandbox-executor/src/workflo_executor/executor.py`, `runtime.py` and `docker_runner.py` to run the approved fixed pytest entry point against `apps/worker-engine/tests/fixtures/sample_repo` packaged as a pinned fixture repository. Prepare separate immutable pass, deliberate assertion failure and long-running revisions. Bound CPU, memory, disk, logs, processes and wall time. Use a restricted dependency preparation phase only when needed. Disable test network access. Exclude host credentials, host sockets and ambient secrets. On timeout or cancellation terminate the workload, confirm exit, collect bounded output and remove the sandbox.

**2C — Persistence and teardown.** In `apps/control-plane/app/api/dispatch.py` and `app/services/dispatch_service.py` under the same app, validate JUnit counts, exit status and artifact bytes against submitted digests. Persist immutable references and events in the fenced transaction. For new storage add migration 005, FORCE RLS, scoped grants and startup checks. Reconcile orphan files after interruption. Record result intent before host acknowledgement. Finalize only after host-confirmed termination and cleanup. Keep trust unverified for development runs. Retry transient infrastructure failures on a fresh attempt only. Reject stale activity, replay conflicts and completions.

Run the following after implementing the scenario driver. Capture report, exit code, bounded logs, hashes, lifecycle timestamps, sandbox ID, cleanup acknowledgement and an independent inventory check for each run.

```bash
python -m pytest -q apps/sandbox-executor/tests --tb=short
bash scripts/local_mission_tests.sh tests/test_runner_control.py tests/test_durable_dispatch.py
python scripts/qualify_shared_runner.py --scenario pass
python scripts/qualify_shared_runner.py --scenario fail
python scripts/qualify_shared_runner.py --scenario cancel
```

| Scenario | Required outcome |
|---|---|
| Passing fixture | Completed, QA pass, required tests collected and passed, zero exit, matching evidence |
| Deliberate assertion failure | Completed, QA fail, pytest exit 1, failing case preserved, no infrastructure retry |
| Cancellation during execution | Stop acknowledged, workload gone, host confirms cleanup before cancelled, QA inconclusive |
| Missing report, zero tests, conflicting evidence or runner loss | Block pass, show reason and retain recovery state until cleanup is established |

## Day 3 · One run from either client

**3A — Shared reads.** Extend the existing v2 run detail in `apps/control-plane/app/api/dispatch.py` with scoped evidence references and separate execution, QA and trust fields. Preserve Developer-only submission and Owner/Admin policy management. Recheck project visibility on every read and cancellation. Preserve the existing cancellation authority. Reuse the request key across retries of a single submission. A changed payload under the same key must return 409.

**3B — Clients.** In `apps/dashboard/app/Dashboard.tsx` and `apps/dashboard/app/api/workspace/route.ts`, expose progress, cancellation pending, evidence and unavailable states. Allowlist only exact methods and paths. In `apps/workflo-cli/src/workflo_cli/main.py` add an explicit shared mode and a typed client beside it. Preserve the existing local run command and legacy API path. Proposed CLI group `workflo shared` exposes submit, status, cancel and evidence with JSON output. Use scoped user authentication over TLS. Keep tokens out of argv and logs.

**3C — Bidirectional acceptance.** Extend `scripts/local_journey.py` through a new `scripts/shared_qa_journey.py` against the real host. Submit via browser and inspect by CLI, then reverse on a new run. Repeat pass, fail and cancel in each direction. Compare run ID, attempt, SHA, policy, assigned runner, result dimensions, report counts and sorted artifact digests. Drop a response after commit and verify one run. Revoke access mid-run and require both clients to deny subsequent reads. Add CLI regression cases under `apps/workflo-cli/tests/test_shared.py`.

```bash
(cd apps/dashboard && npm ci && npm run lint && node_modules/.bin/tsc --noEmit --incremental false && npm run build)
python -m pytest -q apps/workflo-cli/tests/test_shared.py apps/workflo-cli/tests/test_cli.py
bash scripts/local_mission_tests.sh tests
python scripts/shared_qa_journey.py --submit-from web --scenarios pass,fail,cancel
python scripts/shared_qa_journey.py --submit-from cli --scenarios pass,fail,cancel
```

## Qualification and handoff

Day 4 repeats the six client scenarios on a clean target. Day 5 injects timeout, process death, stale generation, tampering, duplicate requests, tenant revocation and cleanup races. Day 6 repeats from an exact candidate SHA with independent review. Store redacted commands, source and image revisions, environment, UTC timestamps, exit codes, pass/fail/skip totals, JUnit, scenario records, paired client exports and SHA256SUMS under docs/pilot/evidence/SHARED-QA. Record BLOCKED or NOT_RUN for missing prerequisites.

An authorized Docker host qualifies development evidence only. Strict Firecracker/KVM, independent teardown, key custody, offline receipt verification, external security review, operational recovery and explicit release approval gate customer production QA. Infrastructure and review owners remain pending. Specialist agents may inspect referenced outputs after this workflow passes.

## Initial Day 1 evidence · 14 December 2026

Tested implementation `937743e91e0224c1c0bd64b0866124194ecd2f03` on Linux x86_64, Python 3.12.16, existing local launcher environment. The PostgreSQL and agent tests ran on the matching working files before commit. Commands use the environment setup shown under Day 1.

| Command | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| `bash scripts/local_mission_tests.sh tests/test_runner_control.py -k invalid_assignment` on base plus new test | 1 | 0 | 1 | 0 |
| `bash scripts/local_mission_tests.sh` | 0 | 18 | 0 | 0 |
| `python -m pytest -q apps/worker-engine/tests/test_mission.py apps/worker-engine/tests/test_agent_tools.py --tb=short` | 0 | 57 | 0 | 0 |
| `python -m pytest -q apps/sandbox-executor/tests --tb=short` | 0 | 55 | 0 | 0 |

The baseline accepted the expired response. The regression now rejects twelve mutations of a PostgreSQL-backed assignment. Runner and host messages are simulated. Pytest reported dependency warnings. Docker image startup and real assignment/execution are BLOCKED pending an authorized host. KVM device absent. The `scripts/qualify_shared_runner.py` command now drives one real, owner-authorized development run through the enrolled runner and checks API/Python CLI parity. The broader six-client-scenario harness and browser-driven QA run remain outstanding.


## Live shared-run qualification command

After the owner/admin has configured the project policy, enrolled the development runner, and started `workflo-dev-docker-runner` on the authorized Linux host, qualify one actual run from the repository root. Install the Workflo Python CLI in the qualification environment and provide a user access token through the environment; never put a token in shell arguments or evidence files.

```bash
export WORKFLO_SHARED_TOKEN='<user access token>'
python scripts/qualify_shared_runner.py \
  --origin https://<control-plane-origin> \
  --org <ORG_UUID> \
  --project <PROJECT_UUID> \
  --commit <FULL_40_CHARACTER_COMMIT_SHA> \
  --expect-qa pass \
  --authorize-execution
```

The command prints its idempotency key before submission. Preserve that key and pass it back with `--idempotency-key <UUID>` if the submission response is ambiguous; this safely recovers the same admission rather than creating a second run. Use `--expect-qa fail` for a deliberately failing, pinned fixture revision and `--expect-qa inconclusive` for a zero-test/timeout fixture. The command verifies the persisted source/image/report/receipt digests, host teardown acknowledgement, separate execution/QA/trust outcomes, and exact API-versus-Python-CLI run-detail parity. It exits nonzero if any gate is missing.

A successful result proves only the selected development Docker journey. It must still report `trust=unknown` and `strict_production_qualified=false`. It does not replace a browser walkthrough, a real Firecracker/KVM run, independent offline receipt verification, or the production release gates.

## Lifecycle blocker follow-up · 15 December 2026

PR #140's shutdown propagation, event-loop-blocking source staging, timeout-boundary, and completion-fixture findings have focused regression coverage and implementation changes. The local synthetic tests pass; Linux CI and independent review remain pending. Do not start live-run qualification until the P1 shutdown and source-heartbeat fixes pass Linux CI. See the [lifecycle fix evidence report](evidence/SHARED-QA-LIFECYCLE-20261215/REPORT.md) for exact commands, counts and environment limits.
