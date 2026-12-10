# Decision log

## D-AUTH-1 — Single production writer for the 10-13 December 2026 cycle

**Date:** 2026-12-10
**Status:** DECIDED (owner instruction, 10 December 2026 rebaseline, Master Plan v1.1 §1.1)
**Scope:** 10-13 December 2026 emergency cycle only. Does not authorize multiple agents
writing overlapping files, bypassing code review, merging directly to `main`, or starting
CP001-A before its technical prerequisites are met.

**Decision:** Codex/GPT-6 is the sole production implementation writer for this cycle.
DeepSeek V4.1 Flash-1017, Gemini, GLM and MiniMax are review/QA-only for this cycle:
their write permission is limited to their reserved `tests/verification/<agent>` paths.

**Consequence:** The older instruction in `AGENTS.md` / `AGENT-OPERATING-MODEL.md` /
DeepSeek runbook designating DeepSeek as sole production writer is superseded for this
cycle. Repository instruction files were updated together in the same change so no two
active designations coexist. If a later explicit owner instruction changes the writer,
stop and update this log and the repository instructions before any further production
edits.

**History:** This resolves the writer conflict identified in the 10 December repository
inspection (Master Plan v1.1 §0.1 and §1.1). D-AUTH-1 was previously listed as unresolved;
this record resolves it at owner-instruction level.
