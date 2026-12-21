# Workflo: Final Plan, Customers, Security and Scale

Prepared 20 December 2026. Based on the repository at `sprint/five-day-product` (`8ff3f12`), the MVP architecture document and a short scan of the competitive landscape. Durations are my estimates and depend on how many people and coding agents are working. Nothing here is a commitment.

## 1. Bottom line

- **The idea is sound and the market is moving fast.** Code written by AI agents needs proof, not just review, and several teams are building toward that.
- **You are not first.** Qodo has raised money specifically for code verification, an open-source project called Software Factory already re-checks pull requests in network-isolated containers with exact-commit approval, FetchSandbox produces before-and-after proof receipts for AI fixes, and GitHub made Copilot sandboxing generally available. Your wedge has to be sharper than “we verify AI pull requests”.
- **Your real differentiator is independent verifiability.** A signed receipt that a third party can check offline, backed by a customer-controlled runner, a proven teardown and an evidence ledger. Most competitors ask you to trust their dashboard. You ask the customer to verify a file.
- **That differentiator is only worth something once it is true.** Today the runner is development-grade, production isolation is unqualified, and the repo’s own status is production NO-GO. Selling “verifiable trust” before Gate B passes would damage the one thing you are selling.
- **Recommendation:** finish a small, honest, working product, put it in front of three to five design partners with the trust level clearly labelled, and use those pilots to prove demand before spending effort on enterprise compliance.

## 2. The final implementation plan

Six gates. Each has an exit test, and nothing moves to the next gate on a promise.

### Gate 0: Stabilise and close the P0s (now)

What is already true: a working local workspace, real authentication, PostgreSQL-backed admission, idempotent runs, immutable policy pinning, a `/v2` runner API, a ToolGateway and a local admission agent.

To do:

- Produce the evidence packet and independent review for the token-lifecycle work (CP001-A).
- Fix API-key lookup (SEC-08) and the six tables without row-level security (SEC-04), using the lookup-function design in the drafted contract. Remember this protects against application bugs, not against SQL injection, and say so.
- Make production mode fail closed (HARD-01).
- Run the Compose path on a machine with Docker, so the self-hosted install is proven rather than assumed.
- Merge the sprint branch to `main` after review, so `main` stops being stale.
- Resolve the writer designation once, in one document.

Exit test: a clean checkout passes the full suite with zero unexplained failures, PostgreSQL negative tests pass with no skips, and an independent reviewer signs off on the exact commit.

### Gate 1: A real run loop, honestly labelled (about 2 to 4 weeks)

Goal: a developer opens a pull request and gets a real verification result.

- GitHub Action to control plane: a run for the exact head commit, idempotent, with the result reported as a commit status (not the Checks API, which needs a GitHub App).
- The development runner executes the repository’s own tests and the fixed probes, produces evidence and a QA classification, and returns a **development-only** receipt.
- Deterministic agent runtime: Mission Supervisor, profile registry, capability grants, budgets, and the ToolGateway fixes (redirect revalidation, bounded hashing).
- Dashboard Runs detail with four separate badges: execution, QA, trust, receipt. Missing evidence shows as missing, never as a pass.
- `workflo verify` works offline on the receipts produced.

Exit test: a real repository, a real pull request, a result in under a few minutes, a receipt that verifies offline, and a tampered receipt that fails.

### Gate 2: Trust qualification (gated by hardware and reviews)

- Guest identity and an authenticated host-to-guest handshake (DS-04-A), and real assignment-signature verification (DS-04-A2).
- An owner-authorised KVM host, then Gate B: real Firecracker boot, isolation, resource enforcement and independently verified teardown.
- M1 interface approved after reconciling the existing `/v2` code; ADR-0015 to ADR-0020 ratified individually.
- Move the CLI to `/v1/auth/*` (CP001-B), then retire the legacy routes (CP001-C) after the observation window.
- External security review of the isolation boundary and the receipt format.

Exit test: M1-01 to M1-15 pass on real hardware with independently reviewed evidence. Only then may a receipt say “strict isolation”.

### Gate 3: Design-partner pilot (can start during Gate 2)

- Three to five customers on a **customer-controlled runner**. Until Gate 2 passes, be explicit that trust is development-only, and sell the policy gate and evidence trail rather than isolation guarantees.
- Weekly review with each partner. Track time to first verified run, runs per week, how many pull requests are gated, and what the partner would pay.
- No merge or deploy automation. Verification only.

Exit test: at least two partners use it weekly without being chased, and at least one agrees to a paid continuation.

### Gate 4: Enterprise readiness

See section 4. Start only after Gate 3 shows demand, because compliance work is expensive and the product will change.

### Gate 5: Scale

See section 5. Build against measured load from the pilots, not imagined load.

## 3. How to get customers

### Who first

Your architecture document already names the buyer: a CTO, VP Engineering, Head of Platform or engineering lead at an **AI-native B2B SaaS company**, with a platform or developer-productivity engineer as the champion. Environment: GitHub, Python and TypeScript, customer-owned Linux runners. Keep that. Do not widen it yet.

A second wedge worth testing in discovery calls (this is my hypothesis, not a finding): **regulated or audit-heavy teams** such as fintech and healthtech, who must show auditors evidence that changes were verified. A signed, offline-verifiable receipt per change is directly useful as audit evidence. Test it with ten conversations before building anything for it.

### The pitch that survives the competition

Not “we test AI code”. Instead: **“Every change gets a receipt your auditor, your customer or your own security team can verify without trusting us: what ran, on which exact commit, under which policy, with the environment proven destroyed.”** Lead with proof and verifiability. Never claim the code is secure or correct; your own documents say a receipt proves scope, identity and observations, not the absence of defects. Keep that honesty, because it is also your credibility.

### The motion

1. **Founder-led design partners first.** Build a list of 50 AI-native companies using coding agents. Message the platform engineer, not the CEO. Offer a free pilot with hands-on setup in exchange for weekly feedback and a reference. Aim for 20 conversations to get 5 pilots.
2. **Make the first five minutes work.** One install command or one GitHub Action step, a run on the next pull request, and a receipt they can verify themselves. Target: first verified run in under 30 minutes. If setup is slow, nothing else matters.
3. **Open the verifier.** Publish the receipt verifier and the schema as open source, plus a public page where anyone can paste a receipt and check it. Trust infrastructure that cannot be inspected will not be trusted.
4. **Publish evidence, not claims.** Write up your isolation tests, your threat model and your red-team results, including what failed. Engineers trust honest failure reports.
5. **Distribution surfaces.** GitHub Marketplace listing for the Action, short demos showing a tampered receipt failing verification, posts in the places platform engineers read, and integrations with the popular coding agents once the API is stable.
6. **Convert pilots to paid.** Hypotheses to test, not decisions: a free tier for individuals and open source, a team plan priced per active repository or per verified run, and an enterprise plan with self-hosted runners, SSO and support. Let pilot willingness-to-pay set the price.

### What to stop for now

Pause the marketing 3D site, the 40-second ad, the voice assistant and the DataHub work until pilots exist. They do not move a design partner. A plain two-page site with a demo button is enough.

### What to measure

- Discovery calls per week and pilots started.
- Time to first verified run.
- Weekly active repositories and the share of pull requests gated.
- Receipts verified by someone other than you.
- Pilot-to-paid conversion and the reasons for every loss.

## 4. Making it enterprise-grade secure

Enterprise security is a set of provable controls, not a feeling. The strongest enterprise answer you have is architectural: **the customer’s source never leaves their environment** (customer-controlled runner, host-only credentials, no model hosted by you). Keep that as the headline.

### Layer by layer

**Isolation**

- Production runs only in a Firecracker microVM per attempt, with no fallback to containers. Development runs stay labelled development-only.
- Authenticated host-to-guest handshake, narrow host API, deny-all guest networking, independent teardown verification.
- Treat hostile repositories as the normal case. A container is not a hard boundary against hostile code.

**Tenancy and data**

- Finish RLS coverage and state its limit honestly. For stronger guarantees, plan per-tenant database roles or signed tenant context.
- Envelope encryption per organisation with a KMS-backed master key rather than a static key.
- Retention, deletion and export controls per organisation.

**Identity and access**

- SSO (SAML and OIDC), SCIM provisioning, role-based access with least privilege, API keys with scopes and expiry, and short-lived runner credentials.
- Enforce one authentication surface (`/v1/auth/*`) and retire the duplicate.

**Keys and receipts**

- Move signing keys into a KMS or HSM with rotation and a documented revocation process. Currently `keygen` prints a private key to stderr, which is fine for development only.
- Consider a transparency log for receipts, so a signer cannot quietly rewrite history.
- Separate the assignment key from the receipt key.

**Supply chain**

- Signed releases with provenance (SLSA-style), a software bill of materials, pinned and scanned dependencies, and reproducible builds where feasible. A verification product with an unverifiable supply chain is an easy story for a critic.

**Operations**

- Audit log with export to the customer’s SIEM, structured logging that never contains tokens, rate limiting, backups with tested restore, an incident-response runbook, and a status page.

**Assurance**

- Independent penetration test of the control plane and, separately, of the isolation boundary. A public vulnerability-disclosure policy, then a small bounty.
- **SOC 2:** start readiness after Gate 3. Type I is achievable in a few months with a compliance platform; Type II needs an observation period (commonly several months to a year). ISO 27001 later if buyers ask. If you handle personal data of people in India, plan for the Digital Personal Data Protection Act; for EU customers, a data processing agreement and a clear sub-processor list.
- Sign no enterprise contract that promises controls you have not built. Use a security questionnaire answer bank, and keep it true.

### The order I would do it in

1. SEC-08 and RLS gaps, HARD-01, fail-closed defaults.
2. KMS-backed keys and key rotation.
3. Gate B and the independent isolation review.
4. SSO and audit export (the two things enterprises ask for first).
5. Penetration test, then SOC 2 readiness.

## 5. Making it work at large scale

Do not build for a million runs before you have a thousand. But choose structures now that do not trap you later. The architecture already makes good choices: PostgreSQL as the system of record, a transactional outbox, leases with fencing, idempotent admission, append-only events, and no Kafka in the MVP.

### Design for scale

- **Work distribution.** Claim work from the outbox with `FOR UPDATE SKIP LOCKED`, short leases with heartbeats and attempt fencing (already designed). Make the claim path cheap and index-backed.
- **Fairness and protection.** Per-organisation quotas and weighted fair scheduling so one noisy tenant cannot starve others. Admission-time limits and back-pressure with clear “queued because” reasons. Rate limits per organisation and caller.
- **Runners scale on the customer’s side.** Customer-controlled runner pools mean you do not carry their compute. Give them runner-pool management (enrol, drain, rotate, revoke) and capacity signals, and let them autoscale by queue depth.
- **Data growth.** Event and evidence volume grows faster than runs. Partition `run_events` by time (and tenant where useful), store bulk artifacts in content-addressed object storage with PostgreSQL holding digests and metadata, and apply retention policies. Use read replicas for dashboard queries.
- **Where time really goes.** Microvm boot is not the bottleneck. Dependency install and the customer’s own tests are. Warm pools, dependency caches through a host-side proxy and snapshot restore matter more than boot speed.
- **Receipt signing.** Sign off the hot path with a dedicated signer service, and batch or queue it if signing becomes a bottleneck. Never let signing share a process with untrusted work.
- **Failure is normal.** Runner death, duplicate claims, network partitions and database failover must produce correct, explainable states. Retries create new attempts and never overwrite evidence.
- **Observability.** Correlation ids from admission to receipt, traces and metrics per stage, and per-tenant dashboards. Define service-level objectives and alert on them.

### Targets to set (proposals, to be validated by measurement)

- Admission latency, queue wait time at a stated utilisation, time to first result for a small repository, receipt verification time, and event replay correctness under reconnects.
- Pick numbers from what pilots show, then publish them as service levels.

### How to prove it

1. A runner simulator that holds thousands of concurrent leases against the control plane, to find database and scheduling limits.
2. Chaos tests: kill runners mid-run, duplicate claims, fail over the database, drop the network, replay events.
3. Load tests with mixed tenant sizes to verify fairness.
4. A capacity model that turns runs per day into database size, event volume and runner count.
5. Restore drills: recover from backup and show receipts still verify.

Only introduce a queue system, multi-region or a second datastore when a measured limit demands it.

## 6. Risks, and what I would cut

- **Differentiation risk (highest).** Competitors are well funded and platforms are adding sandboxing. Your defence is verifiability, customer-held infrastructure and honesty. If pilots do not value independent verification, rethink the wedge early.
- **Trust-claim risk.** Any overclaim about isolation or security before Gate B and independent review can end the company’s credibility. Label trust levels everywhere.
- **Capacity risk.** The scope is large and the team is small. Cut breadth: no autonomous merge or deploy, no hosted inference, no extra integrations, no new orchestration services, no dashboard screens beyond the existing ones.
- **Hardware and review dependencies.** Gate B needs an authorised KVM host, and reviews need independent eyes. Line these up now, because they are on the critical path.
- **Governance drag.** Contracts and reviews protect quality, but they must not stop you shipping the small honest version in Gate 1. Keep contracts short and focused.

## 7. The next 30 days, in order

1. Close Gate 0: evidence packet and review for CP001-A, SEC-04 and SEC-08 remediation, HARD-01, Compose test on a Docker machine, merge to `main`.
2. Ship the Gate 1 loop: GitHub Action to control plane to development-only receipt to dashboard Runs detail.
3. Line up the KVM host and an independent reviewer.
4. Start the design-partner outreach list and book the first ten conversations. Do this in parallel with engineering, not after it.
5. Publish the open-source verifier with a public check page.
6. Pick one wedge sentence, put it on a plain two-page site, and stop other marketing work.

## 8. What I do not know

- Your team size and budget, which set the real timeline.
- What Days 4 to 6 of the closeout delivered and whether the 19 December release-candidate decision happened. **[HEAD]** Day 3 is evidenced in-tree (14 December); Days 4–6 are not recorded at `c3c8441`.
- Whether any customer has been contacted, and what they said.
- Competitor details beyond what the public pages show. Re-check them before you finalise positioning.

Sources scanned for the landscape: [Software Factory (open source)](https://github.com/agentrail-co/software-factory), [FetchSandbox on proof receipts](https://fetchsandbox.com/blog/verify-ai-generated-code-before-merge), [Qodo verification funding](https://techcrunch.com/2026/03/30/qodo-bets-on-code-verification-as-ai-coding-scales-raises-70m/), and [a roundup of reviewer distrust of AI pull requests](https://mindpattern.ai/s/2026-10-16-reviewers-distrust-ai-pull-requests-and-the-best-answer-is-proof-the-code-ran).
