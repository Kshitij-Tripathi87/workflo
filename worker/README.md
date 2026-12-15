# Workflo runner host

The `worker/` package contains the host-side control client and execution adapters. The
`workflo-dev-docker-runner` command added here is an **opt-in development runner** that
connects the v2 shared-run queue to `DockerPytestHandler`. It is not the strict
production runner.

## Development runner scope

The current adapter supports one explicitly configured project, repository,
pinned policy, local checkout and Docker worker image. It claims one slot and
runs only `python-pytest@1.0.0`. It verifies the assignment signature,
project/policy/image pins, renews and observes the lease, records pytest outcome
and evidence digests, and requests host teardown acknowledgement after
cleanup.

The API returns `strict_eligible: false` for this enrollment. Docker is a
development/CI execution mechanism, not the production isolation boundary.
Production execution remains Firecracker/KVM under ADR-0022. This adapter must
not be enabled in a production environment.

## Install the local workspace packages

Run from the repository root in a dedicated Linux runner environment:

```bash
python -m pip install -e ./packages/workflo-schema
python -m pip install -e ./packages/sandbox-isolation
python -m pip install -e ./packages/sandbox-runtime
python -m pip install -e ./apps/sandbox-executor
python -m pip install -e "./worker[dev-docker]"
```

Build the local worker image. The image ID is the immutable pin used by the
project policy and runner enrollment:

```bash
docker build -f apps/worker-engine/Dockerfile -t workflo-worker:dev .
docker image inspect --format '{{.Id}}' workflo-worker:dev
```

Before continuing, configure the project's v2 runner policy with:
- the exact repository slug used by the local checkout (for example `owner/repository`);
- profile `python-pytest@1.0.0`;
- the image ID printed by `docker image inspect` (the full `sha256:...` value);
- the intended runner pool, queue limit and timeout.

The development runner rejects an assignment whose repository, policy digest,
profile or image does not match these pins.

## Enroll a runner

The enrolling user needs project-management permission. The command prompts for
the owner/admin access token using a hidden input; it never accepts the token as
a command-line argument and never writes it to disk.

The active assignment-signing **public** key must be provided out of band by the
control-plane operator. Supply the matching key ID and 32-byte lowercase-hex
public key. Never copy the control-plane private signing key to the runner.

```bash
workflo-dev-docker-enroll \
  --origin https://control.example.com \
  --org <ORG_UUID> \
  --project <PROJECT_UUID> \
  --state-dir /var/lib/workflo/dev-runner \
  --checkout-root /srv/workflo/checkouts/customer-repository \
  --scratch /var/lib/workflo/dev-runner/scratch \
  --image-ref workflo-worker:dev \
  --assignment-key-id <ACTIVE_ASSIGNMENT_KEY_ID> \
  --assignment-public-key-hex <64_CHARACTER_PUBLIC_KEY_HEX> \
  --capacity 1
```

For a private control-plane certificate, add `--ca /absolute/path/to/ca.pem`. The
state directory must not already exist. Enrollment creates separate runner and
host teardown Ed25519 keypairs, writes the private files with owner-only
permissions, registers the runner against the project's current pinned policy,
and writes `runner.env` with the non-token runtime configuration. The one-time
registration token and admin access token are not persisted.

Keep the state directory outside source checkouts, back it up only according to
your key-management policy, and exclude it from source control. Run enrollment
and the runner under the same OS account: the private key files are checked for
ownership and restrictive permissions when the runner starts.

## Start and use the runner

```bash
set -a
. /var/lib/workflo/dev-runner/runner.env
set +a
workflo-dev-docker-runner
```

The process polls the shared dispatch queue until stopped with Ctrl-C or
SIGTERM. Submit a run from the Workflo Web App or Python CLI using a full,
immutable 40-character commit SHA and the pinned project policy. The runner's
checkout root must already contain that commit. The Web App and CLI should then
show the same canonical run state and pytest summary from the control plane.

## Important execution caveats

- `mount_tmpfs` uses a real host tmpfs only when running on Linux as root.
  Non-root and non-Linux development runs use the explicitly degraded
  filesystem fallback; the receipt must not be described as proving RAM-only
  storage in that case.
- Run the service under a dedicated, controlled host account with only the
  permissions required for Docker and the selected development execution
  mode. If real tmpfs is needed for this development qualification, arrange
  root privileges for that service account before enrollment; do not enroll as
  one user and then start the command with `sudo`, because key ownership is
  deliberately enforced.
- The adapter uses the locally present Docker image and does not pull a
  mutable image tag as part of assignment handling.
- The sandbox test stage is configured without network egress. The source
  checkout and scratch directory are host inputs and must be controlled by the
  runner operator.
- A successful Docker QA run is not a trusted production receipt. The adapter
  remains `strict_eligible=false`, and this work does not qualify KVM, production
  key custody, offline receipt verification, deployment operations or beta
  release.
- Keep the public beta NO-GO until the Firecracker/KVM, receipt-verification,
  operational, privacy and independent security gates are completed.
