# Workflo production closure · 14 December 2026

Current decision is NO-GO. PR #130 at d17692c912a3d06bef2db04573ff4ecd3e1dcaca is a draft local integration milestone. Six PR workflows succeeded. The mission inspects admission consistency through one immutable profile. It does not run the customer's tests.

## Implementation update

[Mission reliability evidence](evidence/MISSION-RELIABILITY/REPORT.md) covers the exact code at caf295d72166e7781c2ceee9a38a2248e9924c47. The launcher loads the checkout runtime. The API image dependency list was updated but image startup remains untested. The Day 3 checksum file now includes the activity stream. A retained test harness replaces the need for private scripts for the current PostgreSQL and browser checks. Historical Day 3 commands remain unchanged.

Concurrent replay, manual retry after a lost response, request cancellation, evidence write interruption and graceful process restart are covered locally. Twelve synthetic accounts exercised the mission API in two tenants. Two browser accounts completed the restart workflow. Production capacity, hard-crash recovery and security approval remain open.

## Next acceptance sequence

1. Run the image build and boot checks with an actual Docker host. Exercise process death between file publication and database commit. Detect and reconcile orphan files without exposing them as verified evidence.
2. Repeat the five-role workload through real ingress with separate browser sessions. Verify membership removal, session expiry and the complete quota window. Record workload, latency and errors.
3. Require approved independent review and infrastructure ownership before external access. Close the pre-authentication and identity review items below. Keep KVM, receipt custody, operational recovery and native installer acceptance as separate gates.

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
