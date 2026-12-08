# M1 implementation map

The starting revision is `d0e1d39385ea86370a53c0d61f18d2ff052c57b0`, parent `187dcc3d63c5f78fdc44fd8da8f807373ba50e36`, on `impl/m1-verified-evidence` in `org-workflo`. The architecture map, previous evidence and signer tests were already untracked. No tracked changes were present. The repository worktrees, stashes, reflogs and unreachable tree entries yielded no original assurance source or test paths. This milestone uses fresh contracts for the narrow deployment slice authorized by the supplied brief.

| Responsibility | Existing owner | M1 integration |
| --- | --- | --- |
| Canonical contract | workflo-schema contracts and canonical helpers | Add typed deployment intent, exact immutable contract, identity, observation and decision |
| Auth and admission | control plane v2 OAuth and runner security | Reuse operator/project authorization for enrollment, separate signed agent and observer principals |
| Persistence and outbox | control plane PostgreSQL models, migrations, RLS | Add deployment records to the same database and scope policies. Test-run records have incompatible lease and runtime semantics |
| Worker | control plane durable dispatch and customer worker | Add typed leased deployment operation to existing worker package and control-plane persistence |
| Adapter and observer | Customer execution boundary | Separate process credentials for one Kubernetes resource, use independent observation |
| QA and trust | Existing QA runner and M1 signer | Preserve test-run receipt semantics. Require separate artifact binding before crediting QA |
| Console | apps/dashboard | Extend existing surface to read the authoritative action projection |

## M1 wire decision

Use the existing canonical UTF-8 JSON and SHA-256 helpers. Sign the canonical typed intent under a fixed protocol domain. Sign observations under a separate domain. Include version, audience, method and path in typed messages. Commit nonce and action/outbox together. Identical signed retries return the same result while the credential and request remain valid. A reused project idempotency key with a different intent digest conflicts.

Restrict the operation to one exactly identified deployment UID and container, with one image repository and an explicit digest allowlist. Contracts are immutable per version. A project operator registering the contract approves its allowlist and scope. If a contract requires separate per-action approval, reject admission until that workflow exists. Use exact persisted deadlines for observation evaluation. Record QA separately. Required QA with no independently verified image provenance prevents a consistent decision.

Existing receipt v5 encodes a sandbox test run and requires runtime and teardown evidence. Deployment must not synthesize those fields. Deployment receipt qualification requires an explicit typed compatibility decision and a signer able to validate deployment claims independently. Preserve existing receipt versions.

## Implemented entry points

| Stage | File and entry point |
| --- | --- |
| Contracts | `workflo_schema.contracts.assurance` defines intent, versioned policy, signed observation, decisions, evidence and receipt. `export_schemas.py` generates the public JSON schemas. |
| Enrollment and admission | `app.api.deployment_assurance` uses existing operator and evidence scopes. `app.services.deployment_assurance.admit` validates and commits signed requests. |
| Database | `app.db.deployment` registers seven tenant-scoped tables. Existing bootstrap adds them and applies forced RLS. |
| Execution | `app.services.deployment_worker.claim/complete` manages fenced leases. `workflo_worker_host.deployment_adapter.KubernetesDeployment.apply` performs a resource-version-conditional image patch. |
| Observation | `workflo_worker_host.deployment_observer` reads one pinned Deployment and sends signed heartbeats. `app.services.deployment_assurance.ingest` verifies the signature, window and correlation. Existing target owner can observe timeout through the worker's cutoff sweep. |
| Receipt | `sandbox_isolation.deployment_receipt` reuses DSSE framing with a deployment-specific media type and typed canonical payload. The signer composes claims from explicit trust inputs and validates both signed messages before invoking the external signer. Existing v5 verification remains unchanged. |
| Console | `apps/dashboard/app/assurance/page.tsx` reads the scoped action, events and receipt endpoints through the existing API client. |

The deployment worker currently belongs inside the trusted control-plane
service boundary because it uses the runtime database role. The independent
observer uses a read-only Kubernetes credential and a separate Ed25519 key. A
customer-hosted worker credential protocol remains a separate qualification item.
