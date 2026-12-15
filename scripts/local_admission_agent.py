"""Local, deterministic inspection of a dashboard admission export. No runner access."""

import argparse
import json
import sys
import tempfile
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend(
    [str(ROOT / "packages/workflo-schema/src"), str(ROOT / "apps/worker-engine/src")]
)

from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Admission, Policy
from workflo_worker.agent_runner import execute_step
from workflo_worker.agent_tools import ToolGateway


def evaluate(record):
    if (
        record["format"] != "workflo.admission.v1"
        or record["receipt"] is not None
        or record["trust"] != "unverified"
    ):
        raise ValueError("Unsupported record")
    policy = Policy.model_validate(record["policy"])
    if digest_of(policy.model_dump(mode="json")) != record["policy_digest"]:
        raise ValueError("Policy digest mismatch")
    request = Admission(
        schema_version="2",
        project_id=record["project_id"],
        commit=record["commit"],
        policy_digest=record["policy_digest"],
        profile=policy.profile,
        pool=policy.pool,
        repository=policy.repository,
    )
    if request.commit == "0" * 40:
        raise ValueError("Null revision")
    expected = digest_of(request.model_dump(mode="json"))
    events = [e for e in record["events"] if e["kind"] == "admitted"]
    if len(events) != 1 or events[0]["digest"] != expected:
        raise ValueError("Missing or inconsistent admission")
    if (
        record["attempt_number"] == 1
        and events[0]["attempt_id"] != record["attempt_id"]
    ):
        raise ValueError("First attempt mismatch")
    return {
        "run_id": str(UUID(record["run_id"])),
        "commit": request.commit,
        "admission_digest": expected,
        "admission": "internally consistent",
        "application_execution": "not assessed",
        "qa": "not evaluated",
        "trust": "unverified",
        "receipt": None,
    }


def inspect(path):
    # Never take a tool, path or instruction from the supplied JSON.
    if not path.is_file():
        raise ValueError("Regular JSON file required")
    with path.open("rb") as f:
        data = f.read(131073)
    if len(data) > 131072:
        raise ValueError("Export too large")
    record = json.loads(data)
    # Send only the admission fields and event to the existing read-only tool.
    projection = {
        k: record[k]
        for k in (
            "format",
            "run_id",
            "project_id",
            "commit",
            "policy",
            "policy_digest",
            "attempt_id",
            "attempt_number",
            "receipt",
            "trust",
        )
    }
    projection["events"] = [e for e in record["events"] if e["kind"] == "admitted"]
    line = json.dumps(projection, separators=(",", ":"))
    if len(line) > 8192:
        raise ValueError("Admission too large")
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "admission.jsonl"
        log.write_text(line + "\n")
        trace = Path(folder) / "calls.jsonl"
        gateway = ToolGateway(trace, app_log_path=log)
        observation = execute_step(gateway, {"tool": "read_log", "args": {"lines": 1}})
        if not observation["ok"] or gateway.tool_calls != 1:
            raise ValueError("Observation failed")
        call = json.loads(trace.read_text())
        result = evaluate(json.loads(call.pop("result_summary")["lines"][0]))
        return {
            "agent": "admission-inspector/1",
            "mode": "local",
            "tool_call": call,
            **result,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    try:
        print(json.dumps(inspect(parser.parse_args().record), indent=2))
    except (KeyError, ValueError, TypeError, IndexError, OSError, RecursionError):
        sys.exit(
            "Cannot confirm admission consistency. Check the original export and event history."
        )
