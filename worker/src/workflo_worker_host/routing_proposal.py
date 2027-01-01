"""Pure proposal generator for one approved synthetic defect. Never imports the target."""

import ast
import hashlib
import itertools

SOURCE = "28c83587771566a8b5510c8d80d98cc950a9dd6a58446ab7a664108589383c8f"


def propose(source: bytes, priorities: frozenset[str]) -> bytes:
    if hashlib.sha256(source).hexdigest() != SOURCE:
        raise ValueError("unsupported input")
    tree = ast.parse(source)
    route = next(
        f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == "route"
    )
    guard, decision = route.body
    plans = ast.literal_eval(guard.test.values[0].comparators[0])
    condition = decision.value.test.values[1]
    if not isinstance(condition.ops[0], ast.Eq):
        raise TypeError("unexpected predicate")
    existing = ast.literal_eval(condition.comparators[0])
    # Search one additional entitlement. Never evaluate a candidate on this host.
    candidates = [
        pair
        for pair in itertools.combinations(plans, 2)
        if existing in pair and set(pair) == priorities and "free" not in pair
    ]
    if len(candidates) != 1:
        raise ValueError("no unique one-edit proposal")
    left, right = candidates[0]
    original = source.splitlines(keepends=True)
    original[decision.lineno - 1 : decision.end_lineno] = [
        (
            '    return (\n        "priority"\n'
            f'        if state == "active" and plan in ("{left}", "{right}")\n'
            '        else "standard"\n    )\n'
        ).encode()
    ]
    patch = b"".join(original)
    ast.parse(patch)
    return patch


if __name__ == "__main__":
    import os
    import resource
    import sys

    if os.geteuid() == 0:
        raise SystemExit("non-root only")
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    resource.setrlimit(resource.RLIMIT_AS, (128 * 1024 * 1024, 128 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    sys.stdout.buffer.write(
        propose(sys.stdin.buffer.read(16385), frozenset(sys.argv[1:]))
    )
