# Native Workflo CLI — MVP pilot

The Go CLI provides OAuth device authentication, control-plane health inspection,
policy-pinned run admission, an operator-started graph worker, and read-only
inspection of signed independent-probe receipts.

## Authenticate and trigger a run

```sh
workflo auth login
workflo run trigger \
  --org <organization-uuid> \
  --project <project-uuid> \
  --repo https://github.com/acme/checkout-api \
  --ref <full-40-character-commit-sha> \
  --key <stable-idempotency-uuid>
```

The CLI refreshes the OAuth session through the native OS credential vault,
reads the project's current policy, verifies its canonical digest, checks that
the requested repository matches the policy, and submits the run with the
provided idempotency key. It does not accept a caller-supplied policy digest.
On an unconfirmed network result, retry with the **same** `--key`; the CLI
does not automatically replay a submission. Admission does not mean execution
or a QA pass.

## Start an already-enrolled graph worker

Provision these environment values through the host's secret manager or
operator-controlled service configuration; do not put private keys in command
arguments, shell history, or shared dotenv files:

- `WORKFLO_CONTROL_ORIGIN`
- `WORKFLO_ORG_ID`
- `WORKFLO_PROJECT_ID`
- `WORKFLO_RUNNER_ID`
- `WORKFLO_POLICY_DIGEST`
- `WORKFLO_RUNNER_KEY_FILE` (absolute path to a 32-byte Ed25519 private key encoded as hex)
- `WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON` (pinned key-id to 32-byte public-key hex map)

Optional: `WORKFLO_CONTROL_CA_FILE`, `WORKFLO_GRAPH_INPUT_DIR`,
`WORKFLO_PYTHON`.

Then run:

```sh
workflo worker up --dry-run
workflo worker up
```

This starts `python -m workflo_worker_host.agent_graph --watch`. It starts
only the bounded graph-task consumer; it does not enroll a runner, install
packages, provision a VM, execute arbitrary shell commands, or establish
Firecracker/KVM isolation. On POSIX the private-key file must be owner-only
(0600); Windows deployments require an equivalent restrictive ACL.

## Inspect an independent probe receipt

```sh
workflo receipt inspect artifacts/probe-receipt.json \
  --pubkey artifacts/probe-receipt-public.pem
```

The command supports the `workflo.probe-receipt.v1` Ed25519 envelope. It checks
the public-key fingerprint, signature, required fields and consistency between
the assurance status and recorded violations. It prints authenticity and
assurance separately. A receipt may be authentic while its assurance status
is `UNVERIFIED` or `INCONCLUSIVE`; authenticity is not proof that an
application or release is correct. The demo's generated key is ephemeral and
is not a production trust root.

The existing `auth`, `doctor` and offline `run --dry-run` commands remain.
The CLI does not enroll/revoke hosts, provision KVM, or prove two-host failover.
