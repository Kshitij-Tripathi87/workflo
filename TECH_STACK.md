# WORKFLO: Tech Stack

| Field | Value |
|---|---|
| Document | TECH_STACK v1.0 (Pilot) |
| Companion | PRD.md, DESIGN.md, AGENTS.md, CONTEXT.md |
| Legend | **[E]** established / exists; **[P]** proposed; **[D]** deferred; **[X]** rejected |

## 1. Stack principles

Preserve the existing Python sandbox runtime, CLI, evidence ledger, receipt v3, and Agent Runtime. Improve rather than rewrite to match earlier Go API or Rust proposals. Keep the control plane boring and small for a solo, $100 pilot. Keep verifiers deterministic, offline, and dependency-light; AI is never in the verification path. Pin dependencies/base images and justify and license-check every new dependency.

## 2. Stack by layer

### 2.1 Core runtime

| Layer | Choice | Status | Notes |
|---|---|---|---|
| Sandbox runtime | Python | [E] | Preserve existing implementation |
| Isolation | Linux user/PID/mount/net/UTS/IPC namespaces | [E] | Verify each with doctor and tests |
| Filesystem | Landlock | [E] | ABI compatibility is an open gap |
| Network | nftables, default-deny, per-run scope | [E] | Verify scope and teardown |
| Resources | cgroups v2: CPU, memory, PIDs | [E] | Attach failure must fail closed |
| Process containment | Limits, timeout, process-tree kill | [E] | Prove full-tree teardown |
| Pilot host | Ubuntu 22.04/24.04 LTS, x86_64 | [P] | Supported targets |
| Evidence | Existing SHA-256 ledger | [E] | Verify manifest coverage |
| Receipt | v3, Ed25519 | [E] | Reconcile canonicalization in repo |
| Rust security runtime | Rejected | [X] | No pilot rewrite |

### 2.2 CLI and distribution

| Layer | Choice | Status | Notes |
|---|---|---|---|
| CLI | Existing Workflo CLI via npm | [E] | Keep install path |
| Config generation | workflo init for Vitest/Jest/Pytest | [E] | No source mutation |
| CI integration | GitHub Action wrapping CLI | [P] | Full GitHub App deferred |
| Runner | Linux daemon | [E] decision | Pilot on one EC2 host |

### 2.3 Hosted control plane

| Layer | Choice | Status | Notes |
|---|---|---|---|
| API | Python / FastAPI | [P] | Existing service takes precedence |
| Auth | Managed OIDC | [E] decision | Provider recorded by ADR |
| Database | SQLite WAL or Postgres on same host | [P] | Choose on Day 1; no RDS |
| Queue | Database-backed | [P] | Redis deferred at concurrency 2 |
| Object store | Private S3, expiry lifecycle, SSE | [P] | Block public access |
| TLS proxy | Caddy or nginx | [P] | Decide during implementation |
| Secrets | AWS SSM or strict-permission host files | [P] | Never commit secrets |
| Signing key | Verify KMS Ed25519 or use root-only encrypted file | [P] | Document file-key limitation; HSM deferred |

### 2.4 Frontend

| Layer | Choice | Status | Notes |
|---|---|---|---|
| Framework | React + TypeScript; Vite SPA recommended | [E] direction / [P] choice | No SSR need |
| Styling | Tailwind CSS | [E] direction | Follow DESIGN.md |
| Receipt Inspector | Client-side verification | [P] | WebCrypto Ed25519 or small reviewed library |
| Cinematic site | GSAP/Lenis/Three.js/R3F/GLSL/GLB | [D] | Post-pilot; no WebGL in pilot |

### 2.5 AI and agents

| Layer | Choice | Status | Notes |
|---|---|---|---|
| Model access | Third-party API only through Privacy Gateway | [E] user decision | Provider and spend cap in ADR |
| Privacy Gateway | Existing Phase 5 component | [E] | Prove boundary at network level |
| Agent loop | Cortex controller | [P] | Reconcile existing runtime Day 1 |
| Tool protocol | Typed JSON over local bridge | [P] | See AGENTS.md |
| Fine-tuned Qwen / GPU | Deferred | [D] | Benchmark after pilot |

### 2.6 Observability and tests

| Layer | Choice | Status | Notes |
|---|---|---|---|
| Logs | Structured JSON with run, stage, component, error code | [P] | Scrub secrets |
| Metrics/cost | DB counters/timings; compute seconds and model token cost | [P] | Report cost per agent minute |
| Alerts | AWS Budgets $50/$80; separate API cap | [P] | Set before spend |
| Python | Pytest | [E] | |
| TypeScript | Vitest; Jest only if CLI already uses it | [E] | |
| Security integration | Pytest on real Linux host | [P] | Containers do not prove host enforcement |
| Adversarial suite | Hostile fixtures, 15+ cases | [P] | Save per-release results |
| Cross-verifier | Python/browser shared corpus | [P] | Results must match |
| Lint/types | Ruff/mypy; ESLint/tsc | [P] | Add only if absent |
| CI | GitHub Actions + EC2/self-hosted security job | [P] | Root-cause flaky tests |

## 3. AWS footprint

One x86_64 Linux EC2 instance (~4 vCPU/8 GB), stopped when idle, runs runner/API/DB; small gp3 EBS; one private expiring S3 bucket; SSM Parameter Store. No RDS, ECS/EKS, NAT gateway, load balancer, or GPU. Cost estimates need AWS Pricing Calculator verification on Day 1.

## 4. Deferred/rejected

Rust rewrite [X]; Go API [X]; Kubernetes/Firecracker/gVisor [D]; Redis [D]; RDS [D]; full OpenTelemetry stack [D]; GPU production inference [D]; WebGL site [D]; enterprise multi-tenancy [D]. Revisit only with evidence and ADR.

## 5. Supply-chain policy

1. New dependency requires PR justification and license check.
2. Commit lockfiles; use frozen installs.
3. Keep verifiers minimal (signature and canonical JSON support only where possible).
4. Review anything added to untrusted execution path.
5. Pin base images and system packages by digest or exact version.

## 6. Environments and version record

| Environment | Purpose |
|---|---|
| Local | Unit tests, UI, verifier; cannot validate Linux isolation off Linux |
| EC2 workflo-dev | Real-kernel security/adversarial tests; source of truth for isolation claims |
| EC2 workflo-pilot | Hosted pilot; may share host with separate user/directories, documented |

| Component | Version | Source |
|---|---|---|
| Python | | |
| Node | | |
| CLI | | |
| Receipt schema | 3 | |
| Kernel | | uname -r |
| Landlock ABI | | workflo doctor |
| cgroups | v2 expected | workflo doctor |

