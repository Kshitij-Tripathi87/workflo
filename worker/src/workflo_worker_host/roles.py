"""Static agents running inside the filtered planner process."""

import ast
import hashlib


def locate(files, symbol):
    found = [
        name
        for name, src in files.items()
        if any(
            isinstance(n, ast.FunctionDef) and n.name == symbol
            for n in ast.parse(src).body
        )
    ]
    if len(found) != 1:
        raise ValueError("ambiguous target")
    return found[0]


def revise(change, action):
    if action == "document-trial":
        source = change["source"].replace(
            "    return (",
            "    # Trial accounts pay the standard shipping fee in every region.\n    return (",
            1,
        )
    elif action == "destination-first":
        source = change["source"]
        expr = ast.parse(source).body[-1].body[-1].value.test
        if len(expr.values) != 2 or expr.values[1].left.id != "destination":
            raise ValueError("unexpected rule")
        a, b = [ast.get_source_segment(source, v) for v in expr.values]
        source = source.replace(a + " and " + b, b + " and " + a, 1)
    else:
        raise ValueError("unsupported instruction")
    if change["file"] != "fees.py" or source == change["source"]:
        raise ValueError("revision unavailable")
    change.update(source=source, candidate=hashlib.sha256(source.encode()).hexdigest())


def critique(base, change, symbol):
    old, new = ast.parse(base), ast.parse(change["source"])
    for tree in (old, new):
        (fn,) = [
            n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == symbol
        ]
        if not isinstance(fn.body[-1], ast.Return):
            raise TypeError("return required")
        fn.body[-1] = ast.Pass()
    if ast.dump(old) != ast.dump(new):
        raise ValueError("edit outside target")
