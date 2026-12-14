"""Deterministic Day 3 mission runtime (registry, compiler, grants, budget).

The supervisor executes one fixed mission template sequentially with no
model, no shell, no repository execution and no parallel agents. Its output
is an admission-consistency observation, never application QA, execution
verification, trust or a receipt.
"""

from workflo_worker.mission.registry import (
    PROFILE_ID,
    PROFILE_VERSION,
    TASK_TYPE,
    TOOL_ID,
    build_builtin_registry,
)

__all__ = [
    "PROFILE_ID",
    "PROFILE_VERSION",
    "TASK_TYPE",
    "TOOL_ID",
    "build_builtin_registry",
]
