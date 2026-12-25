"""The workload cannot replenish the planner's step budget."""
import os
import json

import pytest

from sandbox_runtime import planner


@pytest.fixture
def configure(monkeypatch):
    monkeypatch.setattr(planner, "llm_config_from_env", lambda: {"mode": "gateway"})
    monkeypatch.setattr(planner, "_wait_for_observations",
                        lambda *args: {"observations": [], "tool_calls": 0})


def test_host_reserves_steps_even_if_agent_reports_zero(configure, tmp_path, monkeypatch):
    remaining = []

    def plan(cfg, url, obs, batches, calls, **kwargs):
        remaining.append(calls)
        return {"steps": [{"tool": "http_get"}]}, {"requests": 1, "input_tokens": 10}

    monkeypatch.setattr(planner, "call_gateway", plan)
    result = planner.run_planner_loop(tmp_path, "http://app.workflo.internal", max_tool_calls=2)
    assert remaining == [2, 1]
    assert result["inference_provenance"]["input_tokens"] == 20


def test_no_partial_batch_when_too_many_actions(configure, tmp_path, monkeypatch):
    monkeypatch.setattr(planner, "call_gateway", lambda *args, **kw: (
        {"steps": [{"tool": "http_get"}] * 2}, {}))
    with pytest.raises(planner.PlannerUnavailable, match="budget"):
        planner.run_planner_loop(tmp_path, "http://app.workflo.internal", max_tool_calls=1)
    assert json.loads((tmp_path / "plan.json").read_text()) == {"seq": 1, "done": True, "steps": []}


@pytest.mark.parametrize("reported", [-1, 1.25, "0", True])
def test_invalid_agent_count_stops_planner(configure, tmp_path, monkeypatch, reported):
    monkeypatch.setattr(planner, "call_gateway", lambda *args, **kw: (
        {"steps": [{"tool": "http_get"}]}, {}))
    monkeypatch.setattr(planner, "_wait_for_observations",
                        lambda *args: {"tool_calls": reported})
    with pytest.raises(planner.PlannerUnavailable, match="count"):
        planner.run_planner_loop(tmp_path, "http://app.workflo.internal")


@pytest.mark.skipif(os.name != "posix", reason="Linux process group cleanup")
def test_rejected_plan_stops_waiting_agent(tmp_path, monkeypatch):
    import asyncio
    import subprocess
    import sys
    from sandbox_runtime.config import RunConfig
    from sandbox_runtime.evidence import EvidenceCollector
    from sandbox_runtime.workloads import agent

    def reject(*args, **kwargs):
        raise planner.PlannerUnavailable("over budget")

    monkeypatch.setattr(planner, "llm_config_from_env", lambda: {"mode": "gateway"})
    monkeypatch.setattr(planner, "llm_available", lambda cfg: True)
    monkeypatch.setattr(planner, "run_planner_loop", reject)
    config = RunConfig(sandbox_id="budget", agent_planner=True, timeout_seconds=10)
    evidence = EvidenceCollector(tmp_path / "evidence")
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"],
                            start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        monkeypatch.setattr(agent, "run_bwrap", lambda cfg: proc)
        with pytest.raises(RuntimeError, match="planner loop failed"):
            asyncio.run(agent.run_agent_workload(config, evidence))
        assert proc.returncode is not None and proc.returncode < 0
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=3)
