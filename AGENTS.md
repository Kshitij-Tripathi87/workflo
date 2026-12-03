<!-- BEGIN:turborepo-agent-rules -->

# This is NOT the Turborepo you know

Turborepo configuration, task behavior, and CLI commands can vary between installed versions and may differ from your training data. Resolve the `turbo` package from this file's directory or relevant workspace; in monorepos, it may not be visible from the repository root. For example, run `node -p "require.resolve('turbo/package.json')"` from a workspace that depends on `turbo`.

Read `docs/README.md` inside that installed package first, then read the relevant pages from its `docs/` directory before changing Turborepo configuration or commands. Heed deprecation notices. These bundled docs match the installed package version and are available without network access.

This block is written and re-added by `turbo` before repository-scoped commands when an AI agent is detected. In the Turborepo source repository, its template is defined in `crates/turborepo-cli/src/cli/agent_guidance.rs`. Removing the managed block while updates are enabled means a later qualifying invocation will add it again. Set `"agentGuidance": false` in the root `turbo.json` or `turbo.jsonc` to opt out; this does not remove an existing block. Keep the block committed with your work to avoid an uncommitted change on the next agent invocation.
<!-- END:turborepo-agent-rules -->

# Workflo engineering rules — pilot master context

For the resource-constrained pilot, read and follow this document first:
- docs/agent-workspace/WORKFLO-PILOT-MASTER-CONTEXT.md

Then read only the relevant source specifications and accepted ADRs for the task:
- PRODUCT_BOUNDARIES.md
- docs/agent-workspace/MILESTONE-01-NATIVE-CLI-FIRECRACKER-RECEIPT.md
- docs/agent-workspace/API-CONTRACT-FREEZE-M1.md when touching CLI/API/runner
- docs/agent-workspace/CLI-PRODUCT-SPEC.md when touching CLI
- docs/agent-workspace/QUALITY-RELEASE-GATES.md for affected acceptance gates
- relevant docs/adr/ records and implementation runbooks
- exact task/PR contract and acceptance tests

The Pilot Master Context supersedes the former fixed five-model staffing and per-model allocation for this pilot. Owner decision PILOT-007 (30 November 2026): the single production implementation agent is the Codex CLI agent defined in docs/pilot/EXECUTION-RUNBOOK.md, and ChatGPT (GPT-6) is the review-only independent reviewer. No other agent makes production-code changes. Execution follows docs/pilot/IMPLEMENTATION-MASTER-PLAN.md and docs/pilot/EXECUTION-RUNBOOK.md. Automated tests/CI are the default feedback loop. Use targeted independent review only when risk warrants it. The USD 7.50 total model/API ceiling and USD 0.75 owner-controlled reserve remain in force unless the owner changes them.

Do not treat historical agent-workplans, old model-specific role assignments or root agent-workspace/ compatibility pages as current staffing authority.

These rules supplement the Turborepo-managed block above; do not remove or edit that block.

## Mandatory repository rules

1. Workflo product boundaries in PRODUCT_BOUNDARIES.md and accepted ADRs take precedence over model suggestions.
2. One active production implementation writer at a time. Every task has an exact path allowlist, explicit no-touch paths, acceptance tests and stop conditions. A verifier/reviewer does not silently patch the production feature it is assessing.
3. Do not move, rename or delete source directories as workspace cleanup. Require a migration manifest, dependency/CI impact analysis and owner approval.
4. The production execution boundary is Firecracker/KVM per ADR-0022. Docker and bwrap/namespace execution is development/CI only. No fallback.
5. Canonical contract authority and ADRs 0015–0023 retain their recorded statuses and owner-decision requirements. ADR-0024 is Accepted and selects Go for the native CLI and incremental customer-runner migration; do not reopen Rust-vs-Go or create a parallel Rust CLI without a new owner-approved ADR.
6. Never expose secrets, customer data, signing key material or credential stores to an agent or external model provider.
7. Do not disable, skip, soften or mark continue-on-error for mandatory security or release gates.
8. A model-generated claim is not test evidence. Record actual commands, exit codes, pass/fail/skip counts and artifact identities.
9. An implementation agent cannot approve its own security, receipt, signature, privacy, KVM or release claims.
10. Do not exceed the USD 7.50 model/API ceiling or spend the USD 0.75 reserve without explicit owner approval. Stop if usage cannot be metered.
11. No commit to main, merge, deployment, release publication or production operation without explicit owner instruction.
12. Do not recreate marketing-site or website code in Workflo. apps/dashboard is the product UI; website sources are maintained separately.

## Scope and status honesty

Distinguish IMPLEMENTED_UNVERIFIED, VERIFIED and ACCEPTED. Never describe a development namespace run as production microVM proof. Never describe a signed receipt as proof of defect-free code or complete security unless the evidence and verifier establish the specific claim.
