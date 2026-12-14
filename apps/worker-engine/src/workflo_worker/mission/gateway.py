"""Grant-aware ToolGateway layer.

Wraps the existing ``ToolGateway`` without changing its public contract.
The mapping from logical tool IDs to existing implementations is static,
reviewed code: it cannot be imported, extended or overridden from task
JSON. Every call is validated, budgeted, recorded exactly once with a
monotonic sequence, and surfaced as a bounded action event.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from workflo_schema.contracts.agentic import (
    AgentActionEventV1,
    AgentActionKind,
)
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.common import SCHEMA_VERSION, format_utc_ms

from workflo_worker.agent_tools import ToolGateway, _bounded_args, _bounded_result
from workflo_worker.mission.budget import BudgetExceeded, BudgetManager
from workflo_worker.mission.grants import (
    ExecutionBinding,
    GrantAuthority,
    GrantError,
)

# Static, reviewed mapping: logical tool -> existing implementation.
STATIC_TOOL_MAP: dict[str, str] = {"admission.read": "read_log"}

MAX_SUMMARY_CHARS = 500


class ToolArgumentError(ValueError):
    pass


class GatewayCancelled(Exception):
    """The mission was cancelled before a tool side effect."""


@dataclass(frozen=True)
class GatewayCall:
    tool_id: str
    allowed: bool
    denial_code: str | None
    request_digest: str
    output_digest: str | None
    record: dict
    event: AgentActionEventV1


def validate_tool_arguments(tool_id: str, args: object) -> dict:
    """Strict schema for the one Day 3 tool; extra arguments are denied."""
    if tool_id not in STATIC_TOOL_MAP:
        raise ToolArgumentError(f"unknown tool {tool_id!r}")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ToolArgumentError("arguments must be an object")
    if set(args) - {"lines"}:
        raise ToolArgumentError("unsupported arguments")
    lines = args.get("lines", 1)
    if isinstance(lines, bool) or not isinstance(lines, int) or lines != 1:
        raise ToolArgumentError("lines must be exactly 1")
    return {"lines": 1}


class GrantAwareGateway:
    """One task's gateway: grant checks before every side effect."""

    def __init__(
        self,
        inner: ToolGateway,
        authority: GrantAuthority,
        budget: BudgetManager,
        binding: ExecutionBinding,
        *,
        ledger_path: Path | None = None,
        cancelled: Callable[[], bool] = lambda: False,
        clock: Callable[[], datetime] = lambda: datetime.now(tz=timezone.utc),
    ):
        self._inner = inner
        self._authority = authority
        self._budget = budget
        self._binding = binding
        self._ledger_path = Path(ledger_path) if ledger_path else None
        self._cancelled = cancelled
        self._clock = clock
        self._seq = 0
        self.calls: list[GatewayCall] = []

    # -- public -----------------------------------------------------------

    def call(self, tool_id: str, args: object = None) -> GatewayCall:
        if self._cancelled():
            raise GatewayCancelled("mission cancelled before tool call")
        self._seq += 1
        seq = self._seq
        request_digest = digest_of(
            {"tool": tool_id, "args": _bounded_args(args if isinstance(args, dict) else {})}
        )

        denial: tuple[str, str] | None = None
        output_digest: str | None = None

        # 1. Parse and schema-validate tool name and arguments.
        try:
            clean_args = validate_tool_arguments(tool_id, args)
        except ToolArgumentError as exc:
            clean_args = None
            denial = ("MALFORMED_ARGUMENTS", str(exc))

        # 2-4. Resolve the grant and check expiry, scope, replay, role,
        # tool id, filesystem scope and network policy.
        if denial is None:
            try:
                self._authority.authorize(tool_id, self._budget)
            except GrantError as exc:
                denial = (exc.code, exc.detail)
                # Denied attempts still consume the tool-attempt budget.
                try:
                    self._budget.charge_tool_attempt()
                except BudgetExceeded as budget_exc:
                    denial = (budget_exc.code, budget_exc.detail)
                self._budget.charge_denial()

        # 5. Budget before invoking (counts allowed and denied attempts).
        record: dict = {}
        if denial is None:
            try:
                self._budget.charge_tool_attempt()
            except BudgetExceeded as exc:
                denial = (exc.code, exc.detail)
        if denial is None:
            # 6. Invoke the fixed implementation.
            record = self._inner.call(STATIC_TOOL_MAP[tool_id], clean_args)
            summary = _bounded_result(record.get("result_summary", {}))
            serialized = json.dumps(summary, sort_keys=True)
            # 7. Bound and account output.
            try:
                self._budget.charge_output(len(serialized))
                self._budget.charge_log(len(serialized))
            except BudgetExceeded as exc:
                denial = (exc.code, exc.detail)
            if denial is None and record.get("denied"):
                self._budget.charge_denial()
                denial = ("TOOL_DENIED", str(record.get("reason", "")))
            if denial is None:
                output_digest = digest_of(summary)

        if denial is not None:
            call = self._deny(seq, tool_id, request_digest, denial[0], denial[1])
        else:
            call = self._executed(seq, tool_id, request_digest, output_digest, record)

        # 8. Record exactly one ledger entry and one event.
        self._write_ledger(call)
        self.calls.append(call)
        if denial is not None and denial[0] in {
            "DEADLINE_EXCEEDED",
            "TOOL_BUDGET_EXHAUSTED",
            "OUTPUT_BUDGET_EXHAUSTED",
            "LOG_BUDGET_EXHAUSTED",
        }:
            raise BudgetExceeded(denial[0], denial[1])
        return call

    # -- internal ---------------------------------------------------------

    def _deny(
        self,
        seq: int,
        tool_id: str,
        request_digest: str,
        code: str,
        detail: str = "",
    ) -> GatewayCall:
        event = self._event(
            seq,
            AgentActionKind.DENIED,
            tool_id,
            request_digest,
            output_digest=None,
            denial_code=code,
            summary=f"{tool_id} denied: {code}"[:MAX_SUMMARY_CHARS],
        )
        return GatewayCall(
            tool_id=tool_id,
            allowed=False,
            denial_code=code,
            request_digest=request_digest,
            output_digest=None,
            record={"denied": True, "reason": detail or code},
            event=event,
        )

    def _executed(
        self,
        seq: int,
        tool_id: str,
        request_digest: str,
        output_digest: str | None,
        record: dict,
    ) -> GatewayCall:
        event = self._event(
            seq,
            AgentActionKind.EXECUTED,
            tool_id,
            request_digest,
            output_digest=output_digest,
            denial_code=None,
            summary=f"{tool_id} executed (ok={record.get('ok')})",
        )
        return GatewayCall(
            tool_id=tool_id,
            allowed=True,
            denial_code=None,
            request_digest=request_digest,
            output_digest=output_digest,
            record=record,
            event=event,
        )

    def _write_ledger(self, call: GatewayCall) -> None:
        if self._ledger_path is None:
            return
        self._ledger_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "seq": call.event.sequence_number,
            "ts": call.event.occurred_at,
            "tool": call.tool_id,
            "allowed": call.allowed,
            "denial_code": call.denial_code,
            "request_digest": call.request_digest,
            "output_digest": call.output_digest,
        }
        with self._ledger_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")

    def _event(
        self,
        seq: int,
        action: AgentActionKind,
        tool_id: str,
        request_digest: str,
        *,
        output_digest: str | None,
        denial_code: str | None,
        summary: str,
    ) -> AgentActionEventV1:
        binding = self._binding
        return AgentActionEventV1(
            schema_version=SCHEMA_VERSION,
            event_id=f"{binding.task_id}-evt-{seq}",
            organization_id=binding.organization_id,
            project_id=binding.project_id,
            run_id=binding.run_id,
            attempt_id=binding.attempt_id,
            sandbox_id=binding.sandbox_id,
            task_id=binding.task_id,
            agent_id=binding.agent_id,
            profile_digest=binding.profile_digest,
            sequence_number=seq,
            action=action,
            tool_id=tool_id,
            request_digest=request_digest,
            output_digest=output_digest,
            denial_code=denial_code,
            summary=summary or "tool call",
            occurred_at=format_utc_ms(self._clock()),
        )
