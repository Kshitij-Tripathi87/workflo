# Workflo production closure · 14 December 2026

Current decision is NO-GO. PR #130 at d17692c912a3d06bef2db04573ff4ecd3e1dcaca is a draft local integration milestone. Six PR workflows succeeded. The mission inspects admission consistency through one immutable profile. It does not run the customer's tests.

## Immediate remediation

The API now depends on workflo-worker. Its Dockerfile did not copy or install apps/worker-engine and workflo-ai-integration. Add those dependencies in the same order used by CI. Build and boot the resulting image on a machine with Docker before accepting the container path.

The local launcher omitted apps/worker-engine/src from its explicit Python path. Add that path and test a registry import in a child process with user packages disabled. The child must use the checkout runtime without an editable worker installation.

Current local results on the PR head plus these fixes are six launcher tests and 41 mission tests passed, zero failed or skipped. Ruff checks passed. The new launcher test failed before the change. No Docker or Podman executable is available in this environment, so image build and startup remain NOT_RUN. No browser or PostgreSQL regression was rerun for this small startup patch. Day 3 counts remain reported evidence from its earlier environment.

## Ordered delivery tasks

Each task needs an exact source and configuration revision, runnable commands, environment, exit codes, pass/fail/skip totals, artifact digests and reviewer disposition. Failed or missing prerequisites keep the task open.

| Order | Task | Concrete exit gate | Dependency |
|---|---|---|---|
| 1 | Review Day 3 and close startup packaging | Independent code review of mission authorization, budgets, grants, RLS and failure recovery. Clean source launcher works without an editable worker install. API image builds, migrates and boots with real PostgreSQL, Redis and session database. | Independent review owner and Docker host |
| 2 | Make the Day 3 packet reproducible | Add activity.jsonl to checksums. Replace references to absent scratch scripts in commands.log with retained scripts or complete commands. Capture restart before/after artifacts and compare the same database and tenant scope. Review evidence against final CI-fix SHA. | PR #130 review |
| 3 | Complete bounded mission qualification | Golden cases and policy negatives for altered plan/profile/grants, expired grant, budget exhaustion, two simultaneous identical submissions, cancellation and process interruption. Completed mission must leave parent execution/QA/trust unchanged. Define and test recovery for interruption during execution and artifact persistence. | Stable mission API |
| 4 | Validate participant capacity | Isolated 12-account Owner/Admin/Lead/Developer/Reviewer scenarios across multiple tenants. Test grant and membership revocation, retry, same-IP quota behavior, expiry and restart persistence with real browser and database. Record latency and error counts against an agreed workload. | Tasks 1–3 |
| 5 | Resolve pre-authentication security | Issue reviewed SEC04-08 design after owner decisions. Remove key enumeration, review pre-tenant table access and grants, test adversarial runtime access and pooled context reuse. Map CP001-A requirements to PostgreSQL results and independent review. | Approved design and named reviewer |
| 6 | Finish auth clients and operational defaults | Go canonical auth migration with cross-process refresh lock. Inventory Python, Action and packaged consumers. Keep legacy routes while supported clients depend on them. Approve and test explicit posture/default rule and inference privacy policy. | CP001-A matrix and owner decisions |
| 7 | Execute an actual application on the approved runner | Acquire exact source, run approved checks, capture structured results and artifact digests. Prove failure, timeout, stale lease and cancellation paths. UI shows the actual source and outcome. | Runner host authorization and approved execution contract |
| 8 | Qualify strict isolation and receipts | Fresh Firecracker/KVM guest, pinned runtime, authenticated assignment/channel, independent host teardown, isolated signer and offline verifier. Accept valid evidence and reject tampering, wrong keys, source and missing teardown. | Dedicated authorized KVM host/admin and key custody |
| 9 | Recover the deployed topology | Authorized real ingress/TLS, shared quotas, Redis persistence/failover, off-host and point-in-time restore, key recovery, actual alert acknowledgement and compatible rollback. Meet approved RPO/RTO. | Infrastructure administrator and target environment |
| 10 | Package and rehearse the candidate | Windows EXE/MSI and macOS DMG from the accepted source. Native clean install, upgrade/restart/uninstall, Windows signing and macOS signing/notarization, checksums, provenance and owner workflow rehearsal. | Native hosts, signing identities and qualified backend |
| 11 | Release decision | Signed closure of blocking findings, all relevant regressions, operator and product acceptance. Explicit authorization for merge, deployment and GitHub release publication. | All preceding gates |

Tasks 3 and 4 are the next product work. Infrastructure preparation and independent review can proceed concurrently with one implementation writer. Do not add a second mission system or expand agent tools while these gates remain open.

## Evidence reviewed in this pass

The 12 listed Day 3 SHA256SUMS entries verify. activity.jsonl exists but is absent from the list. The checked-in commands log refers to reset_wsl_db.sh, run_day3_control.sh, run_day3_agent.sh, run_day3_schema.sh, start_launcher.sh, run_journey.sh, verify_restart.sh and build_evidence.py without retaining those exact scripts in the packet. These are reproducibility gaps. The packet reports successful PostgreSQL restart and a recompiled plan digest, but this pass did not repeat those exercises.

The source uses project-context RLS. Its scope remains application-bug isolation. CPU, memory and disk ceilings are not measured or enforced by the local mission. Whole-record recomputation can forge unsigned local consistency records. Neither a completed mission nor green CI is sufficient evidence of application QA or trusted execution.

## Owners and release authority

Independent human reviewer and infrastructure administrator remain pending. Repository ownership does not assign either role. KVM host authorization, signing identities, recovery targets and production environment access remain external dependencies. No merge, deployment, released installer or production credential change is authorized by this document.
