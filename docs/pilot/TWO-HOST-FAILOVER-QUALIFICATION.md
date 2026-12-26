# Physical two-host failover qualification

This workflow is an operator-run qualification, not an automatic claim of
cross-host support. It must be configured against two separately provisioned
Linux physical machines and a reachable HTTPS Control Plane.

**Scope boundary:** the test uses a one-node `source-binding` graph to qualify
Control Plane lease recovery, standby claim generation, and stale-primary
fencing across two hosts. It does not execute repository tests or customer code,
and it does not qualify the Docker/OCI or Firecracker/KVM sandbox boundary.
Keep those as separate execution-isolation gates.

## Host enrollment and runner labels

Provision two distinct self-hosted GitHub Actions runners:

- Host A labels: `self-hosted`, `linux`, `x64`, `workflo-host-a`
- Host B labels: `self-hosted`, `linux`, `x64`, `workflo-host-b`

Do not attach both labels to the same machine, VM, container or autoscaling
pool. The labels are an operator-controlled placement boundary; machine-id
fingerprints help detect accidental reuse but do not prove distinct chassis
or hypervisors. Retain the hardware/VM inventory evidence for the two hosts
with the qualification record.

Both machines and the Control Plane must use UTC clocks synchronized
through NTP/chrony; verify the absolute clock offset is below one second on
both hosts before the run. Host A compares its generation-2 observation time
with the Control Plane-issued lease expiry, so unsynchronized clocks invalidate
the timing evidence. Host B's watch duration is measured with a monotonic clock,
not wall-clock subtraction.

Both machines must already be enrolled to the same Workflo organization,
project, pool, profile and image policy. Each runner must have a unique runner
ID, private Ed25519 signing key, and pinned Control Plane assignment public
keyring. The runner service environment must include:

- `WORKFLO_CONTROL_ORIGIN` (HTTPS)
- `WORKFLO_CONTROL_CA_FILE` (when a private CA is used)
- `WORKFLO_ORG_ID`
- `WORKFLO_PROJECT_ID`
- `WORKFLO_RUNNER_ID`
- `WORKFLO_POLICY_DIGEST`
- `WORKFLO_RUNNER_KEY_FILE`
- `WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON`
- `WORKFLO_PYTHON` (optional, if the worker venv is not the system Python)
- `WORKFLO_QUALIFICATION_CHECKOUT_SHA` is injected by the workflow on both hosts;
  it pins each report to the exact commit selected for checkout.
- `WORKFLO_HOST_ID` (SHA-256 of the lowercased 32-character Linux
  `/etc/machine-id`, domain-prefixed with `workflo-two-host-v1:`)

Host A additionally needs `WORKFLO_STANDBY_HOST_ID`,
`WORKFLO_STANDBY_RUNNER_ID`, and `WORKFLO_STANDBY_RUNNER_NAME`.
Host B additionally needs `WORKFLO_PRIMARY_HOST_ID` and
`WORKFLO_PRIMARY_RUNNER_ID`. Host A and B must cross-check the expected
machine-id fingerprints and distinct runner IDs.

Install the graph-worker Python dependencies on both hosts before the run:
`httpx==0.28.1`, `cryptography>=42.0.0`, `pydantic>=2.5.0`, and the
checked-out `worker` and `workflo-schema` source packages. Do not pass runner
private keys or user tokens on command lines.

Create the GitHub Actions Environment `two-host-qualification` in
Repository Settings → Environments. Configure at least one independent
release/security reviewer as a required reviewer, enable prevention of
self-review, disallow bypass of the protection rule, and restrict deployment
branches to `release/mvp-day2-cutline`. Do not allow the workflow author to
self-approve. Restrict who can update `release/mvp-day2-cutline`; a marker-file
push runs candidate code on both persistent self-hosted hosts.

**Fail-closed setup check:** GitHub automatically creates a missing environment
when a workflow references it, but a newly created environment has no
protection rules or secrets. The two host jobs therefore check an
environment-only secret before checkout:
`WORKFLO_TWO_HOST_ENV_GUARD=workflo-two-host-qualification-v1`. Add this exact
secret to the `two-host-qualification` Environment. If the Environment or
secret is absent, the host job exits before checkout or candidate-code
execution. This sentinel confirms the Environment was deliberately provisioned;
it does **not** prove required reviewers are configured. A repository
administrator must verify the reviewer rule in Settings.

Store `WORKFLO_TWO_HOST_SHARED_TOKEN` as an **environment secret** on
`two-host-qualification`, not as a repository-wide secret. Use an
operator-controlled user token with only the project permissions needed to
read policy, admit a run, schedule a graph and inspect it (`projects.read`
and `runs.submit`). This token is used only by the primary qualification
script; the standby host uses its enrolled runner identity. Both host jobs
must pass the configured Environment protection rules and the pre-check
secret guard before checkout or execution begins.

## Run the qualification

From Actions, select `two-host-failover-qualification` and dispatch it on
`release/mvp-day2-cutline`. Supply the full tested commit SHA in
`commit_sha`. All three jobs check out that exact selected commit; both host
scripts record it, and the final evidence join rejects a Host B report from a
different commit. The workflow starts the Host B standby poller and the Host A
three-cycle test concurrently.

Each cycle:
1. Creates a fresh parent run against the currently pinned project policy.
2. Schedules a one-node source-binding graph with Host A as primary and Host B
   as the explicitly authorized standby.
3. Has Host A claim generation 1 and retains its original signed completion.
4. Waits for the 60-second lease to expire and verifies Host B claimed generation
   2, with the original primary history marked `expired`.
5. Replays the original primary completion and requires HTTP 403 or 409.
6. Verifies the standby completion, final graph state `completed`, and generation
   2 history.

The primary and standby jobs upload separate evidence reports. A final
`verify-host-pair-evidence` job downloads both reports and checks that both
were produced from the selected commit, cross-pins machine fingerprints and
runner IDs, matches Host A's expected Host B runner name to Host B's actual
GitHub runner name, checks three distinct graph IDs, and verifies that each
standby claim was observed at or after the primary lease-expiry timestamp.
It also requires completed standby generation 2, stale-primary 403/409
rejection in every cycle, and Host B's measured monotonic 420-second watch window. The
joined verdict is uploaded as `workflo-two-host-pair-verdict`. The workflow
cannot pass unless this final join job passes. Its identity result means
distinct OS machine identities; it does not prove separate physical chassis.
The operator must retain hardware/VM inventory evidence separately.

The reports contain run/attempt/graph IDs, host fingerprints and runner IDs,
lease expiry, both generations, stale-primary HTTP response and final
task/graph states. They contain no auth token or private key.

## Pass criterion

A successful workflow requires **three consecutive cycles** to pass, with
different physical host labels, different machine-id fingerprints and
different runner IDs. Retain both the primary and standby artifacts and the
GitHub Actions run URL. Do not mark the release gate green from the single-
machine `scripts/local_graph_journey.py` journey or from an uploaded report
without the successful workflow result.

## Machine identity values

For each Linux host, derive the configured fingerprint locally (do not send the
raw machine-id):

```sh
python3 -c 'import hashlib,pathlib; v=pathlib.Path("/etc/machine-id").read_text().strip().lower(); print(hashlib.sha256(b"workflo-two-host-v1:"+v.encode()).hexdigest())'
```

Set Host A's `WORKFLO_HOST_ID` to its own fingerprint and
`WORKFLO_STANDBY_HOST_ID` to Host B's fingerprint. Set Host B's
`WORKFLO_HOST_ID` to its own fingerprint and `WORKFLO_PRIMARY_HOST_ID`
to Host A's fingerprint. Set the corresponding primary/standby runner IDs
on both machines. The scripts check these cross-pins and reject duplicate
host fingerprints or runner IDs.

The machine-id hash identifies an OS installation, not physical chassis.
The operator must still verify that the two GitHub runner labels attach to
different physical hosts (and not two VMs or containers on the same machine).

## Triggering before this workflow reaches the default branch

Because this PR is still draft, the manual Actions `workflow_dispatch` option
may not be available from the candidate branch until the workflow exists on
the repository's default branch. Once both self-hosted hosts, labels, runner
keys and the shared token are fully provisioned, opt in from the candidate
branch by adding the marker file:

```sh
mkdir -p scripts/qualification
touch scripts/qualification/QUALIFY_TWO_HOSTS
git add scripts/qualification/QUALIFY_TWO_HOSTS
git commit -m "test(qualification): run physical two-host failover"
git push
```

Only that marker path triggers the push-based qualification. Do not create it
until Host A and Host B are ready; it starts the two self-hosted jobs.
