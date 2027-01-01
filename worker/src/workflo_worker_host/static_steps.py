"""Read source as data only after installing the P21 kernel filter."""

import ast
import json
import os
import sys

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from engineering import plan
    from investigate import confine, investigate
    from roles import critique, locate, revise

    confine()
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise ValueError("oversize request")
    req = json.loads(raw)
    revision = req.pop("revision", None)
    owners = {locate(req["files"], symbol): symbol for symbol in req["targets"]}
    report = investigate(req, plan)
    index = {}
    for path, src in req["files"].items():
        tree = ast.parse(src)
        index[path] = {
            "digest": report["files"][path],
            "symbols": [
                f.name
                for f in tree.body
                if isinstance(f, (ast.ClassDef, ast.FunctionDef))
            ],
            "imports": [
                n.module
                for n in tree.body
                if isinstance(n, ast.ImportFrom) and n.module
            ],
        }
    for item in report["changes"]:
        if revision:
            revise(item, revision)
        critique(req["files"][item["file"]], item, owners[item["file"]])
        base = ast.parse(req["files"][item["file"]])
        trial = ast.parse(item["source"])
        if len(base.body) != len(trial.body):
            raise ValueError("structural drift")
    report["index"] = index
    print(json.dumps(report))
