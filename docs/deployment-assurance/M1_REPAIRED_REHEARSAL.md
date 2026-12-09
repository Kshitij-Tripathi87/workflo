# Approved repaired-candidate rehearsal

**Follow-up:** the previously outstanding local resilience campaign is now
recorded in [M1_LOCAL_RESILIENCE.md](M1_LOCAL_RESILIENCE.md), with eight passing
checks and five customer receipts. The original run and all 45 artifact hashes
below remain unchanged. The resilience items described as unperformed below
refer to this earlier single-run baseline.

9 December 2026. Candidate `905b9b4a208ba747fbdab4560ef9f5f832ace8c1`
completed the actual local deployment-to-receipt workflow. Status:
**LOCAL_INTEGRATION_TESTED / OFFLINE_VERIFIED**. No cloud resources were
provisioned. Action: `act_661b885a4fa54df891299047646a17bd`.

The owner approved this candidate and reset of the sole disposable target to
the approved seed. The retained cluster was not rebuilt. The failed `ab4cbcc`
run and its no-receipt outcome remain [preserved](evidence/customer-sandbox/run-summary.json).

| Check | Actual result and evidence |
| --- | --- |
| Admission | Ed25519 agent enrollment; altered signature 401, wrong image/target 403; identical retry returned the same action. [Summary](evidence/customer-repair905/run-summary.json) |
| Database and dispatch | PostgreSQL **16.16**, non-owner/non-superuser/non-bypass runtime; forced RLS; one completed generation-1 dispatch for the real action; no actions visible without project context. [Facts](evidence/customer-repair905/database-facts.json) |
| Execution and observation | Worker patched the named Deployment; separate observer reported exact immutable update image and ready rollout. [Before](evidence/customer-repair905/before.json), [after](evidence/customer-repair905/after.json), [persisted action](evidence/customer-repair905/api-final-action.json) |
| Image QA | Real producer checked registry manifest, immutable engine image identity and pinned suite; report and signed evidence match the deployed image. [Report](evidence/customer-repair905/qa-report.json), [QA packet](evidence/customer-repair905/qa-packet.json), [evidence](evidence/customer-repair905/signing-evidence.json) |
| Customer signing | Non-dev Vault Transit, non-exportable Ed25519 key, TLS and exact-key sign-only credential. Fresh challenges, wrong-message/key negatives and denied administrative operations passed. [Challenges](evidence/customer-repair905/signer-challenges.json), [policy checks](evidence/customer-repair905/signer-policy-checks-final.json) |
| Receipt | Customer-signed receipt independently verified with networking disabled. Wrong action/image and altered report rejected; API rejected corrupt receipt with 503 while preserving decision. [Results](evidence/customer-repair905/receipt-results.json), [negatives](evidence/customer-repair905/negative-checks.json), [API receipt](evidence/customer-repair905/api-final-receipt.json) |
| Hardened publisher | Additional real signature as dedicated `m1-publisher`, without capabilities or Docker access; bootstrap, storage and API credential reads denied. Offline verification passed. [Boundary proof](evidence/customer-repair905/hardened-publisher.json), [additional receipt](evidence/customer-repair905/receipt-hardened.json) |
| Dashboard | Production build and headless Edge against actual HTTPS API and PostgreSQL; **no intercepted responses**. Verified receipt rendered. Withholding it retained `consistent` while showing receipt unavailability. [Browser results](evidence/customer-repair905/dashboard-results.json), [screenshot](evidence/customer-repair905/dashboard-live.png) |
| Lease security | Existing PostgreSQL integration test: **1 passed, 0 skipped**, covering concurrent admission, replay, project isolation, lease recovery, stale-worker rejection and receipt tampering. Its synthetic test action is separate from the Kubernetes action. [JUnit](evidence/customer-repair905/postgres-lease.xml) |
| Cleanup | Namespace absent; scoped QA sudo rule removed; dedicated services stopped; signer tokens revoked; Vault sealed; named containers stopped. Cluster and sealed storage retained. [Cleanup](evidence/customer-repair905/cleanup.json), [final retirement](evidence/customer-repair905/publisher-retirement.json) |

The first receipt was read by the live dashboard. A subsequent non-root
publisher qualification signed the same retained real deployment evidence,
without another Kubernetes mutation. Both distinct receipt hashes are retained.
The earlier publisher ran as root with capabilities dropped and administrative
paths masked; final review replaced that identity with the dedicated unprivileged
publisher and masked Docker/systemd control sockets. Public Vault TLS certificate
permissions were corrected without granting access to its private key.

Trust enrollments came from the local operator's registration record rather than
worker claims. The receipt public key was exported separately from customer
Transit. Bootstrap data, private keys, bearer tokens, unseal shares and database
credentials stayed in protected WSL storage. Public artifacts were checked
against actual credential values before export. Generic secret-scanner findings
are individually triaged; they are not described as a zero-finding scan.

## Hosted CI

[Control Plane CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48229476708)
passed on `ae739536bf6a39cfac16971ffe65ce1b88ba6720`: **19 focused tests**,
**202 control-plane tests**, Ruff and **34 schemas**. The log explicitly passes
both previously skipped PostgreSQL cases and forced RLS. Application and workflow
paths have no diff from rehearsed `905b9b4`; `ae73953` adds documentation/tooling
and original failure evidence. CI SHA and rehearsed SHA remain separately recorded.

[Worker Engine CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48229477100)
passed: 204 engine tests, 2 gateway tests, 161 worker-host tests with **6 skipped**.
Those skips are not credited as KVM qualification. [Actual selected log lines](evidence/customer-repair905/hosted-ci.json)
retain these results. Historical 424-package/12-PostgreSQL totals in the baseline
record are not fresh rerun counts.

## Remaining boundaries

- Local software Vault uses single-share unseal and `disable_mlock`. HSM custody,
  HA, independent administrator separation and production identity approval remain
  unqualified. This key is customer-sandbox-owned, with no Workflo AWS key required.
- Docker/kind do not establish Firecracker/KVM production isolation. kindnet
  NetworkPolicy enforcement was not established.
- The lease consumer still lives inside the trusted control-plane database
  boundary. A remotely distributed customer worker credential protocol is an
  architecture gap.
- The browser accepts the local rehearsal certificate explicitly. Enterprise
  browser trust distribution was not qualified.
- One repaired complete deployment passed. Three repeated deployments,
  worker-crash recovery against Kubernetes, observer-outage/cutoff behavior and
  an actual failed Kubernetes rollout were not performed in this rerun. Database
  fencing and receipt outage evidence do not substitute for these scenarios.

Do not mark production qualification or PILOT_COMPLETE from this local result.
The [hash manifest](evidence/customer-repair905/SHA256SUMS.json) covers the
reproducible public evidence package.

Final reinspection caught the retained kind node running after WSL reactivation
under its `on-failure` policy. The namespace remained absent. Automatic restart
was disabled on that exact node, which was stopped without rebuilding it.
[Final state](evidence/customer-repair905/final-state.json) records all four
containers stopped with `restart=no`. The earlier cleanup record remains as
the observation made before that additional WSL activation.

[Secret-scan review](evidence/customer-repair905/secret-scan-review.json)
triages the generic matches as public replay identifiers, public-key fingerprints
and artifact hashes. The scanner's nonzero finding exit is retained explicitly.
Recheck the committed package with
`python docs/deployment-assurance/verify_customer_bundle.py`.
