<!-- BEGIN:turborepo-agent-rules -->

# This is NOT the Turborepo you know

Turborepo configuration, task behavior, and CLI commands can vary between installed versions and may differ from your training data. Resolve the `turbo` package from this file's directory or relevant workspace; in monorepos, it may not be visible from the repository root. For example, run `node -p "require.resolve('turbo/package.json')"` from a workspace that depends on `turbo`.

Read `docs/README.md` inside that installed package first, then read the relevant pages from its `docs/` directory before changing Turborepo configuration or commands. Heed deprecation notices. These bundled docs match the installed package version and are available without network access.

This block is written and re-added by `turbo` before repository-scoped commands when an AI agent is detected. In the Turborepo source repository, its template is defined in `crates/turborepo-cli/src/cli/agent_guidance.rs`. Removing the managed block while updates are enabled means a later qualifying invocation will add it again. Set `"agentGuidance": false` in the root `turbo.json` or `turbo.jsonc` to opt out; this does not remove an existing block. Keep the block committed with your work to avoid an uncommitted change on the next agent invocation.
<!-- END:turborepo-agent-rules -->

# Workflo engineering rules — autonomous single-agent pilot

The controlling instruction is:
- docs/agent-workspace/WORKFLO-PILOT-MASTER-CONTEXT.md

The owner has granted standing authorization to execute the in-scope Workflo pilot without per-task or per-phase approvals. Read the master context first, then inspect only the source specifications and ADRs relevant to the current work. Do not stop to ask “should I proceed?”, request approval of routine implementation plans, or wait for a second AI agent.

The Pilot Master Context supersedes the former fixed five-model staffing and per-model allocation for this pilot. Owner decision PILOT-007 (30 November 2026): the single production implementation agent is the Codex CLI agent defined in docs/pilot/EXECUTION-RUNBOOK.md, and ChatGPT (GPT-6) is the review-only independent reviewer. No other agent makes production-code changes. Execution follows docs/pilot/IMPLEMENTATION-MASTER-PLAN.md and docs/pilot/EXECUTION-RUNBOOK.md. Automated tests/CI are the default feedback loop. Use targeted independent review only when risk warrants it. The USD 7.50 total model/API ceiling and USD 0.75 owner-controlled reserve remain in force unless the owner changes them.

One capable implementation agent owns the complete pilot outcome. It performs all work previously split across:
- architecture and integration planning;
- native CLI and API/connector implementation;
- runner, source acquisition and Firecracker integration;
- security, privacy and adversarial testing;
- packaging and distribution validation;
- dashboard/browser/accessibility work after its dependency gates;
- integration, regression, defect repair, evidence and release-readiness reporting.

There is no mandatory specialist-agent roster or parallel production writers. Codex CLI remains the sole production writer. ChatGPT (GPT-6) is review-only and must independently review Tier-3 security changes (including auth, RLS, source custody, sandboxing, egress, credentials and signing); the human/security review required by the execution runbook remains mandatory. The implementer must not self-approve, and the independent reviewer must not make production-code changes. The implementation agent authors code and tests, then verifies through automated tests, independent verifier processes, host-side teardown evidence and offline receipt verification.

## Standing authorization — proceed without routine approvals

The agent is authorized to do the following without asking again:
1. Inspect the repository, Git history, docs, code and tests relevant to the Workflo pilot.
2. Make normal technical and architecture decisions consistent with accepted ADRs and this master context.
3. Resolve proposed-ADR details for the pilot using narrow, backward-compatible and fail-closed interpretations; record rationale in a Pilot Decision Log. Do not claim that a Proposed ADR has formally changed status.
4. Create, edit and remove ordinary task-owned source, test and documentation files as required by the pilot.
5. Install ordinary development dependencies and toolchains in the development environment.
6. Run shell commands, formatters, linters, type checks, unit tests, integration tests, CI workflows and security/adversarial tests.
7. Diagnose failures, make fixes and rerun the exact failing tests.
8. Continue from one implementation phase to the next when the prior technical objective is met.
9. Create a task branch, commit and push that branch, and create/update a PR as the normal delivery path.

Do not ask for approval for routine code changes, plan updates, test runs, test fixes, contract fixture creation, safe implementation decisions, refactoring confined to pilot paths, or proceeding to the next in-scope task. Make the safest compatible choice, record it, and continue.

The agent must still obey these hard boundaries:
- Never exceed the USD 7.50 model/API cap or spend the USD 0.75 owner-controlled reserve.
- Never invent access to private repositories, KVM infrastructure, credentials, signing keys or cloud accounts. Use only access already available to the authorized workflow.
- Never expose customer source, secrets, signing material or credential stores to unapproved tools/providers.
- Never weaken mandatory security, privacy, tenant-isolation, evidence or release gates to obtain a pass.
- Never convert a missing prerequisite or skipped test into a pass.
- Do not change GitHub administration/permissions, alter production data, rotate/delete production credentials, publish a release, deploy to production or perform destructive external operations under this mandate.
- Do not merge to main. Keep work on the task branch and update the PR; implementation must not stop while a PR is pending.

If an essential external prerequisite is unavailable (for example, no authorized /dev/kvm host), record the exact blocker, complete all independent work, and continue with non-blocked tasks. Do not ask a routine approval question or substitute a mock for real acceptance.

## Mandatory repository rules

1. Workflo product boundaries in PRODUCT_BOUNDARIES.md and accepted ADRs take precedence over model suggestions.
2. One active production implementation agent at a time. No specialist model split or concurrent writers.
3. Do not move, rename or delete major source directories as cleanup. Such migrations are outside routine pilot edits; preserve existing working paths unless a separately documented migration is essential.
4. Firecracker/KVM is the only strict production execution boundary under ADR-0022. Docker and bwrap/namespace execution are development/CI only. No fallback.
5. ADR-0024 is Accepted and selects Go for the native CLI and incremental customer-runner migration. Do not reopen Rust-vs-Go or create a parallel Rust CLI. Proposed ADRs retain their formal status; use scoped pilot decisions without pausing for repeated ratification.
6. Never expose secrets, customer data, signing key material or credential stores to an agent or external model provider.
7. Do not disable, skip, soften or mark continue-on-error for mandatory security or release gates.
8. A model-generated claim is not test evidence. Record actual commands, exit codes, pass/fail/skip counts and artifact identities.
9. Do not claim that a development namespace run proves production microVM isolation, or that a signed receipt proves defect-free code.
10. Do not exceed the USD 7.50 model/API ceiling; the USD 0.75 reserve is unavailable without a later explicit budget change.
11. Keep commits and pushes on the task branch. Do not merge to main, deploy, publish or modify production systems under this mandate.
12. Do not recreate marketing-site or website code in Workflo. apps/dashboard/ is the product UI; website sources are maintained separately.

## Scope and status honesty

Use NOT_STARTED, IN_PROGRESS, IMPLEMENTED_UNVERIFIED, MOCK_TESTED, LOCAL_INTEGRATION_TESTED, REAL_KVM_TESTED, OFFLINE_VERIFIED, PILOT_COMPLETE and BLOCKED accurately. Record exact evidence and limitations. A model claim is not a test result.
