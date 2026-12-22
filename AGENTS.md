# WORKFLO: AGENTS.md (Cortex Agent Specification)

| Field | Value |
|---|---|
| Document | AGENTS v1.0 (Pilot) |
| Scope | Product agents, development-agent roles, tools, budgets, communication, auditing |
| Companion | PRD.md, DESIGN.md, TECH_STACK.md, CONTEXT.md |

> Assumption to confirm: Cortex is the name of Workflo's agent orchestration layer. If it means something else, stop and ask before implementing. The Agent Runtime already exists and is reported Linux-verified. Map it in STATUS.md and reconcile by ADR; do not silently rewrite it.

## 1. The one rule

**Agents interpret, probe, and explain. Deterministic code decides.** Agent output never determines run status, signature validity, isolation, teardown, or evidence completeness. Removing agents must not change deterministic verdicts.

## 2. Taxonomy

### Product agents

| Agent | Purpose | Model | Authority | Priority |
|---|---|---|---|---|
| Probe Agent | Boot/profile app, check health, probe endpoints/logs, report observations | Yes, through Gateway | Advisory and evidence producer | P0 |
| Explain Agent | Explain verifier output in plain language | Optional; template fallback required | Interpretation only | P1 |
| Triage Agent | Group/rank failures | Optional | Advisory | P2, cut first |

### Deterministic components (not agents)

Orchestrator, isolation enforcer/read-back verifier, evidence ledger, teardown verifier, receipt builder/signer, Python/browser verifier, Privacy Gateway, and policy engine.

### Development-agent roles

Architect: docs/ADR/STATUS only; no runtime code. Implementer: one day-plan task, test-first for security, small changes. Adversarial Tester: fixtures/tests, not product fixes in same change. Security Reviewer: reviews sensitive diffs, does not approve own implementation. Docs/QA: docs and clean-machine validation; no unsupported claims. All follow CONTEXT.md and hand off through STATUS.md, docs/adr, day logs, and PR template.

## 3. Placement and lifetime

Proposed topology: host runner has Orchestrator, Cortex controller, policy/tool bridge, Privacy Gateway, and host-side evidence ledger. Sandbox has target app/tests and a restricted tool executor; no direct egress.

Decision loop is proposed host-side and must be compared with existing runtime on Day 1. Sandbox holds only tool executor; no model credentials or gateway route. Agent state is in controller memory, persisted only as evidence. Agent begins in AGENT stage and ends before teardown. Explain runs after execution on verifier output only.

## 4. Probe Agent contract

Input is typed and minimized: run ID, framework (FastAPI/Express), app base URL/health path/status, discovered endpoint list, sanitized truncated recent logs, test summary, and budgets (defaults below). Never supply source, diffs, env vars, secrets, full tree, or lockfiles.

Allowed: bounded HTTP probes against discovered/policy-listed paths; read sanitized app stdout/stderr; health and latency checks; list stage-7 endpoints; record evidence note; finish with findings. Forbidden: arbitrary file access, shell/process creation, arbitrary network, source access, modifying app/tests/evidence, or model input outside typed schema. Tool bridge enforces these rules; prompts are not a security boundary.

Each finding has ID, severity, title, observation, evidence references, and confidence. Findings without at least one ledger reference are dropped and counted.

## 5. Explain Agent

Input is immutable verifier JSON plus receipt metadata only; no source or logs. Output starts with “Interpretation (not proof):”, is length-capped, and repeats all failed, indeterminate, incomplete, unverified, or reduced-enforcement items without softening them. No tools. Model only through Gateway. Deterministic template fallback is required; text is stored separately and never merged into verdict.

## 6. Tool interface

Controller-to-bridge calls are in-process. Bridge-to-sandbox executor uses one-request/one-response JSON over a Unix socket, the only IPC channel.

Request envelope: version, run_id, call_id, sequence, agent, tool, args, deadline. Response: version, call_id, status (ok/denied/error/timeout), denial reason, result, result hash, truncation flag. Reject unknown schema fields.

| Tool | Runs where | Policy |
|---|---|---|
| http_probe | Executor to app loopback | Discovered/allowlisted path, method/body limits, timeout |
| read_app_log | Executor | App stdout/stderr only; byte/line caps and scrubbing |
| get_health | Executor | Fixed profile health path |
| list_endpoints | Controller | Static stage-7 discovery |
| record_note | Controller | Capped evidence note; no side effects |
| finish | Controller | Ends loop |

No shell, arbitrary file, write, or arbitrary network tool. A new tool requires ADR, policy entry, denial test, and evidence mapping.

For every call: validate schema; check identity/allowlist; check budget; check arguments; write pre-call ledger record with args hash; execute; scrub/truncate; write post-call status/result hash; return. Denials are logged and counted.

## 7. Communication and model use

Orchestrator passes typed AgentTask; controller calls bridge; bridge calls executor; controller calls Gateway with typed InferenceRequest; result returns as AgentResult + AgentActivity. No agent-to-agent messaging. Outputs flow through stored, hashed artifacts.

One provider/model in ADR. Version prompts under cortex/prompts/<agent>/v<N>.md and record prompt hash. Use fixed low temperature; record seed when supported. Validate structured model responses; one repair attempt, then terminate error. Treat model text as hostile: never form shell/path/SQL from it, and validate every tool call. Prompt injection is expected; bridge policy is the actual defense.

## 8. Budgets and AgentActivity

| Limit | Default |
|---|---:|
| Steps | 20 |
| Tool calls | 40 |
| Wall time | 300 s |
| Tokens in + out | 60,000 |
| Returned bytes per tool | 16 KB |
| Concurrent sessions per host | 2 |
| Per-run model cost | Hard cap from API spend policy |

Exceeding any limit ends the agent with budget_exceeded; run continues to teardown. AgentActivity records agent, prompt hash, model, calls (sequence/tool/args hash/status/result hash), denials/reasons, budgets, termination, findings/evidence refs, token/cost data, and Gateway request/response hashes. Ledger call count must equal tool_calls + denied_calls; mismatch means evidence incomplete.

## 9. Failure behavior

| Situation | Required behavior |
|---|---|
| Gateway unreachable | gateway_unavailable; deterministic run continues; receipt says agent unavailable |
| Invalid JSON twice | error; no findings |
| Tool denied | Log/count; return denial; continue |
| Budget exceeded | Terminate; preserve findings as partial |
| More than 5 forbidden denials | Terminate; flag agent_policy_violation |
| Executor crashes | error; teardown proceeds; evidence notes loss |
| Evidence write fails | Mark evidence incomplete |

## 10. Agent tests

Test allowlist/path denials and logging; step/call/token/time budgets; ledger parity; prompt-injection fixture; no-agent verdict invariance; privacy canaries; explain on/off/failing invariance; dropping findings without evidence refs; Gateway outage behavior.

## 11. Hard prohibitions

1. Agent output never determines verdict.
2. No shell, arbitrary file, or arbitrary network access for agents.
3. Never pass source to a model.
4. Never put model credentials or signing key in sandbox.
5. Never merge agent text into verified-fact receipt fields.
6. Never continue as isolated after isolation failure.
7. Never mark evidence complete or cleanup verified without checks.


## Appendix A. Probe task and result examples

The controller provides only allowlisted, sanitized data. Fields such as source files, diffs, environment variables, secrets, dependency lockfiles, and full file trees are forbidden.

~~~json
{
  "run_id": "...",
  "framework_profile": "fastapi",
  "app": {
    "base_url": "http://127.0.0.1:PORT",
    "health_path": "/health",
    "start_status": "healthy"
  },
  "discovered_endpoints": [{ "method": "GET", "path": "/items" }],
  "recent_logs": "sanitized, truncated, size-capped text",
  "test_summary": { "passed": 0, "failed": 0, "failures": ["sanitized title"] },
  "budgets": {
    "max_steps": 20,
    "max_tool_calls": 40,
    "max_seconds": 300,
    "max_tokens": 60000
  }
}
~~~

~~~json
{
  "agent": "probe",
  "run_id": "...",
  "findings": [{
    "id": "F-001",
    "severity": "info",
    "title": "short",
    "observation": "what was observed",
    "evidence_refs": ["ledger_seq:123"],
    "confidence": "medium"
  }],
  "stats": {
    "steps": 0,
    "tool_calls": 0,
    "denied_calls": 0,
    "tokens_in": 0,
    "tokens_out": 0
  },
  "termination": "completed"
}
~~~

Every finding needs a ledger evidence reference. The controller drops findings without references and increments a counter.

## Appendix B. Tool message envelopes

One request and one response are exchanged synchronously. Unknown fields are rejected.

~~~json
{
  "v": 1,
  "run_id": "...",
  "call_id": "uuid",
  "seq": 17,
  "agent": "probe",
  "tool": "http_probe",
  "args": { "method": "GET", "path": "/items", "headers": {}, "body": null },
  "deadline_ms": 5000
}
~~~

~~~json
{
  "v": 1,
  "call_id": "uuid",
  "status": "ok",
  "denial_reason": null,
  "result": {},
  "result_hash": "sha256:...",
  "truncated": false
}
~~~

The bridge validates schema, agent/tool authorization, budgets, and arguments before execution. It records a pre-call entry with args hash, then scrubs/truncates output and records status/result hash. Denials at policy or argument checks also produce ledger entries.

## Appendix C. Prompt and audit rules

Prompts are versioned at cortex/prompts/<agent>/v<N>.md; record prompt hash in AgentActivity. Temperature is fixed and low; record seed when provider supports it. Validate model JSON against schema; permit one repair attempt, then terminate as error. Treat all model text, app responses, and logs as hostile input. Prompt-injection resistance comes from enforced bridge policy, not prompt wording.

AgentActivity includes tool call sequence/tool/args hash/status/result hash; denied counts/reasons; used and allowed budgets; termination; findings/evidence references; model/token/cost details; and Gateway request/response hashes. Ledger call count must equal tool_calls + denied_calls or evidence is incomplete.

## Appendix D. Invariance and failure tests

- With agents disabled, deterministic status and flags are identical except agent section.
- Gateway outage yields gateway_unavailable while the deterministic run continues.
- Explain enabled, disabled, or failing never changes verifier result.
- Agent cannot use a forbidden tool after prompt injection.
- More than five forbidden denials terminates agent and sets agent_policy_violation.
- Evidence write failure marks evidence incomplete.


