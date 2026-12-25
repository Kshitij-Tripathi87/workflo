"""Bridge the supervisor CLI to the source-checkout PR43 demo fixture."""
from __future__ import annotations
import runpy
import sys
from pathlib import Path


def run_replay(arguments: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[3]
    script = root / "scripts" / "release" / "replay_pr43.py"
    if not script.is_file():
        print("replay-pr43 is available only from a Workflo source checkout.", file=sys.stderr)
        return 2
    sys.argv = [str(script), *(arguments or [])]
    runpy.run_path(str(script), run_name="__main__")
    return 0
