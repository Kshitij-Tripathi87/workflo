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

Run `workflo-graph-worker "$GRAPH_ID"` on each selected runner. This command
pulls one eligible node and exits. Repeat on the second runner after both
inputs complete. A null response means no work was granted. Inspect the graph
before retrying ambiguous responses. The scheduler is pull-driven. There is
no background polling daemon. The graph ID is delivered out of band.

The scheduler accepts an acyclic graph of 1–16 nodes, up to 8 dependencies
per node and one graph per attempt. Each enrolled runner's advisory slots
apply across graphs. They are separate from application execution slots.
Assignments expire after 60 seconds. The next pull can reissue an expired
node up to three generations total. Inspecting the graph projects current
expiry and cancellation. The next claim persists those changes. There is
no automatic reassignment to a different identity. A permanently offline
runner can leave a pending task waiting until the attempt ends.

The server signs the recipient, scope, lease, task and typed upstream results.
Runner requests use the existing single-use signed proof. The server recomputes
the restricted outputs and accepts exact completion retries. Only dependency
records flow to the next task. The small records and their digests are stored
in PostgreSQL. This is an advisory workflow with three allowlisted operations.
It checks metadata bindings only. It does not fetch a commit, execute arbitrary
tools, attest to the runner, perform software QA or issue a trusted receipt.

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
