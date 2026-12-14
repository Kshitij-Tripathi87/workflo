# Sprint Day 3 · Deterministic agent mission runtime

**LOCAL_INTEGRATION_TESTED · 14 December 2026 · impl/day3-mission**

Planning baseline `cf9b3b5f0c9181c516bdd6d4b9f9cc5193b0b909` (sprint branch). Implementation is uncommitted in the worktree at the time of this packet; the implementation SHA is recorded when the branch is pushed. [Setup](../../LOCAL-WORKSPACE.md) · [Checksums](SHA256SUMS)

## Result

One admitted run launched exactly one deterministic `admission_consistency_v1` mission. The registry resolved the single approved built-in profile `admission-inspector@1.0.0` (role ingestor, tool `admission.read`, no model). The compiler produced a plan bound to the exact run, attempt, commit and policy; recompiling the same inputs reproduced the persisted plan digest (`plan.json`). The mission executed one sequential, read-only tool call through the existing ToolGateway under a scoped, expiring grant and the runtime budget.

The mission and its activity were persisted in PostgreSQL and survived a full launcher restart: mission, task and activity counts and the latest evidence digest were identical before and after. In Run detail the panel showed mission status **Completed** separately from the run's own Execution=Queued, QA=Not evaluated, Trust=Unverified, Receipt=Unavailable, with budgets (1 tool attempt, 0 denials, 0 inference), the three unmeasured fields (CPU, memory, disk) reported as *Not measured*, and `DEVELOPMENT_ONLY` evidence with a `sha256:` digest.

A successful agent report never changed the run outcome. The report states internal consistency only; it does not claim the commit exists, that tests passed, that the code is secure, isolated or trusted.

## Results

Linux x86_64 in WSL Ubuntu, Python 3.12.16, PostgreSQL 16.2 (bundled local server), Redis 8 via redislite, Node 26.13.1, Chromium 159 on loopback TLS.

| Check | Exit | Pass | Fail | Skip |
|---|---:|---:|---:|---:|
| [Control-plane suite on real PostgreSQL](postgres.xml) | 0 | 266 | 0 | 0 |
| [Worker-engine mission, agent and adversarial tests](agent.xml) | 0 | 254 | 0 | 0 |
| [Contract schema suite](schema.xml) | 0 | 315 | 0 | 0 |
| [TypeScript contract parity (Vitest)](contracts.xml) | 0 | 59 | 0 | 0 |
| Dashboard lint, strict types and production build | 0 each | 3 | 0 | 0 |
| [Integrated browser journey](journey.txt) | 0 | 10 | 0 | 0 |
| Launcher restart persistence (missions, tasks, activity, digest) | 0 | 1 | 0 | 0 |

The journey checkpoints are: two accounts and invitation; project creation and explicit grant; pinned policy and Owner submission control absent; exact-SHA admission with separate outcome dimensions; replay/conflict/role negatives; narrow layout and reload; bounded mission with budgets and unmeasured fields; agent read through the ToolGateway with policy and admission digest reconciliation; four rejected inconsistent records; revoked access blocking run detail and mission detail.

## Mission artifacts

- [Mission evidence](mission.json): the bounded `DEVELOPMENT_ONLY` report written by the mission (1495 bytes, `sha256:c67274a8…`).
- [Mission detail](mission_detail.json): persisted snapshot, task state, budget ceilings and usage, evidence metadata.
- [Plan](plan.json): recompiled from recorded inputs; digest equality asserted.
- [Activity](activity.jsonl): the four durable events `mission.created`, `task.started`, `tool.executed`, `mission.finished`, each with its digest.
- [Exported admission](admission.json) and [inspection report](inspection.json): unsigned consistency data, not a receipt.

## Environment notes

The API runtime imports the worker-engine mission package. The documented launcher `PYTHONPATH` does not include `apps/worker-engine/src`, so the mission runtime is installed editable into the local venv for this exercise. The dashboard build requires Linux-resolvable native modules; the contracts suite ran on Windows where its dependencies are installed. Pytest reported 4 control-plane warnings and 1 worker warning (parametrize/fixture deprecations). No Docker, Firecracker, external ingress or production qualification was involved.

## Limitations

- This is development-profile, local integration only. The mission runtime is a single deterministic template with no model, no shell and no repository execution.
- Real KVM / Firecracker guest execution, application QA, teardown and receipt trust remain unimplemented and unverified. Production and trusted execution remain **NO-GO**.
- CPU time, peak memory and disk are declared but not measured; they are shown as *Not measured* and are not enforced.
- Independent security review of the mission runtime, grant, budget and persistence path is still required.
