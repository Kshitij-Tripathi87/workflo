"""Data-only conditional repair planner. No imports, calls or evaluation of input code."""

import ast
import hashlib
import json
import os
import sys
import time
from pathlib import PurePosixPath


def sha(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def plan(files, symbol, cases, *, budget=32):
    if not 1 <= len(files) <= 12 or not 2 <= len(cases) <= 64 or not 1 <= budget <= 32:
        raise ValueError("budget exceeded")
    trace = []

    def event(tool, detail):
        if len(trace) >= budget:
            raise ValueError("tool budget exhausted")
        trace.append(
            {
                "seq": len(trace) + 1,
                "tool": tool,
                "at": time.time_ns() // 1000000,
                "detail": detail,
            }
        )

    matches = []
    for path, source in sorted(files.items()):
        p = PurePosixPath(path)
        if (
            p.is_absolute()
            or ".." in p.parts
            or str(p) != path
            or p.suffix != ".py"
            or not source.isascii()
            or len(source) > 32768
            or len(path) > 120
        ):
            raise ValueError("outside source envelope")
        tree = ast.parse(source)
        event("inspect", path)
        matches.extend(
            (path, f)
            for f in tree.body
            if isinstance(f, ast.FunctionDef) and f.name == symbol
        )
    if len(matches) != 1:
        raise ValueError("ambiguous symbol")
    path, fn = matches[0]
    source = files[path]
    args = [a.arg for a in fn.args.args]
    ret = fn.body[-1]
    if (
        not isinstance(ret, ast.Return)
        or not isinstance(ret.value, ast.IfExp)
        or ret.lineno != ret.end_lineno
    ):
        raise ValueError("unsupported decision")
    expr = ret.value
    if not isinstance(expr.test, ast.BoolOp) or not isinstance(expr.test.op, ast.And):
        raise TypeError("conjunctive rule required")
    yes, no = ast.literal_eval(expr.body), ast.literal_eval(expr.orelse)
    if not all(isinstance(v, str) for v in (yes, no)) or yes == no:
        raise ValueError("invalid outcomes")
    rules = {}
    for c in expr.test.values:
        if not (
            isinstance(c, ast.Compare)
            and isinstance(c.left, ast.Name)
            and c.left.id in args
            and len(c.ops) == 1
            and isinstance(c.ops[0], ast.Eq)
            and c.left.id not in rules
        ):
            raise ValueError("unsupported predicate")
        val = ast.literal_eval(c.comparators[0])
        if not isinstance(val, str):
            raise TypeError("expected strings")
        rules[c.left.id] = val
    if any(
        len(row) != len(args) + 1
        or row[-1] not in (yes, no)
        or not all(isinstance(x, str) and x.isascii() and len(x) <= 80 for x in row)
        for row in cases
    ):
        raise ValueError("invalid controls")

    def fails(edit=None):
        bad = []
        for row in cases:
            values = dict(zip(args, row[:-1], strict=True))
            valid = all(
                values[k] == v or (k, values[k]) == edit for k, v in rules.items()
            )
            if (yes if valid else no) != row[-1]:
                bad.append(row)
        return bad

    broken = fails()
    if not broken or {r[-1] for r in cases} != {yes, no}:
        raise ValueError("failure and negative control required")
    event("diagnose", f"{symbol} · line {ret.lineno} · {len(broken)} failing examples")
    candidates = []
    for k, v in rules.items():
        for alt in sorted({row[args.index(k)] for row in cases} - {v}):
            remaining = fails((k, alt))
            event("evaluate", f"{k} + {alt} · {len(remaining)} mismatches")
            if not remaining:
                candidates.append((k, alt))
    if len(candidates) != 1:
        raise ValueError("no unique single-predicate repair")
    key, value = candidates[0]
    conditions = [
        f"{k} in ({json.dumps(value)}, {json.dumps(v)})"
        if k == key
        else f"{k} == {json.dumps(v)}"
        for k, v in rules.items()
    ]
    lines = source.splitlines(keepends=True)
    indent = " " * ret.col_offset
    if lines[ret.lineno - 1].strip() != ast.get_source_segment(source, ret):
        raise ValueError("refuse adjacent source")
    body = [
        "return (",
        "    " + json.dumps(yes),
        "    if " + " and ".join(conditions),
        "    else " + json.dumps(no),
        ")",
    ]
    lines[ret.lineno - 1] = "".join(indent + line + "\n" for line in body)
    proposed = "".join(lines)
    ast.parse(proposed)
    if len(proposed) > 32768:
        raise ValueError("proposal exceeds budget")
    event("propose", f"{path} · one predicate · {len(cases)} examples satisfied")
    return {
        "file": path,
        "base": sha(source),
        "source": proposed,
        "candidate": sha(proposed),
        "trace": trace,
    }


if __name__ == "__main__":
    import resource

    if os.geteuid() == 0:
        raise SystemExit("non-root only")
    for name, limit in [
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_CPU, 2),
        (resource.RLIMIT_AS, 128 * 1024**2),
    ]:
        resource.setrlimit(name, (limit, limit))
    data = sys.stdin.buffer.read(65537)
    if len(data) > 65536:
        raise SystemExit("request too large")
    req = json.loads(data)
    print(json.dumps(plan(req["files"], req["symbol"], req["cases"])))
