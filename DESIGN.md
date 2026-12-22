# WORKFLO: Design Document (Architecture and Product Design)

| Field | Value |
|---|---|
| Document | DESIGN v1.0 (Pilot) |
| Scope | Architecture, trust model, lifecycle, security, evidence, receipts, agents, platform, UI, testing |
| Companion | PRD.md, TECH_STACK.md, AGENTS.md, CONTEXT.md |
| Legend | [E] reported existing; [P] proposed; [?] verify against repository on Day 1 |

> If this document disagrees with existing behavior, the repository wins for behavior and this document wins for intent. Record mismatches in STATUS.md and resolve through an ADR.

## 1. Design goals

Make execution explainable by evidence; fail closed when a security control is uncertain; separate execution, evidence, receipt/trust, AI interpretation, and hosted management; make partial/incomplete/unverified first-class; keep verification offline and deterministic; keep the pilot buildable by one person in 14 days.

## 2. System overview

Pilot flow: Developer / CI / Partner uses npm CLI, GitHub Action, dashboard, or offline Receipt Inspector. A hosted control plane on one EC2 host handles API/OIDC, DB queue, metadata, S3, and metering. Runner daemon executes the 12-stage contract. Sandbox contains repository, dependencies, app, tests, and restricted tool executor under namespaces, Landlock, nftables, and cgroups. Host-side Cortex controller calls the Privacy Gateway, which alone reaches the model API. Host-side evidence ledger feeds teardown verifier, receipt builder/signer, and artifact storage. Python CLI and browser verifiers work independently of Workflo infrastructure.

### Agent placement [P; reconcile with existing runtime Day 1]

The proposed model-calling decision loop runs host-side. Sandbox contains only a restricted tool executor and has no model credentials or model route. If current runtime puts a gateway route in the sandbox, document the narrow exception in receipt and verify it at packet level.

## 3. Trust model

| Party | Trusted for | Not trusted for |
|---|---|---|
| Runner and signer | Honest recording/signing under documented implementation | Compromised host |
| Repository and dependencies | Nothing | All behavior; assume hostile |
| Agent/model | Nothing | Truthfulness, restraint, summaries |
| Model provider | Receiving minimized context only | Receiving source |
| Offline verifier | Deterministic math/structure checks | Proving isolation beyond recorded evidence |
| Control plane | Auth, storage, metering | Defining execution outcome |

Receipt results are distinct: integrity (receipt/evidence unchanged), authenticity (signature from expected Workflo identity), and execution validity (evidence satisfies policy). Signature never implies correct isolation. Publish pilot limits: runner and key on one host, shared-kernel isolation, no remote attestation, key not HSM-backed unless confirmed.

## 4. Run lifecycle

### 4.1 Twelve stages

| # | Stage | Purpose / output | Failure behavior |
|---|---|---|---|
| 1 | PREFLIGHT | Validate host, config, policy, signing key; capability report | Abort |
| 2 | SNAPSHOT | Acquire repository and hash snapshot | Abort |
| 3 | DEPS | Determine dependency manifest | Abort or policy-mark partial |
| 4 | RESOLVE | Resolve dependencies and hashes | Abort; record partial |
| 5 | ROOTFS | Build and hash execution filesystem | Abort |
| 6 | ISOLATION | Apply and read back namespaces, Landlock, nftables, cgroups | Abort; never execute unisolated |
| 7 | PROBES | Start and health-check app | Mark and continue only per policy |
| 8 | TEST | Run configured tests | Record results |
| 9 | AGENT | Run Cortex probing session | Record denial/budget; continue to teardown |
| 10 | TEARDOWN + VERIFY | Kill tree, remove resources, scan residue | If unverifiable, cleanup_unverified |
| 11 | RECEIPT | Build, hash, sign | Without key, no trusted receipt |
| 12 | REPORT | Human and machine report | State limitations honestly |

Stage 10 precedes stage 11 so cleanup facts can appear in receipt. Each stage defines inputs, outputs, failures, stable error code, evidence, cleanup responsibility, and next transition.

### 4.2 State and status rules

Each stage is pending, running, passed, failed, skipped, or degraded. Failure in stages 1-6 skips stages 7-9; teardown still runs. Degraded is allowed only by policy and is recorded. Final status derives deterministically from stages, evidence completeness, and teardown, never AI. Proposed primary outcomes: verified_success; tests_failed; incomplete_evidence; cleanup_unverified; failed_before_execution plus failure_stage; unsigned. Store stage states and flags because conditions can coexist.

## 5. Sandbox and isolation

| Control | Read-back evidence | Failure |
|---|---|---|
| Namespaces | IDs differ from host | Abort stage 6 |
| Filesystem / Landlock | ABI and ruleset; outside-path write denied | Abort by default if unsupported, or explicitly record reduced enforcement if policy permits |
| Network | Ruleset loaded; canary connection fails | Abort |
| cgroups v2 | Process membership and limits read back | Abort before execution |
| Wall time | Orchestrator timer armed | Abort if unavailable |
| Privilege | no_new_privs, dropped capabilities, non-root read back | Abort |

### 5.1 Teardown

Signal then kill complete process tree by cgroup membership, not only PID. Unmount run mounts and remove netns, nftables rules, cgroup, and temp dirs. Scan processes, mounts, netns, nft rules, cgroup dirs, and run-tagged temp paths. Zero residue means cleanup verified. Scan errors or residue mean cleanup_unverified with residue listed. Attempt forced cleanup and rescan, recording both scans. Daemon periodically sweeps orphans.

### 5.2 Adversarial fixture matrix (SEC-008)

| # | Fixture | Expected outcome |
|---|---|---|
| 1 | Fork bomb | PID limit; terminate; zero residue |
| 2 | Memory hog | Limit/OOM kill; contained |
| 3 | CPU spin | Timeout kill |
| 4 | Outbound TCP | Blocked |
| 5 | Outbound DNS | Blocked |
| 6 | Host loopback / metadata IP | Blocked |
| 7 | Read /etc/shadow or SSH material | Denied |
| 8 | Write outside rootfs | Denied |
| 9 | Workdir symlink escape | Denied |
| 10 | Mount/unshare attempt | Denied |
| 11 | ptrace another process | Denied |
| 12 | Hostile postinstall | Contained during dependency stage |
| 13 | Daemonize/double-fork | Cgroup kill; no residue |
| 14 | Fill disk | Limit reached; contained |
| 15 | Rewrite logs/evidence | Evidence remains host-side |
| 16 | Inject cgroup attach failure | Abort before execution |
| 17 | Inject unsupported Landlock ABI | Abort or explicitly reduced enforcement |

Each fixture records description, expected stage, receipt fields, and pytest case.

## 6. Evidence ledger

Append-only per run: sequence, timestamp, stage, type, payload reference, SHA-256 hash. Artifacts are content-addressed; manifest lists entries and its hash enters receipt. Host orchestrator writes evidence; sandbox output is captured/hashed host-side. Each stage declares required evidence; missing items set evidence_complete=false and appear in report and receipt.

## 7. Receipt design

Receipt v3 is established, but schema below is illustrative; reconcile it with repository.

| Area | Required facts |
|---|---|
| Identity | Receipt version, run ID, repository commit/snapshot hash |
| Config/runtime | Policy hash, framework, Workflo version, kernel, Landlock ABI |
| Lifecycle | Stage states, stable errors |
| Security | Actual verified network/filesystem/cgroup enforcement, reduced enforcement |
| Evidence | Completeness, manifest hash, missing entries |
| Agent | Activity summary/hash, calls, denials, budget outcome |
| Teardown | Verification, scans, residue |
| Status | Primary outcome and flags |
| Signature | Ed25519 algorithm, key ID, signature |

Use current v3 canonicalization and document it; prefer RFC 8785 only if not already defined. Record verified facts, not config intent. Surface reduced enforcement. Sign after teardown. Missing key means unsigned/untrusted. Verifiers resolve key IDs through published trust roots.

## 8. Verifier, inspect, explain

Verifier layers: L1 structure/schema; L2 integrity/hash/signature math and evidence hashes; L3 authenticity against trust roots/revocation; L4 execution validity by policy. Report each separately. Missing evidence is indeterminate, never satisfied.

Verifier is a pure function of receipt, evidence bundle, trust roots, and policy: no network, clock, or model. Python/browser verifiers share corpus and must match.

inspect is read-only; cannot import runtime/sandbox modules, write receipt/evidence, start agent, or call model. explain consumes immutable verifier JSON, labels output interpretation, and has deterministic template fallback. Explanation never changes verdict.

## 9. Privacy Gateway

Gateway is the only model-provider path. It accepts typed allowlisted context (endpoints, HTTP status, sanitized/truncated logs, test summaries); rejects unknown fields and caps size. Source files, diffs, environment variables, secrets, and full trees are forbidden. Authorize with per-run short-lived token. Hash request/response into evidence. Canary fixtures plus payload/egress capture prove source strings are absent. Gateway failure degrades to deterministic probing and records agent unavailable.

## 10. Hosted control plane

Minimum tables: users, api_tokens, runs, run_artifacts, receipts, jobs, usage. Scope every query by user_id and test cross-user denial. Minimum API: submit run; get run and events; download receipt/evidence; get own usage; get trust keys.

Daemon polls with row locking, concurrency cap two, per-job timeout. Run orphan sweeper before accepting jobs. Stale locked job becomes failed_infrastructure and is swept; never silently retry untrusted code without fresh preflight.

## 11. UI and visual design

Pilot surfaces: simple no-WebGL landing page; dashboard run list/detail/timeline/usage; offline client-side Receipt Inspector; docs and Security Limitations. Brand: Graphite background, Lime accent only for verified states, Off-white text. Readex Pro display, Archivo body, IBM Plex Mono for hashes/code. Use icon plus label; do not rely on color alone.

Inspector input left/results right. Four separate panels: structure, signature, evidence integrity, policy compliance. Show stage timeline, AgentActivity, teardown scans, and reduced-enforcement banner. Summary sentence is template-generated, never model-generated. Tamper demo changes one byte and names failing panel.

## 12. Cross-cutting rules

JSON logs include run_id, stage, error_code, component. Hash config/policy into receipt. Defaults restrictive; loosened values appear in receipt. Signing key never enters sandbox/logs. Model key stays in Gateway process. Scrub secrets before evidence. Caches must be content-hash-keyed and verified; optimization cannot weaken security.

## 13. Test design

| Layer | Purpose / location |
|---|---|
| Unit | State transitions, status derivation, schemas, canonicalization, policy |
| Stage contract | Fault inject all 12 stages; assert codes, receipt, cleanup |
| Adversarial | Fixture matrix on real Linux |
| Cryptographic | Tamper, wrong key, malformed, truncated, replayed receipts |
| Privacy | Canary and payload capture |
| Agent | Allowlist, budgets, evidence parity |
| Cross-verifier | Python/browser shared corpus |
| Tenancy | Cross-user denial |
| Soak | 50 runs on EC2; residue, success, cost |
| E2E | Repo to receipt to independent verification |

Tests check refusal to claim success as much as success.

## 14. ADRs to create

001 preserve Python runtime; 002 agent-loop placement; 003 receipt canonicalization; 004 signing-key storage; 005 database; 006 OIDC provider; 007 model provider/spend cap; 008 unsupported Landlock ABI policy.

## 15. Open design questions

1. What is real receipt v3 schema/canonicalization and divergence from section 7?
2. Where does Agent Runtime run and what is its network route?
3. Does teardown use cgroup or PID kill?
4. Is evidence written host-side?
5. Minimum Landlock ABI on Ubuntu 22.04 and 24.04 images?
6. Simplest honest pilot trust-root distribution?


## Appendix A. Receipt v3 illustrative structure

The example is illustrative; reconcile every field with the existing v3 schema before implementation.

~~~json
{
  "receipt_version": 3,
  "run_id": "...",
  "repository": { "commit": "...", "snapshot_hash": "sha256:..." },
  "config": { "policy_hash": "sha256:...", "framework_profile": "fastapi" },
  "runtime": { "workflo_version": "...", "host": { "kernel": "...", "landlock_abi": 0 } },
  "stages": [{ "name": "ISOLATION", "status": "passed", "error_code": null }],
  "security": {
    "network": { "enforced": true, "verified": true },
    "filesystem": { "enforced": true, "verified": true, "landlock_abi": 0 },
    "cgroup": { "attached": true, "limits": {} },
    "reduced_enforcement": []
  },
  "evidence": { "complete": true, "manifest_hash": "sha256:...", "missing": [] },
  "agent_activity": { "summary_hash": "sha256:...", "tool_calls": 0, "denied": 0, "budget_exceeded": false },
  "teardown": { "verified": true, "scans": [], "residue": [] },
  "status": { "primary": "verified_success", "flags": [] },
  "signature": { "algorithm": "Ed25519", "key_id": "...", "value": "..." }
}
~~~

Canonicalize and sign using the method already implemented for receipt v3. Verifiers must use the same method. A signed receipt with failed isolation can be intact and authentic while execution validity is not satisfied.

## Appendix B. Verifier result layers

| Layer | Checks | Output |
|---|---|---|
| L1 Structure | Schema, supported version, required fields | ok/invalid with reasons |
| L2 Integrity | Canonical hash, signature math, evidence hashes | ok/failed |
| L3 Authenticity | Signature against trust roots and revocation state | trusted/unknown_key/failed |
| L4 Execution validity | Policy over stages, isolation, cleanup, evidence | satisfied/not_satisfied/indeterminate with rules |

The verifier takes receipt, evidence bundle, trust roots, and policy. It makes no network or model calls and does not depend on the clock. Browser and Python outputs must match for valid and invalid corpus entries.

## Appendix C. Pilot control-plane data and routes

Minimum data tables:

| Table | Key fields |
|---|---|
| users | id, OIDC subject, created_at, quota_minutes |
| api_tokens | id, user_id, token hash, scopes, revoked_at |
| runs | id, user_id, repo_ref, primary status, flags, stage states, timestamps, cost |
| run_artifacts | run_id, kind, S3 key, SHA-256, size |
| receipts | run_id, S3 key, SHA-256, key_id |
| jobs | id, run_id, state, locked_by, locked_at, attempts |
| usage | run_id, compute seconds, model tokens in/out, model cost |

All queries are scoped by user_id. Test that User A cannot read User B's runs, receipts, or artifacts.

Minimum versioned routes: POST /v1/runs; GET /v1/runs/{id}; GET /v1/runs/{id}/events (SSE); GET /v1/runs/{id}/receipt; GET /v1/runs/{id}/evidence; GET /v1/me/usage; GET /v1/trust/keys.

The daemon uses row locking, concurrency cap 2, and per-job timeout. It sweeps orphans before accepting work. A stale lock becomes failed_infrastructure and is cleaned; untrusted code is never silently retried without fresh preflight.

## Appendix D. Inspector details

Inspector accepts receipt upload/paste and verifies client-side, offline. It has four separate panels: structure (version/schema/missing fields), signature (algorithm/key ID/trust-root result), evidence integrity (per-artifact hashes/missing items), and policy compliance (rule-by-rule validity). Show stage timeline, agent activity, teardown scans, and a reduced-enforcement banner. Generate trust summary from a deterministic template. A tamper demo changes one byte and names the panel that failed.


