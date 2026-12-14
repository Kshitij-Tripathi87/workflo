"""Runtime budget accounting for one deterministic mission.

The effective ceiling is the minimum across mission, profile, task and
operator policy; the supervisor passes that minimum in. Every measurable
budget is checked BEFORE a side effect and updated after it. CPU, memory
and disk are not enforced by the local runtime and are reported as
unavailable instead of silently claimed.
"""

from __future__ import annotations

import time
from typing import Callable

from workflo_schema.contracts.agentic import AgentBudgetV1


class BudgetExceeded(Exception):
    """A measurable budget ran out; the mission stops deterministically."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def effective_budget(*budgets: AgentBudgetV1) -> AgentBudgetV1:
    """Per-field minimum: no component may widen another's ceiling."""
    if not budgets:
        raise ValueError("at least one budget is required")
    values = {}
    for name in type(budgets[0]).model_fields:
        values[name] = min(getattr(budget, name) for budget in budgets)
    return AgentBudgetV1(**values)


class BudgetManager:
    """Monotonic, single-threaded budget accounting for one mission."""

    def __init__(self, ceiling: AgentBudgetV1, clock: Callable[[], float] = time.monotonic):
        self.ceiling = ceiling
        self._clock = clock
        self._started = clock()
        self.tool_attempts = 0
        self.denied_attempts = 0
        self.output_bytes = 0
        self.log_bytes = 0
        self.retries = 0
        self.inference_requests = 0
        self.tokens = 0

    # -- deadline ---------------------------------------------------------

    def elapsed_ms(self) -> int:
        return int((self._clock() - self._started) * 1000)

    def check_deadline(self) -> None:
        elapsed = self.elapsed_ms()
        if elapsed > self.ceiling.max_elapsed_ms:
            raise BudgetExceeded(
                "DEADLINE_EXCEEDED",
                f"{elapsed}ms > {self.ceiling.max_elapsed_ms}ms",
            )

    # -- charges ----------------------------------------------------------

    def charge_tool_attempt(self) -> None:
        """Count the attempt (allowed or denied) before invoking the tool."""
        self.check_deadline()
        if self.tool_attempts + 1 > self.ceiling.max_tool_calls:
            raise BudgetExceeded(
                "TOOL_BUDGET_EXHAUSTED",
                f"{self.tool_attempts + 1} > {self.ceiling.max_tool_calls}",
            )
        self.tool_attempts += 1

    def charge_denial(self) -> None:
        self.denied_attempts += 1

    def charge_output(self, size: int) -> None:
        if self.output_bytes + size > self.ceiling.max_output_bytes:
            raise BudgetExceeded(
                "OUTPUT_BUDGET_EXHAUSTED",
                f"{self.output_bytes + size} > {self.ceiling.max_output_bytes}",
            )
        self.output_bytes += size

    def charge_log(self, size: int) -> None:
        if self.log_bytes + size > self.ceiling.max_log_bytes:
            raise BudgetExceeded(
                "LOG_BUDGET_EXHAUSTED",
                f"{self.log_bytes + size} > {self.ceiling.max_log_bytes}",
            )
        self.log_bytes += size

    def charge_retry(self) -> None:
        if self.retries + 1 > self.ceiling.max_retries:
            raise BudgetExceeded(
                "RETRY_BUDGET_EXHAUSTED",
                f"{self.retries + 1} > {self.ceiling.max_retries}",
            )
        self.retries += 1

    def charge_inference(self, tokens: int = 0) -> None:
        """This profile has no model: any inference request is a hard stop."""
        if (
            self.inference_requests + 1 > self.ceiling.max_inference_requests
            or self.tokens + tokens > self.ceiling.max_tokens
        ):
            raise BudgetExceeded(
                "INFERENCE_NOT_PERMITTED", "profile has no model budget"
            )
        self.inference_requests += 1
        self.tokens += tokens

    # -- reporting --------------------------------------------------------

    def usage(self) -> dict:
        return {
            "tool_attempts": self.tool_attempts,
            "denied_attempts": self.denied_attempts,
            "elapsed_ms": self.elapsed_ms(),
            "output_bytes": self.output_bytes,
            "log_bytes": self.log_bytes,
            "retries": self.retries,
            "inference_requests": self.inference_requests,
            "tokens": self.tokens,
            "cpu_ms": None,
            "peak_memory_mib": None,
            "disk_mib": None,
        }

    def ceilings(self) -> dict:
        data = self.ceiling.model_dump(mode="json")
        for name in ("max_cpu_ms", "max_memory_mib", "max_disk_mib"):
            data[name] = None
        return data
