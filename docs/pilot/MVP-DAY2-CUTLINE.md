# Day 2 MVP cut-line

This branch is based directly on `main`. It isolates the graph-dispatch slice
needed for failover and explicitly excludes the unrelated inference-budget,
mission-review and runtime-planner work from PRs #162–#165.

## Included graph path

- Existing project-scoped runner registration and signed runner proof.
- Graph persistence via migration 007 with project RLS.
- Bounded DAG validation and signed graph task tickets.
- One primary plus one explicitly authorized standby.
- Lease-expiry recovery and generation fencing (stale results are rejected).
- Read-only graph status in the Web App and a dedicated graph-worker entry point.
- Staged JSON manifest inspection. This is an advisory worker report, not
  independent QA evidence or proof of isolation.
- The independent PR43 probe compares JUnit XML, Git diff and protected paths.
  Baseline metrics and probe-policy SHA-256 digests are captured before the agent
  starts and rechecked from the read-only probe workspace. A mismatch is
  INCONCLUSIVE, never VERIFIED; both pins are included in the signed probe receipt.
- After the agent exits, the probe copies the post-agent source tree from the
  read-only mount into a disposable probe-owned worktree and executes pytest again.
  The independent JUnit is written outside that worktree; the agent's JUnit is
  retained only as a claim and compared with the independent counts. Its digest
  and process exit code are included in the signed receipt.
- **Isolation boundary:** the deterministic PR43 replay currently uses Linux
  mount/network namespaces and a read-only bind mount. It does not provide a
  chroot, a fresh container, a cgroup resource boundary, or a microVM. Agent and
  probe subprocesses receive a restricted environment, but code may still read
  files accessible to the runner account. Run this replay only on a disposable,
  credential-free Linux host. Do not use it as the customer-repository execution
  sandbox. A customer pilot must use a separate Docker/OCI worker with no network,
  no inherited credentials, read-only source mount, explicit resource limits,
  and a probe image pinned by digest; Firecracker/KVM remains the strict-isolation
  production target.
- Test configuration and ignore controls (pytest.ini, pyproject.toml, setup.cfg,
  tox.ini, root conftest.py, .gitignore) are protected in the PR43 fixture
  alongside tests/ and .workflo/.
- Failed independently executed tests produce an explicit blocking `test-failures-detected` violation.
- The receipt verifier distinguishes report authenticity from the assurance decision.

## Authentication contract

The user-facing `/v2/*` routes, including `POST /v2/runs`, require an OAuth
bearer access token with the `workflo:workspace` scope. The existing API-key
headers (`X-Workflo-Key`, `X-API-Key`) remain a `/v1` contract and do not
authenticate v2 user routes. This matches the M1 interface draft and the
current `actor` dependency; the Day 10 readiness pack's statement that
`/v2/runs` accepts either credential is stale. A PostgreSQL-backed regression
test asserts that an API key alone receives 401 on `POST /v2/runs`.

## Qualification is still required

The Linux Control Plane, Worker Engine/Docker, CLI, dashboard, and
qualification-harness CI paths have passed on the earlier validated candidate;
the latest commit remains subject to its own rerun. The current
`scripts/local_graph_journey.py` uses two worker processes on one machine over
loopback TLS; it does **not** prove two-physical-host operation.

The operator-run `two-host-failover-qualification` workflow now checks out one
explicitly selected commit on all three jobs and requires Host A and Host B
reports to carry that same commit. Its final join cross-checks machine
fingerprints, actual/configured runner names, runner IDs, three graph IDs,
generation-2 observation after lease expiry, stale-primary rejection, and
Host B's 420-second watch measured with a monotonic clock. Both hosts and the
Control Plane must have UTC clock offset below one second for the lease-expiry
comparison. Both physical-host jobs are gated by the
`two-host-qualification` GitHub Environment. Configure required independent
reviewers and prevent self-review in Settings; also add the Environment-only
`WORKFLO_TWO_HOST_ENV_GUARD` secret with value `workflo-two-host-qualification-v1`.
Both self-hosted jobs fail before checkout if that sentinel is absent. The
sentinel does not prove reviewer protection is configured; an administrator
must verify that rule explicitly. Store `WORKFLO_TWO_HOST_SHARED_TOKEN` as an
Environment secret before enabling the marker-triggered run.

A successful join proves two distinct OS machine identities, not distinct
physical chassis or hypervisors. The graph workflow qualifies control-plane
lease recovery and stale-primary fencing only; its source-binding node does not
execute customer code and does not certify Docker/OCI or Firecracker/KVM
isolation. Retain independent hardware/VM inventory attestation and separate
host logs. Do not mark the physical two-host gate green from the loopback
journey, CI unit tests, or the joined machine-ID reports alone.

## Deliberately cut from the Day 2 train

- Inference reservation, durable monthly budgets and pricing (migrations 005/006).
- Agent-mission review and related UI changes.
- Dynamic replanning, multi-standby and priority scheduling.
- Auto-updaters, GPU packing and multi-tenant KVM provisioning.
- Drag/drop editor, analytics, theme work and packaging matrix.
- macOS packaging as a Day 2 release gate.

## Merge status

This is a cut-line candidate only and is not merged into `main`. Do not tag
it green until Linux CI, restart persistence, signature-tamper checks,
concurrent claim, 3x lease-expiry and UI smoke gates pass.

## Native Go CLI cutline

The native Go CLI now includes these MVP pilot commands:

- `workflo run trigger`: reads the current project policy from the control plane,
  verifies its canonical digest and repository pin, then submits with a stable
  idempotency key. Admission is not execution or a QA pass.
- `workflo worker up`: starts an operator-provisioned, already-enrolled graph
  worker in watch mode. It does not enroll a runner, install dependencies or
  provision KVM.
- `workflo receipt inspect`: verifies the Ed25519 signature of a
  `workflo.probe-receipt.v2` envelope and prints receipt authenticity separately
  from the `VERIFIED`, `UNVERIFIED` or `INCONCLUSIVE` assurance status. Legacy
  v1 UNVERIFIED/INCONCLUSIVE reports remain inspectable, while legacy v1 VERIFIED
  claims are marked INCOMPLETE.

These command implementations remain subject to the native Go test, vet,
formatting and supported-target CI matrix. They do not satisfy the physical
two-host failover qualification, and the demo's ephemeral receipt key is not
a production trust root.
