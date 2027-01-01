"""Ticket retrieval and in-memory edits. No repository code is loaded."""

import ast
import hashlib
import math
import re
from collections import Counter, defaultdict


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def terms(s):
    s = re.sub("([a-z])([A-Z])", r"\1 \2", s)
    tokens = {word for word in re.findall("[a-z0-9]+", s.lower()) if len(word) > 1} - {
        "and",
        "or",
        "the",
        "that",
        "this",
        "is",
        "fix",
        "in",
        "on",
        "for",
        "of",
        "to",
        "if",
        "when",
        "with",
        "from",
        "an",
        "as",
        "not",
        "at",
        "by",
        "should",
        "use",
    }

    return tokens | {re.sub(r"(ing|ed|es|s)$", "", x) for x in tokens if len(x) > 5}


def index(files, ticket):
    if (
        not 0 < len(files) <= 500
        or sum(len(s) for s in files.values()) > 4_000_000
        or not 1 <= len(ticket) <= 500
    ):
        raise ValueError("budget")
    modules = {}
    for path in files:
        if not re.fullmatch(r"(?:\w+/)*\w+\.py", path):
            raise ValueError("invalid path")
        modules[
            path.removeprefix("src/")[:-3].replace("/", ".").removesuffix(".__init__")
        ] = path
    edges = set()
    docs = []
    anchors = {}
    owners = defaultdict(set)
    calls = []
    for mod, path in sorted(modules.items()):
        source = files[path]
        tree = ast.parse(source)
        lines = source.splitlines()
        package = mod if path.endswith("/__init__.py") else mod.rpartition(".")[0]
        for node in ast.walk(tree):
            imports = []
            if isinstance(node, ast.ImportFrom):
                parts = (
                    package.split(".")[: len(package.split(".")) - node.level + 1]
                    if node.level
                    else []
                )
                root = ".".join(parts + ([node.module] if node.module else []))
                imports = [root] + [root + "." + a.name for a in node.names]
            if isinstance(node, ast.Import):
                imports = [a.name for a in node.names]
            for dep in imports:
                if dep in modules and modules[dep] != path:
                    edges.add((path, modules[dep], "import"))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                calls.append((path, node.func.id))
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                owners[node.name].add(path)
                anchors[(path, node.lineno)] = sorted(
                    {
                        stmt.lineno
                        for stmt in ast.walk(node)
                        if isinstance(stmt, ast.stmt)
                        and stmt is not node
                        and not (
                            isinstance(stmt, ast.Expr)
                            and isinstance(stmt.value, ast.Constant)
                        )
                    }
                )
                end = node.end_lineno
                if isinstance(node, ast.ClassDef):
                    end = min(end, node.lineno + 3)
                body = "\n".join(lines[node.lineno - 1 : end])
                docs.append((path, node.name, node.lineno, end, terms(body)))
        docs.append((path, "<module>", 1, len(lines), terms(source)))
    for path, name in calls:
        if len(owners[name]) == 1 and path not in owners[name]:
            edges.add((path, next(iter(owners[name])), "possible call"))
    query = terms(ticket)
    df = Counter(t for *_, words in docs for t in words)

    def score(words):
        return sum(
            math.log((len(docs) + 1) / (df[t] + 0.5)) for t in sorted(words & query)
        )

    text = {
        path: [terms(line) for line in src.splitlines()] for path, src in files.items()
    }
    ranked = []
    for path, name, start, end, words in docs:
        if end < start:
            continue
        weight = (
            score(words) / (1 + len(words) / 150)
            + 1.2 * score(terms(name))
            + (12 if name.lower() in ticket.lower() and len(name) > 4 else 0)
            + len(query & words) ** 1.65
            + score(terms(path)) * 0.35
        )
        if weight:
            ranked.append((weight, path, name, start, end))
    best = {}
    for weight, path, *_ in ranked:
        best[path] = max(weight, best.get(path, 0))
    link = defaultdict(float)
    for a, b, _ in edges:
        for x, y in ((a, b), (b, a)):
            link[x] = max(link[x], best.get(y, 0) * 0.09)
    rows = []
    for weight, path, name, start, end in ranked:
        lines = files[path].splitlines()

        def local(i, path=path, name=name, start=start, end=end):
            direct = text[path][i - 1] - terms(name)
            neighbors = set().union(
                *text[path][max(start - 1, i - 4) : min(end, i + 3)]
            )
            return (
                score(direct) + 0.75 * score(neighbors) + len(query & neighbors) ** 1.7
            )

        options = anchors.get((path, start)) if name != "<module>" else None
        line = max(options or range(start, end + 1), key=local)
        explicit = (
            "_" in name
            and re.search(r"\b" + re.escape(name) + r"\b", ticket) is not None
        )
        if explicit:
            weight += 100
            if options and len(options) <= 4:
                line = options[len(options) // 2]
        weight += local(line) * 0.6
        rows.append(
            {
                "path": path,
                "symbol": name,
                "explicit": explicit,
                "line": line,
                "start": start,
                "end": end,
                "score": round(weight + link[path], 4),
            }
        )
    rows.sort(key=lambda r: (-r["score"], r["path"], r["line"]))
    return {"ranking": rows[:12], "edges": sorted(edges), "modules": len(files)}


def addresses(text):
    return {
        node.lineno
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.stmt)
        and not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))
    }


def windows(files, graph):
    rows = []
    named = [r for r in graph["ranking"] if r.get("explicit")]
    seen = set()
    for hit in named or graph["ranking"]:
        path = hit["path"]
        if path in seen and not named:
            continue
        seen.add(path)
        lines = files[path].splitlines()
        n = hit["line"]
        lo = max(1, n - 7)
        hi = min(len(lines), n + 10)
        if named:
            lo = max(hit["start"], n - 5)
            hi = min(hit["end"], n + 6)
        allowed = sorted(
            i
            for i in addresses(files[path])
            if lo <= i <= hi and not (named and i == hit["start"])
        )
        if not allowed:
            continue
        rows.append(
            {
                "path": path,
                "allowed": allowed,
                "base": sha(files[path]),
                "symbol": hit["symbol"],
                "start": lo,
                "end": hi,
                "context": "\n".join(f"{i}: {lines[i - 1][:160]}" for i in allowed),
            }
        )
        if len(rows) == 2:
            break
    return rows


def bounded(files, contexts, edits):
    if not isinstance(edits, list) or not 1 <= len(edits) <= 4 or len(contexts) > 2:
        raise ValueError("edit count")
    staged = {}
    changed = []
    total = 0
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {"file", "line", "code"}:
            raise ValueError("shape")
        i, n, code = edit["file"], edit["line"], edit["code"]
        if (
            type(i) != int
            or not 0 <= i < len(contexts)
            or type(n) != int
            or not isinstance(code, str)
        ):
            raise ValueError("address")
        ctx = contexts[i]
        path = ctx["path"]
        if not ctx["start"] <= n <= ctx["end"] or sha(files[path]) != ctx["base"]:
            raise ValueError("outside context or stale")
        if n not in addresses(files[path]) or n not in ctx["allowed"]:
            raise ValueError("non-statement")
        lines = staged.setdefault(path, files[path].split("\n"))
        if any(c["path"] == path and c["line"] == n for c in changed):
            raise ValueError("overlap")
        original = lines[n - 1]
        total += len(code.encode()) + len(original.encode())
        if (
            total > 2048
            or code.count("\n") > 3
            or not code.strip()
            or any(not ch.isprintable() and ch != "\n" for ch in code)
        ):
            raise ValueError("size or controls")
        after = original[: len(original) - len(original.lstrip())] + code.lstrip()
        if not original.strip() or original.rstrip() == after.rstrip():
            raise ValueError("unchanged")
        lines[n - 1] = after
        changed.append({"path": path, "line": n, "before": original, "after": after})
    candidates = {}
    for path, lines in staged.items():
        value = "\n".join(lines)
        if ast.dump(ast.parse(value)) == ast.dump(ast.parse(files[path])):
            raise ValueError("no structural change")
        candidates[path] = sha(value)
    return {"changes": changed, "candidates": candidates}
