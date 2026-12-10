<!-- BEGIN:turborepo-agent-rules -->

# This is NOT the Turborepo you know

Turborepo configuration, task behavior, and CLI commands can vary between installed versions and may differ from your training data. Resolve the `turbo` package from this file's directory or relevant workspace; in monorepos, it may not be visible from the repository root. For example, run `node -p "require.resolve('turbo/package.json')"` from a workspace that depends on `turbo`.

Read `docs/README.md` inside that installed package first, then read the relevant pages from its `docs/` directory before changing Turborepo configuration or commands. Heed deprecation notices. These bundled docs match the installed package version and are available without network access.

This block is written and re-added by `turbo` before repository-scoped commands when an AI agent is detected. In the Turborepo source repository, its template is defined in `crates/turborepo-cli/src/cli/agent_guidance.rs`. Removing the managed block while updates are enabled means a later qualifying invocation will add it again. Set `"agentGuidance": false` in the root `turbo.json` or `turbo.jsonc` to opt out; this does not remove an existing block. Keep the block committed with your work to avoid an uncommitted change on the next agent invocation.
<!-- END:turborepo-agent-rules -->

# Workflo multi-agent engineering rules

Before any Workflo code change, read the canonical planning package:
- docs/agent-workspace/README.md
- docs/agent-workspace/AGENT-OPERATING-MODEL.md
- docs/agent-workspace/AGENT-DEPENDENCY-MATRIX.md
- docs/agent-workspace/DELIVERY-ROADMAP.md
- docs/agent-workspace/QUALITY-RELEASE-GATES.md
- docs/agent-workspace/BUDGET-7-50-EXECUTION-PLAN.md
- docs/agent-workspace/MILESTONE-01-NATIVE-CLI-FIRECRACKER-RECEIPT.md
- docs/agent-workspace/API-CONTRACT-FREEZE-M1.md when touching CLI/API/runner
- the assigned detailed runbook under docs/agent-workspace/agents/
- the exact task/PR contract and acceptance tests

The root-level agent-workspace/ folder is retained for legacy links only; it redirects to docs/agent-workspace/. Do not follow old model-role or Rust-era instructions from those compatibility pages.

These rules supplement the Turborepo-managed block above; do not remove or edit that block.

## Mandatory repository rules

1. Workflo product boundaries in PRODUCT_BOUNDARIES.md and accepted ADRs take precedence over model suggestions.
2. For the 10-13 December 2026 cycle, decision D-AUTH-1 (docs/pilot/DECISIONS-AND-STATUS.md) names Codex/GPT-6 as the sole production implementation writer. DeepSeek V4.1 Flash-1017, Gemini, GLM and MiniMax are review/QA-only for this cycle: their write permission is limited to their reserved tests/verification/<agent> paths, and they must not patch the production feature they are reviewing. Any other writer instruction is superseded for this cycle. No changes are permitted in the original dirty worktree (C:/Users/21330/Documents/workflo) or unrelated worktrees.
3. One task has one implementation owner and one path allowlist. Use a separate branch/worktree per concurrent task.
4. Do not move, rename or delete source directories as workspace cleanup. Require a migration manifest, dependency/CI impact analysis and owner approval.
5. The production execution boundary is Firecracker/KVM per ADR-0022. Docker and bwrap/namespace execution is development/CI only. No fallback.
6. Canonical contract authority and ADRs 0015–0023 retain their recorded statuses and owner-decision requirements. ADR-0024 is Accepted and selects Go for the native CLI and incremental customer-runner migration; do not reopen Rust-vs-Go or create a parallel Rust CLI without a new owner-approved ADR.
7. Never expose secrets, customer data, signing key material or credential stores to an agent or external model provider.
8. Do not disable, skip, soften or mark continue-on-error for mandatory security or release gates.
9. A model-generated claim is not test evidence. Record actual commands, exit codes, pass/fail/skip counts and artifact identities.
10. A model cannot approve its own implementation, receipt, signature or security claim.
11. Every implementation PR must follow docs/agent-workspace/AGENT-OPERATING-MODEL.md, the assigned active runbook, the exact task contract, BUDGET-7-50-EXECUTION-PLAN.md and QUALITY-RELEASE-GATES.md.
12. Do not recreate marketing-site or website code in Workflo. apps/dashboard is the product UI; website sources are maintained separately.

## Scope and status honesty

Distinguish IMPLEMENTED_UNVERIFIED, VERIFIED and ACCEPTED. Never describe a development namespace run as production microVM proof. Never describe a signed receipt as proof of defect-free code or complete security unless the evidence and verifier establish the specific claim.
