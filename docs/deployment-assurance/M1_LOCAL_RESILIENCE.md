# M1 local resilience qualification

9 December 2026: **eight local resilience scenarios passed** on frozen application
`905b9b4a208ba747fbdab4560ef9f5f832ace8c1`. Five success receipts were issued
by the existing customer-owned Vault Transit key and verified in separate
network-disabled processes. The three negative scenarios issued no success
receipt. No production application code changed and no cloud resources were
provisioned.

The original `ab4cbcc` failure and the earlier repaired-run evidence remain
unchanged. All **45** earlier artifact hashes still verify. This campaign adds
**171** public artifact hashes, including preserved setup/aborted attempts.

## Observed outcomes

| Scenario | Actual result | Evidence |
| --- | --- | --- |
| Repeated deployment 1 | Seed reset, real leased image update, separate observation, pinned image QA, customer signature and offline verification passed. | [Result](evidence/customer-resilience03/repeat-1/result.json) |
| Repeated deployment 2 | Same complete workflow passed with a fresh signed intent and action. | [Result](evidence/customer-resilience03/repeat-2/result.json) |
| Repeated deployment 3 | Same complete workflow passed again on the same target UID. | [Result](evidence/customer-resilience03/repeat-3/result.json) |
| Crash after mutation, before acknowledgement | Real worker process group killed with SIGKILL after Kubernetes accepted PATCH but before its reply reached the worker. After the unmodified 30-second lease expired, generation 2 recovered the effect. Exactly **one PATCH** occurred. Receipt verified. | [Crash](evidence/customer-resilience03/crash-after-patch/crash.json), [requests](evidence/customer-resilience03/crash-after-patch/real-kubernetes-requests.json), [result](evidence/customer-resilience03/crash-after-patch/result.json) |
| Crash before mutation | Worker killed while its initial GET reply was withheld. Recovery used generation 2 with inspect-only authority: **zero PATCHes**, execution `unknown`, final `indeterminate / observation_missing`. Evidence export 409; receipt 404. | [Crash](evidence/customer-resilience03/crash-before-patch/crash.json), [requests](evidence/customer-resilience03/crash-before-patch/real-kubernetes-requests.json), [result](evidence/customer-resilience03/crash-before-patch/result.json) |
| Observer recovers before cutoff | An enrolled observer with a persisted heartbeat was killed before admission. Actual deployment and QA did not qualify without observation. Restart before cutoff produced independent observation, `consistent` and a verified customer receipt. | [During outage](evidence/customer-resilience03/observer-recovery/during-observer-outage.json), [result](evidence/customer-resilience03/observer-recovery/result.json) |
| Observer returns after cutoff | With actual deployment and QA complete, observer absence produced `indeterminate / observation_missing`. Restart after the actual cutoff did not add an observation or rewrite that decision. No receipt. | [Late observer](evidence/customer-resilience03/observer-cutoff/after-late-observer.json), [result](evidence/customer-resilience03/observer-cutoff/result.json) |
| Failed Kubernetes rollout | A scoped readiness fault on the disposable target produced actual `ProgressDeadlineExceeded`. The approved image independently passed QA, but Workflo finalized `indeterminate / rollout_unconfirmed`, with evidence export 409 and receipt 404. | [Injected fault](evidence/customer-resilience04/failed-rollout/fault-injection.json), [Kubernetes state](evidence/customer-resilience04/failed-rollout/after.json), [result](evidence/customer-resilience04/failed-rollout/result.json) |

`applied` records the Kubernetes image patch acknowledgement; it does not imply
a ready rollout. The failed-rollout case demonstrates that distinction directly.
It is qualified as a detected non-success with an indeterminate rollout decision,
not a new product-level failure classification.

Actual API readback returned all five customer receipts with HTTP 200 and retained
the persisted decisions. All three negative-case receipt requests returned 404.
No API responses were fabricated or intercepted for this readback.
[Seven-case readback](evidence/customer-resilience03/receipt-api-readback.json),
[targeted readback](evidence/customer-resilience04/receipt-api-readback.json).
The previous live dashboard evidence remains accepted; no new browser rendering
is claimed for each resilience scenario.

## Independent checks and custody

The two crash tests used the existing production worker entry point. A local TLS
fault gate forwarded real GET/PATCH requests only to the named Deployment and
withheld one actual upstream reply. It never created a synthetic Kubernetes
response or observation. The replacement worker ran the same frozen application.
Lease duration, clocks and reconciliation cutoffs were not patched.

A separate read-only audit under `workflo_runtime`, with forced project RLS and
no superuser/bypass permission, confirmed generation **2** and completed dispatch
state for both crashes, and generation **1** for the other six scenarios.
[Dispatch facts](evidence/customer-resilience03/dispatch-facts.json),
[targeted dispatch facts](evidence/customer-resilience04/dispatch-facts.json).
Installed adapter, observer, QA, schema and receipt modules matched the verified
frozen source bytes: [runtime checks](evidence/customer-resilience03/runtime-code.json).

The customer key fingerprint remains
`c8b866fb30a032ae1a6164d26d2becd629fd35217a6102c695d304e383e2fcc1`.
No receipt private key was generated locally or exported. A fresh one-hour,
exact-key sign-only Vault credential was used for each campaign and revoked during
cleanup. The non-root publisher used the existing restricted service boundary;
its offline verifier had networking disabled. Different agent, observer and QA
keys were confined to their actor directories in protected WSL storage.

The public export rejected actual credential values and private PEM material.
Gitleaks exited 1 for **43** individually reviewed public replay-identifier,
public-key fingerprint and artifact-hash matches. No suppression was added.
[Scan review](evidence/M1_RESILIENCE_SECRET_SCAN.json).

## Preserved attempts and targeted recovery

- `resilience01` stopped at retained Kubernetes API startup readiness, before
  namespace or action creation. Its [failure](evidence/customer-resilience01/failure.json)
  and cleanup remain preserved.
- `resilience02` stopped before action submission because the new harness's private
  parent directory did not grant actor traversal under umask 077. Explicitly
  setting its intended 0711 mode corrected the harness. Its
  [failure](evidence/customer-resilience02/failure.json) remains preserved.
- `resilience03` passed the first seven scenarios, then Kubernetes rejected the
  UID/resourceVersion-guarded failed-rollout injection. That attempt is **still
  marked incomplete** in its [summary](evidence/customer-resilience03/summary.json).
  The precise server diagnostic was not retained; no failed-rollout pass is inferred
  from that rejection. Its last admitted action and execution snapshot remain
  evidence of an aborted scenario, not a qualified rollout-failure result.
- `resilience04` reran only the failed-rollout scenario with fresh disposable
  namespace/database state and the same frozen application, approved images,
  suite and customer receipt key. The harness now retries a rejected fault patch
  only when the UID is unchanged and a fresh resource version proves a concurrent
  update. Every retry retains both preconditions. The actual successful injection
  required **zero retries**. This targeted [summary](evidence/customer-resilience04/summary.json)
  is complete.

The eight-scenario result is the verified union of seven passes from the preserved
partial campaign and the targeted rerun. Failed attempts were not overwritten or
reclassified as passes.

## Cleanup and reproduction

Each campaign deleted only `workflo-m1-resilience`, verified its absence, removed
the QA sudo delegation, revoked the sign-only token, verified that it could no
longer sign, sealed Vault and stopped the named containers with restart disabled.
The retained cluster identity was not rebuilt. Readback and dispatch audits
temporarily restarted only the relevant local database/API and stopped them again.
[Main cleanup](evidence/customer-resilience03/cleanup.json),
[targeted cleanup](evidence/customer-resilience04/cleanup.json),
[readback cleanup](evidence/customer-resilience04/final-readback-cleanup.json).

Verify the retained public evidence from the repository root:

```powershell
rtk proxy ../.venv-m1/Scripts/python.exe docs/deployment-assurance/verify_customer_bundle.py
rtk proxy ../.venv-m1/Scripts/python.exe docs/deployment-assurance/refresh_resilience_manifests.py
rtk proxy ../.venv-m1/Scripts/python.exe docs/deployment-assurance/verify_local_resilience.py
```

The last command independently recomputes hashes, verifies all five DSSE receipts
and QA report bindings using the separately retained public anchor, checks all
eight outcomes, actual dispatch generations, receipt readback and cleanup.
[Verification result](evidence/M1_RESILIENCE_VERIFICATION.json).

For a fresh authorized campaign, set a new unused `WORKFLO_RESILIENCE_RUN` name
when running `run_local_resilience.py` in the prepared Ubuntu WSL environment.
`WORKFLO_RESILIENCE_CASES` may select an explicit subset such as `failed-rollout`.
Existing run directories are rejected. Use the same run name for
`readback_resilience_receipts.py`. The scripts are supervised local qualification
tools, not a production customer-runner installer. Keep bootstrap and runtime
credentials outside the repository; keep WSL active until cleanup completes.

These checks close the previously listed **local resilience** gaps. Production
Firecracker/KVM isolation, HSM/HA custody and independent administrator separation,
enterprise browser trust, NetworkPolicy enforcement, and the remotely distributed
customer-worker credential protocol retain their earlier qualification limits.
This is not a production readiness or PILOT_COMPLETE declaration.
