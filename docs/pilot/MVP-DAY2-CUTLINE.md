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

## Qualification is still required

Run the Linux Control Plane and Worker Engine workflows. Run the standby
recovery journey three consecutive times. The current
`scripts/local_graph_journey.py` uses two worker processes on one machine over
loopback TLS; it does **not** prove two-physical-host operation. A real
two-host demonstration requires two independently provisioned machines with
distinct runner keys connecting to the same control plane.

Record both host identities and runner IDs, graph ID, lease generations,
timestamps, the stale-primary rejection, and separate host logs. Do not mark
the two-host gate green based on the loopback journey.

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
  `workflo.probe-receipt.v1` envelope and prints receipt authenticity separately
  from `VERIFIED`, `UNVERIFIED` or `INCONCLUSIVE` assurance status.

These command implementations remain subject to the native Go test, vet,
formatting and supported-target CI matrix. They do not satisfy the physical
two-host failover qualification, and the demo's ephemeral receipt key is not
a production trust root.
