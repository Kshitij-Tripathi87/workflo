# Distributed advisory tasks and inference cost

Use migration 006 for cost fields and 007 for the project-scoped graph table.
Run the normal owner bootstrap, apply the runtime grants from Control Plane CI
and verify the restricted startup probe before serving requests. Earlier
binaries cannot account for new charges. Stop inference admission and drain
in-flight calls before switching versions. Never mix old and new writers.

## Schedule and inspect

A Developer with a grant for the selected project can submit a graph for a
ready or leased attempt. Use runner UUIDs enrolled in that project's pinned
pool with the matching image and profile. Save the following as graph.json
with your runner IDs substituted.

```json
{
  "schema_version": "2",
  "nodes": [
    {"name":"source","kind":"source-binding","runner_id":"11111111-1111-4111-8111-111111111111"},
    {"name":"policy","kind":"policy-binding","runner_id":"22222222-2222-4222-8222-222222222222"},
    {"name":"review","kind":"review","runner_id":"22222222-2222-4222-8222-222222222222","needs":["source","policy"]}
  ]
}
```

Use the Python CLI with a secure WORKFLO_SHARED_TOKEN and an HTTPS origin.
Keep the same UUID in KEY on retry. Capture the returned id as GRAPH_ID.

```sh
workflo shared --origin "$ORIGIN" --org "$ORG" --project "$PROJECT" schedule "$RUN_ID" --graph graph.json --key "$KEY"
workflo shared --origin "$ORIGIN" --org "$ORG" --project "$PROJECT" graph "$GRAPH_ID"
```

Install the host package with its graph extra. Each worker needs only its own
WORKFLO_RUNNER_KEY_FILE (absolute, private hex key), WORKFLO_RUNNER_ID,
WORKFLO_PROJECT_ID, WORKFLO_ORG_ID, WORKFLO_POLICY_DIGEST,
WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON and WORKFLO_CONTROL_ORIGIN. For private
TLS roots set WORKFLO_CONTROL_CA_FILE. Do not pass any host teardown key,
model credential or user token to the worker.

### Dispatch and standby

Start `workflo-graph-worker --watch` under an operator-managed service on
each enrolled host. It discovers ready work under its pinned organization,
project and policy, processes one task at a time and polls every three seconds
when idle. Transport failures back off to 30 seconds. Authentication or access
denial exits the process. Use `--next` for one discovery cycle, or supply a
graph UUID for a targeted pull. Null means no claim. A worker only takes
tasks for which its identity was explicitly selected. See the graph history
after ambiguous responses. The service must be started by the operator.

To allow failover, add a top-level `"standby": "<enrolled runner UUID>"`
to graph.json. This authorizes that runner for **every node**, including
dependent results. After 60 seconds from graph creation the standby can
compete with the primary for any ready task. An expired lease also allows
takeover. A live lease cannot be preempted. The first eligible claimant wins
under a database lock. Unselected workers never inherit work. If no eligible
worker polls, tasks can remain pending until the parent attempt ends.

Graphs support 1–16 nodes, 8 dependencies each and one graph per attempt.
Graph slots are separate from application execution slots. Each lease lasts
60 seconds with at most three generations. New leases bind the recipient,
project, run, attempt, inputs and generation. Inspection projects cancellation
and expiry. A subsequent claim persists the updated state.

In the shared dashboard open **Runs → Run timeline → Task graph**. A Developer
can schedule source and policy checks followed by review. Supply enrolled
runner UUIDs and optionally a staged JSON digest. Expand tasks to inspect
dependencies, lease recipients, outcomes and result digests. The dashboard
lists the three most recent graphs for a run. Use the CLI for custom DAGs.

### Staged JSON task

On POSIX hosts set `WORKFLO_GRAPH_INPUT_DIR` to an absolute, operator-managed
directory dedicated to this project and policy. Provision identical files on
all intended recipients. Name each file by its lowercase SHA-256 hex digest
without the prefix. Keep the directory read-only to the worker and separate
from keys, source trees and user uploads. Do not stage secrets. Example node
with a placeholder digest to replace before use:

```json
{"name":"manifest","kind":"json-manifest","runner_id":"11111111-1111-4111-8111-111111111111","input_digest":"sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
```

Add `manifest` to the review dependencies. The worker checks the digest and
parses a UTF-8 JSON object of up to 256 KiB. Malformed JSON or a non-object
reports a negative check that propagates to review. Missing, oversized,
symlinked or mismatched inputs leave the lease to expire. Only the signed
request containing the observation crosses the boundary. The coordinator
can recompute metadata checks and bind the report to the ticket but cannot
independently establish that a runner parsed the file. Graph completion
means tasks reported, even if some checks failed. The file has no proven
commit provenance. There is no guest execution, QA authority or trust upgrade.

## Financial accounting

Configure the upstream model, INFERENCE_MONTHLY_LIMIT_NUSD and INFERENCE_PRICE.
The following is a synthetic configuration example. Replace the provider,
revision, model and rates with your own approved contract before enabling
inference. Rates are integer billionths of a US dollar per token. For example,
USD 1 per million input tokens is 1000 nanoUSD per input token.

```sh
export INFERENCE_MONTHLY_LIMIT_NUSD=25000000000
export INFERENCE_PRICE='{"provider":"example","revision":"fixture-v1","model":"fixture-model","input_nusd":1000,"output_nusd":3000}'
```

Production rejects inference with absent pricing or limits. Existing unpriced
organization-month history blocks enabling paid calls until reconciled or
the next UTC month. Development can remain explicitly unpriced by leaving
both fields unset. The usage endpoint reports null monetary totals in that
case. A price snapshot is saved per request. A reservation uses the larger
rate times the token allowance. Known usage uses each token category's
snapshot rate. Missing usage and expired reservations charge the estimate.
Check /v1/inference/usage for organization totals and the authenticated
project's status groups. Estimated costs are distinct from settled usage.
This ledger covers standard input and output only. It does not reconcile
provider invoices, discounts, cache tiers, taxes, or currency conversion.
An upstream overage can exceed the reservation. The ledger records it and
blocks further admission above the cap. Set a provider-side hard limit too.
