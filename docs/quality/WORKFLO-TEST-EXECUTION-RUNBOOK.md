# Workflo Test Execution and Evidence Runbook
**Document ID:** WF-TEST-RUNBOOK-001  
**Version:** 1.0  
**Planning baseline:** 14 December 2026  
**Repository baseline inspected:** 5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb  
**Status:** Required execution procedure; commands are documented test invocations, not commands executed by this documentation change  
**Companions:** WORKFLO-TEST-CASE-CATALOG-V1.md, ../release/WORKFLO-PRODUCTION-READINESS-AND-BETA-EXIT-PLAN.md

---

## 0. Purpose

This runbook specifies how to execute Workflo's test programme, how to label the evidence, how to record each case, and how to decide whether a feature or release gate can close.

The run catalogue defines what must be tested. This runbook defines how the tests are run and recorded.

**No test was executed by creating this document.** The baseline source inspection and prior evidence are references only. Every result must be produced by an actual command or controlled platform exercise against a named source SHA.

## 1. Test execution principles

1. Test the exact code SHA intended for review/release.
2. Use clean, disposable databases and synthetic identities; never customer production data.
3. Run Python package suites separately. Several packages contain generic top-level test module names and may collide if collected together.
4. Prefer real PostgreSQL for RLS, transactions, dispatch, session and persistence correctness.
5. Label mocks clearly. A simulated host/runner protocol test is not a real KVM test.
6. A real Firecracker/KVM gate runs only on an authorized Linux KVM host with pinned binaries, kernel, rootfs and guest artifacts.
7. Docker and namespace/bwrap results are DEV_ONLY under ADR-0022.
8. Record all test outcomes, including blocked, skipped and not run.
9. After a failure, preserve the first failure evidence, fix within the task scope, rerun the focused case, then the full affected regression pack.
10. Never delete the only copy of failed evidence. Use a new evidence run directory for every rerun.
11. Security-sensitive changes receive independent review; self-review does not count as approval.
12. Do not disable required checks, hide failures with continue-on-error or convert platform skips to passes.

## 2. Required environment classes

| Class | Environment | What it proves | What it cannot prove |
|---|---|---|---|
| E0 | Static/lint/build | Syntax, type, packaging and build graph | Runtime correctness, isolation |
| E1 | Unit/contract with fakes | Pure logic, schema, validation and state-machine semantics | Real infrastructure behavior |
| E2 | Local service integration | Real API, Postgres/Redis, browser and storage | Production host isolation |
| E3 | Development executor | Docker/namespace local execution, test orchestration and UX | Strict Firecracker/KVM production boundary |
| E4 | Authorized real KVM runner | Actual Firecracker boot, guest workload, host enforcement and teardown | Multi-customer production availability unless deployed at target scale |
| E5 | Independent offline verifier | Receipt/evidence validation without network dependency | Correctness of an untested application |
| E6 | Staging / operational environment | Deployment, alerting, restore, recovery and rollback | Pilot customer acceptance unless operated with pilot process |
| E7 | Release environment | Clean signed artifacts, installation, upgrade and release provenance | Customer outcomes outside the tested scope |

Before each run, capture the environment class. Do not combine results from classes into one undifferentiated "passed" total.

## 3. Preflight: establish source and environment

Run from a clean task worktree at repository root. Use shell equivalents appropriate to the host; record the exact commands actually used.

    git rev-parse HEAD
    git status --short
    git diff --check
    git submodule status
    python --version
    pytest --version
    go version
    node --version
    pnpm --version
    psql --version
    docker version

For a Linux KVM acceptance host, additionally record:

    uname -a
    uname -m
    id
    test -r /dev/kvm && test -w /dev/kvm
    command -v firecracker
    command -v jailer

The above probes only establish presence/readiness facts. They do not establish strict eligibility by themselves. Record binary versions and SHA-256 digests, guest kernel/rootfs/image digests, KVM device identity/access, cgroup and network policy, and host authorization.

Preflight disposition:
- If the worktree is dirty, identify every change before test execution. Do not hide or discard it.
- If Docker is absent, image build/startup is BLOCKED, not passed.
- If /dev/kvm or approved artifacts are absent, REAL_KVM tests are BLOCKED or SKIPPED with reason. They do not satisfy Gate B.
- If the DB is not PostgreSQL with the intended runtime role, RLS production acceptance is BLOCKED.
- If the host is nested WSL KVM, label it DEV_KVM and do not use it to close the real-host gate.

## 4. Canonical test command sequence

### 4.1 Python schema exporter and shared contracts

Install the schema test environment as documented by the repository:

    python -m pip install -r packages/workflo-schema/requirements-schema-export.txt -e './packages/workflo-schema[dev]' -e ./packages/sandbox-isolation

Then run:

    python packages/workflo-schema/scripts/export_schemas.py --check
    python -m pytest -q packages/workflo-schema/tests

Expected case coverage:
- CON-001 through CON-010.
- Agentic, lifecycle, policy, RunSpec, evidence and receipt schema cases.
- Golden vectors and cross-version compatibility.

Capture schema export output and JUnit/XML result. Any schema change must regenerate/check all committed schema artifacts and TypeScript mirror tests.

### 4.2 Python packages — run separately

Run each suite from the repository root in its own invocation:

    pytest -q workflo-ai-integration/tests
    pytest -q apps/worker-engine/tests
    pytest -q apps/sandbox-executor/tests
    pytest -q packages/workflo-schema/tests
    pytest -q apps/workflo-cli/tests
    pytest -q packages/sandbox-runtime/tests
    pytest -q worker/tests

Expected coverage:
- worker engine: test runner, agent tools, agent adversarial, mission, adapters, app starter, probes, security stage, evidence and imports.
- sandbox executor: Docker runner lifecycle, image selection, web probes and teardown.
- Python CLI: init/doctor, command options, ref resolution, exit codes, receipt wiring, artifact handling and local model verification.
- sandbox runtime: development-only namespace, cgroups, Landlock, seccomp, network and teardown.
- host worker: admission, assignment V1/V2, Firecracker client, manager, network, guest runtime/supervisor, protocol, vsock, workload and provision script.

Do not combine all package tests into one recursive root pytest invocation. The repository explicitly uses separate commands to avoid generic module-name/import collisions.

### 4.3 Control plane and persistence

Run the complete control-plane suite:

    pytest -q apps/control-plane/tests

Run the critical PostgreSQL suites explicitly as separate named evidence:

    pytest -q apps/control-plane/tests/test_postgres_rls_integration.py
    pytest -q apps/control-plane/tests/test_runner_control.py
    pytest -q apps/control-plane/tests/test_durable_dispatch.py
    pytest -q apps/control-plane/tests/test_agent_missions.py
    pytest -q apps/control-plane/tests/test_web_run_integration.py
    pytest -q apps/control-plane/tests/test_run_subresource_authz.py

Expected case coverage:
- IAM/TEN cases and project/run/artifact authorization.
- RUN and RNR cases including atomic outbox, replay, cancellation, leases and retries.
- Agent mission persistence, idempotency, cancellation, artifact publication and restart.
- Web API integration and access-revocation behavior.

The runner-control test currently uses real Postgres and ASGI with a simulated runner/host. Classify it SERVICE_INTEGRATION, not REAL_KVM.

For RLS acceptance, confirm the suite creates/uses a separate NOSUPERUSER/NOBYPASSRLS runtime role and exercises FORCE RLS on the affected tables. A local SQLite run or DB owner/superuser run cannot close the RLS gate. Record role attributes and policy identities, but never record passwords or credentials.

### 4.4 TypeScript contracts, events and dashboard

Install the frozen workspace dependencies:

    pnpm install --frozen-lockfile

Run the contract packages:

    pnpm --filter @workflo/contracts test
    pnpm --filter @workflo/events test

Run dashboard checks:

    pnpm --dir apps/dashboard lint
    pnpm --dir apps/dashboard build

Run root workspace checks separately:

    pnpm lint
    pnpm typecheck
    pnpm test
    pnpm build

The root scripts resolve to Turbo workspace tasks. Preserve exact output and identify any task that did not run because it was absent from the workspace graph or cache. Cached success must be identified as cached; use the task's supported uncached mechanism only after checking the installed Turbo documentation.

Expected case coverage:
- Python/TypeScript schema parity.
- UI type safety and production build.
- event schemas, public agent event restrictions and receipt mirrors.
- all dashboard route/browser/authorization cases when browser harness is included.

### 4.5 Native Go CLI

Run from apps/workflo-cli-go:

    go test -race -count=1 -v ./...
    go vet ./...
    test -z "$(gofmt -l .)"

Then build the supported target matrix using the repository's native-cli CI workflow. Record OS/architecture and build flags for every binary.

Expected case coverage:
- command parsing and argument rejection;
- auth client/store lifecycle;
- transport and control-plane response contract;
- dry-run preview truthfulness;
- stable JSON and exit codes;
- offline receipt verification when command is implemented;
- platform keyring adapters and cross-builds.

A successful build or health probe does not prove run submission, real sandbox execution or receipt acceptance.

### 4.6 Local Web App and deterministic inspection journeys

Use the retained local workspace guide before starting the application. The current known commands are:

    .venv/bin/python scripts/local_workflo.py
    .venv/bin/python -u scripts/local_journey.py
    .venv/bin/python -u scripts/local_workflo.py --smoke
    bash scripts/local_mission_tests.sh
    CHROMIUM=/absolute/path/to/chromium python -u scripts/local_restart_journey.py

The launcher uses synthetic identities and private local services. Preserve its warnings and local-state permissions.

These journeys currently prove workspace setup, project access, policy pinning, exact-commit admission, deterministic admission inspection, retry/restart and access revocation. They do **not** prove an enrolled runner executed the customer application tests. Do not use their success as evidence for TST, Gate B or trusted receipt acceptance.

### 4.7 Docker image build and API startup

The API image build context is repository root because the Dockerfile copies repository paths. Run on an authorized Docker host:

    docker build --pull=false -f apps/control-plane/Dockerfile -t workflo-control-plane:<source-sha> .

Record exact daemon version, architecture, image ID and digest. Then run the image through the approved disposable integration topology with:
- real disposable PostgreSQL;
- real disposable Redis;
- schema migrations;
- required runtime configuration and synthetic-only credentials;
- health/readiness checks;
- one authenticated API request;
- orderly shutdown;
- process/container cleanup.

The exact startup command must be copied from the deployment/test harness used by the task, not invented in this runbook. Do not paste secrets into the evidence report. Capture sanitized configuration names and a redacted effective-config digest.

At this baseline the Docker image build/startup was reported NOT_RUN because Docker was unavailable. This is a release blocker until it is actually exercised.

### 4.8 Real KVM Gate B

Run only on an owner-authorized Linux x86_64 KVM host with pinned Firecracker/jailer/kernel/rootfs/guest artifacts.

Current integration seed:

    pytest -q worker/tests/integration/test_kvm_boot.py -rs

This test file may report platform skips when /dev/kvm or artifacts are absent. A skip is a documented non-proof. A capability probe alone is not Gate B.

The complete Gate B package must execute and retain:
- actual Firecracker/jailer boot with approved digests;
- guest supervisor handshake;
- safe fixture test workload;
- source and runtime identity;
- host/guest forbidden-access negatives;
- cgroup/CPU/memory/disk/PID/time limits;
- egress default-deny and metadata/private-address rejection;
- cross-VM separation;
- host, guest and VMM crash handling;
- cancellation and force termination;
- teardown inventory for VMM/jailer/cgroup/network/disk/workspace/vsock/listeners;
- trust/receipt rejection when teardown fails;
- positive independent verifier and tamper negatives.

All tests must be run on the real host; mocked clients remain unit tests.

### 4.9 Live provider checks

Live provider tests are protected/manual, never part of default CI. Use a dedicated low-budget test identity and explicitly approved provider. Capture only provider name, model ID, adapter version, response class, latency, returned token counters and request ID. Never save raw API keys, prompts, source, logs or responses containing customer material.

The default CI suite uses a capture stub and synthetic canaries. Assert actual serialized request bytes do not include the fake source/secret canaries, raw logs, cookies, credentials, stack traces or arbitrary prompt text. No consent means zero outbound provider requests.

## 5. Required CI workflows

Inspect each workflow's current triggers, required status, job matrix and failure propagation on every release candidate.

| Workflow | Primary gate |
|---|---|
| ci.yml | Root monorepo quality |
| control-plane.yml | API, persistence, dispatch and RLS |
| dashboard.yml | Dashboard lint/build |
| cli.yml / workflo-cli.yml | Python CLI |
| native-cli.yml | Go native CLI |
| worker.yml | Worker host/guest tests |
| linux-gate.yml | Linux development runtime platform checks |
| security-scan.yml | Security/dependency scanning |
| tenant-shield.yml | Tenant isolation/security |
| validate.yml | Schema or workflow validation |
| workflo-npm.yml | npm package/install validation |
| cd.yml | Deployment workflow; authorization and environment protection must be confirmed |
| p4-gate4-real-artifacts.yml | Real artifact Gate 4 qualification; inspect current behavior and prerequisites |
| p4-model-acceptance.yml | Protected model acceptance; must not expose data or credentials |
| agent-execution-demo.yml | Demo-only unless formally promoted by a gate decision |
| benchmark.yml | Benchmark; report synthetic vs measured scope |

A workflow name is not proof a gate ran. For every required check record run ID, source SHA, event type, result, job matrix, skipped steps, artifacts and expiration. A skipped real-platform job cannot be counted as a green real-platform result.

## 6. Test execution order per change

### A. Small unit/contract change
1. Add or reproduce failing case.
2. Run focused test by exact test path and case name.
3. Run whole affected package suite.
4. Run schema export/mirror tests if contract affected.
5. Run lint/typecheck/build for touched package.
6. Run root checks when dependency graph or shared package changed.
7. Run secret scan and diff checks.
8. Retain focused and regression results.

### B. Control plane, DB, auth, RLS or dispatch change
1. Focused unit/service tests.
2. Real Postgres migration + relevant DB tests.
3. RLS with non-owner/NOBYPASSRLS role.
4. Runner/durable dispatch concurrency and restart pack.
5. API end-to-end and authorization tests.
6. Dashboard/CLI contract regression.
7. Security negative cases.
8. Independent review for high-risk changes.

### C. Runner, sandbox or guest change
1. Contract and host/guest protocol unit tests.
2. Worker engine and sandbox-executor suites separately.
3. Development runtime integration, labelled DEV_ONLY.
4. Real KVM gate on authorized host.
5. Egress/resource/protocol adversarial tests.
6. Host/guest crash, cancellation and teardown.
7. Offline verifier and receipt tamper suite.
8. Independent review.

### D. Agent/orchestrator change
1. Schema and DAG validation.
2. Profile/grant/tool gateway tests.
3. Agent adversarial tests.
4. Durable task/message persistence and idempotency.
5. Cancellation, budget and restart recovery.
6. Parent run immutability assertions.
7. Public event redaction checks.
8. Cross-client visibility and evidence link check.

### E. UI/CLI feature change
1. API contract tests first.
2. Role/permission matrix.
3. Browser or CLI functional tests.
4. Empty/loading/error/stale/partial state.
5. Accessibility and responsive checks for UI.
6. Stable JSON/exit-code tests for CLI.
7. Cross-client same-run consistency test.
8. End-to-end run if the feature affects lifecycle.

### F. Release candidate
1. Clean checkout and dependency lock verification.
2. Entire Python suite matrix.
3. Entire Go suite and build matrix.
4. Entire TypeScript/dashboard suite.
5. Real Postgres RLS.
6. Real KVM Gate B.
7. End-to-end pass/fail/timeout/cancel/worker-loss.
8. Receipt verification offline, including tamper/negative cases.
9. Integration and production observation tests.
10. Security, SBOM, vulnerability and secret scans.
11. Clean install/upgrade/rollback/uninstall.
12. Backup/restore and deployment rollback.
13. Independent and owner acceptance.

## 7. End-to-end acceptance journeys

The following must be retained as separate journey runs. They are not interchangeable.

| Journey ID | Scenario | Required path | Minimum successful outcome |
|---|---|---|---|
| EJ-001 | Non-production QA pass | Web submit → control plane → runner → strict sandbox → pytest → evidence → teardown → verifier → Web + CLI | Execution completed; QA pass; Trust verified_clean only after all trust components verify |
| EJ-002 | Non-production QA fail | Same path with FX-002 | Execution completed; QA fail; evidence available; no green summary |
| EJ-003 | Cancellation | Submit long fixture → cancel from another client → runner stop → teardown | Cancellation visible; host cleanup confirmed; no QA pass |
| EJ-004 | Dependency failure | Networked prep cannot fetch pinned dependency | Preparation/infra failure correctly classified; no test pass; teardown |
| EJ-005 | Runner loss | Drop runner after assignment/execution start | Lease/fencing/reconciliation; no false completion; orphan cleanup |
| EJ-006 | Evidence interruption | Crash during artifact publish and DB commit | Orphan detection; no partial verified evidence |
| EJ-007 | Policy denial | Unapproved runtime/tool/profile/source | Rejected before runner/sandbox side effects |
| EJ-008 | Cross-tenant denial | User from org B fetches org A run/artifacts | Denied with no metadata leakage |
| EJ-009 | Strict isolation | Real KVM fixture + negative boundary probes | Gate B evidence with actual host measurements |
| EJ-010 | Offline verification | Export valid bundle to clean offline verifier | Verifier validates all required trust components |
| EJ-011 | Production health verification | Signed deployment event → registered prod observer → read-only checks | Bound to deployment/environment; no source execution or mutation |
| EJ-012 | Same-run multi-client | CLI submission and Web inspection, then reverse | Same run/attempt/outcome/evidence digests in both surfaces |

## 8. Test case execution record

For every test case, write one row in a machine-readable result file (CSV or JSONL). Required fields:

- test_case_id;
- test_case_version;
- feature_requirement_id;
- source_sha;
- branch and PR;
- test_file and test_function/command;
- test_layer and evidence_class;
- environment_id and platform/architecture;
- dependency/tool versions;
- fixture IDs and fixture digests;
- start/end timestamps;
- duration;
- status: PASS/FAIL/BLOCKED/NOT_RUN/SKIPPED/NOT_APPLICABLE;
- actual result and expected result;
- exit code;
- failure/skip/block reason;
- artifact references and SHA-256 digests;
- reviewer and disposition.

Do not store raw secret values, customer code or sensitive raw logs in this record.

### 8.1 Per-task evidence directory

Use:

    docs/pilot/evidence/<TASK-ID>/
      REPORT.md
      environment.txt
      versions.txt
      commands.log
      cases.jsonl
      results/
        <suite>.xml
        <suite>.txt
      artifacts/
        manifest.json
      SHA256SUMS

Large/binary VM images, logs or receipt bundles may remain outside Git in an access-controlled evidence store. Record their content digests and durable location; do not commit large artifacts or secrets.

### 8.2 commands.log requirements

For every command, record:
- command exactly as executed;
- working directory;
- start/end time and duration;
- exit code;
- stdout/stderr artifact path;
- pass/fail/skip counts;
- environment class;
- tool version;
- whether result was cached;
- any manual step required to start/stop services.

Do not write secret CLI arguments, auth headers, tokens, password values or private signing material into commands.log. Redact secrets while preserving the command shape and record the redaction rule.

### 8.3 REPORT.md format

Each task report includes:
1. Task ID, title, owner and linked product features.
2. Exact base/source SHA, branch and PR.
3. Change summary and allowed paths.
4. Environment and tool versions.
5. Test-case IDs included and omitted.
6. Commands and actual exit codes.
7. PASS / FAIL / BLOCKED / NOT_RUN / SKIPPED / NOT_APPLICABLE counts.
8. Failures and repairs, including first failure evidence.
9. Evidence digests and independent verification results.
10. Security review and owner disposition.
11. Remaining limitations and next dependency.
12. Explicit status: MOCK_TESTED, LOCAL_INTEGRATION_TESTED, REAL_KVM_TESTED, OFFLINE_VERIFIED, ACCEPTED or BLOCKED.

### 8.4 Hash the evidence

After report and results are finalized, create SHA256SUMS over every referenced text/XML/JSON artifact and verify the hash list. The hash file itself is not included in its own digest list. Any edit after hashing requires regenerating and re-verifying the list.

## 9. Coverage, mutation and test quality

Minimum coverage floors are recorded in WORKFLO-TEST-CASE-CATALOG-V1.md. Do not increase percentages as a vanity target while known semantic gaps remain.

For critical code, require mutation or explicit fault-injection tests for:
- skip signature verification;
- accept expired/replayed grant;
- accept unregistered tool;
- bypass privacy gateway;
- ignore source/policy/attempt mismatch;
- allow outbound network when policy denies;
- map teardown failure to verified_clean;
- permit guest to write signed evidence;
- let DEV_ONLY runtime satisfy strict profile;
- promote QA fail to pass;
- accept duplicate task side effect;
- leak memory across project scope;
- overrun budget due concurrent reservation.

A test must fail when the security invariant is removed. If mutation testing is unavailable for a module, implement a direct negative regression test and document why.

## 10. Release gate computation

Each release gate is evaluated independently. Gate state is:
- OPEN: required cases are not fully executed or reviewed.
- PASS: all mandatory cases ran and passed at required evidence class.
- FAIL: one or more mandatory case failed.
- BLOCKED: one or more required external prerequisites unavailable.
- WAIVED: only if owner authorizes a scoped, expiring exception; this must never apply to ADR-0022 strict isolation or other hard invariants.

Overall release is NO-GO if any mandatory gate is OPEN, FAIL or BLOCKED. There is no weighted score that can compensate for missing KVM, signer, tenant isolation, teardown, or security review evidence.

