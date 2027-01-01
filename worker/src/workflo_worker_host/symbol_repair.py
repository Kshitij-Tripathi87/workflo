"""Bounded AST-backed repository retrieval and in-memory repair proposals.

No imports or execution of repository modules. Module/class/function headers and
statements are represented by exact, digest-bound line spans.
"""

import ast
import math
from collections import Counter, defaultdict

from workflo_worker_host.diagnose import index, sha, terms

DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def build(files, ticket):
    graph = index(files, ticket)
    docs = []
    counts = Counter()
    for path, src in sorted(files.items()):
        lines = src.splitlines()
        tree = ast.parse(src)
        base = sha(src)
        parents = {
            child: node
            for node in ast.walk(tree)
            for child in ast.iter_child_nodes(node)
        }
        line_starts = Counter(
            n.lineno for n in ast.walk(tree) if isinstance(n, ast.stmt)
        )
        counts["module"] += 1
        for node in ast.walk(tree):
            if not isinstance(node, ast.stmt):
                continue
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue
            scope = []
            p = parents.get(node)
            while p is not None:
                if isinstance(p, DEFS):
                    scope.append(p.name)
                p = parents.get(p)
            scope.reverse()
            kind = "module" if not scope else "statement"
            start, end = node.lineno, node.end_lineno
            if isinstance(node, DEFS):
                kind = "class" if isinstance(node, ast.ClassDef) else "function"
                counts[kind] += 1
                scope.append(node.name)
                # Include definition/decorator headers, never its entire body.
                start = min([start] + [d.lineno for d in node.decorator_list])
                end = node.body[0].lineno - 1
            elif hasattr(node, "body"):
                # Compound statement header: don't provide a destructive whole-body edit.
                body = node.body
                if isinstance(body, list) and body:
                    end = body[0].lineno - 1
            if not start <= end <= len(lines) or end - start > 7:
                continue
            if any(line_starts[i] > 1 for i in range(start, end + 1)):
                continue
            text = "\n".join(lines[start - 1 : end])
            if len(text) > 800:
                continue
            owner = ".".join(scope) or "<module>"
            before = max(1, start - 2)
            after = min(len(lines), end + 2)
            context = "\n".join(lines[before - 1 : after])
            doc = {
                "id": len(docs),
                "path": path,
                "name": owner,
                "kind": kind,
                "start": start,
                "end": end,
                "text": text,
                "context": context,
                "context_start": before,
                "base": base,
                "anchor": sha(text),
            }
            # Identifier scope, statement payload and local context contribute separately.
            doc["words"] = terms(text)
            doc["scope_words"] = terms(owner + " " + path)
            doc["context_words"] = terms(context)
            docs.append(doc)
            counts["anchors"] += 1
    if not docs or len(docs) > 40000:
        raise ValueError("anchor budget")
    q = terms(ticket)
    df = Counter(t for d in docs for t in d["words"] | d["scope_words"])
    weights = {t: math.log1p(len(docs) / (df[t] + 1)) for t in q}
    # Local co-occurrence is a statistical expansion, not neural embeddings.
    co = Counter()
    for d in docs:
        overlap = d["words"] & q
        if overlap:
            mass = sum(weights[t] for t in overlap) / math.sqrt(1 + len(d["words"]))
            for t in d["words"] - q:
                co[t] += mass / math.sqrt(1 + df[t])
    expanded = dict(sorted(co.items(), key=lambda it: (-it[1], it[0]))[:24])
    peak = max(expanded.values(), default=1)

    def weighted(words):
        return sum(weights[t] for t in sorted(words & q))

    file_best = defaultdict(float)
    for d in docs:
        literal = weighted(d["words"])
        scope = weighted(d["scope_words"])
        local = weighted(d["context_words"])
        exact = sum(2 for t in q if t in d["words"] and t in d["scope_words"])
        sem = sum(expanded[t] / peak for t in sorted(d["words"] & expanded.keys()))
        d["score"] = round(
            literal / (1 + len(d["words"]) / 30)
            + 0.65 * scope
            + 0.22 * local
            + exact
            + 0.42 * sem,
            6,
        )
        file_best[d["path"]] = max(file_best[d["path"]], d["score"])
    # Two-stage rerank: local lexical relevance + file neighborhood signal.
    linked = defaultdict(set)
    for a, b, _ in graph["edges"]:
        linked[a].add(b)
        linked[b].add(a)
    for d in docs:
        d["score"] = round(
            d["score"]
            + 0.14 * file_best[d["path"]]
            + 0.06 * max((file_best[p] for p in linked[d["path"]]), default=0),
            6,
        )
        for key in ("words", "scope_words", "context_words"):
            del d[key]
    ranked = sorted(docs, key=lambda d: (-d["score"], d["path"], d["start"], d["id"]))
    # Diversify initial hits across files, but keep the strongest result.
    hits = []
    quotas = Counter()
    for d in ranked:
        if quotas[d["path"]] < 4:
            hits.append(d)
            quotas[d["path"]] += 1
        if len(hits) == 12:
            break
    if len(hits) < min(12, len(ranked)):
        seen = {d["id"] for d in hits}
        hits.extend([d for d in ranked if d["id"] not in seen][: 12 - len(hits)])
    # Bounded expansion individualized to each first-stage selection. Exact same
    # scope / nearby statements outrank heuristic import/call connections.
    by_id = {d["id"]: d for d in ranked}
    related = {}
    for d in hits:
        candidates = [
            c
            for c in ranked
            if c["id"] != d["id"]
            and (
                c["path"] == d["path"]
                and (c["name"] == d["name"] or abs(c["start"] - d["start"]) <= 12)
                or c["path"] in linked[d["path"]]
            )
        ]
        candidates.sort(
            key=lambda c: (
                c["path"] != d["path"],
                c["name"] != d["name"],
                -c["score"],
                abs(c["start"] - d["start"]),
                c["id"],
            )
        )
        related[str(d["id"])] = [c["id"] for c in candidates[:3]]
    pool_ids = list(
        dict.fromkeys(
            [d["id"] for d in hits] + [i for ids in related.values() for i in ids]
        )
    )
    return {
        "pool": [by_id[i] for i in pool_ids],
        "initial": [d["id"] for d in hits],
        "related": related,
        "counts": dict(counts),
        "edges": len(graph["edges"]),
    }


def explore(indexed, chosen):
    initial = indexed["initial"]
    if type(chosen) is not int or chosen not in initial:
        raise ValueError("unknown selection")
    by_id = {d["id"]: d for d in indexed["pool"]}
    # Keep model selection, deterministic top retrieval, then one related span.
    available = list(
        dict.fromkeys([chosen, initial[0], *indexed["related"][str(chosen)]])
    )
    return [by_id[i] for i in available[:3]]


def apply(files, anchors, edits):
    if not isinstance(edits, list) or not 1 <= len(edits) <= 2:
        raise ValueError("edit count")
    by_id = {a["id"]: a for a in anchors}
    if len(by_id) != len(anchors):
        raise ValueError("duplicate grant")
    changes = defaultdict(list)
    total = 0
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {"id", "replacement"}:
            raise ValueError("edit shape")
        i, replacement = edit["id"], edit["replacement"]
        if type(i) is not int or i not in by_id or not isinstance(replacement, str):
            raise ValueError("edit outside selected anchors")
        anchor = by_id[i]
        path = anchor["path"]
        source = files[path]
        start, end = anchor["start"], anchor["end"]
        lines = source.split("\n")
        if not 1 <= start <= end <= len(lines):
            raise ValueError("span")
        old = "\n".join(lines[start - 1 : end])
        if sha(source) != anchor["base"] or sha(old) != anchor["anchor"]:
            raise ValueError("stale anchor")
        total += len(replacement.encode()) + len(old.encode())
        if (
            total > 2400
            or not replacement.strip()
            or replacement.count("\n") > 7
            or any(not (c.isprintable() or c == "\n") for c in replacement)
        ):
            raise ValueError("patch budget")
        import textwrap

        replacement = textwrap.dedent(replacement).strip("\n")
        indent = old.split("\n")[0][
            : len(old.split("\n")[0]) - len(old.split("\n")[0].lstrip())
        ]
        if any(line and not line.strip() for line in replacement.split("\n")):
            raise ValueError("ambiguous whitespace")
        value = "\n".join(
            indent + line if line else "" for line in replacement.split("\n")
        )
        if any(a <= end and start <= b for a, b, _ in changes[path]):
            raise ValueError("overlap")
        changes[path].append((start, end, value))
    result = []
    for path, rows in sorted(changes.items()):
        source = files[path]
        lines = source.split("\n")
        for a, b, value in sorted(rows, reverse=True):
            lines[a - 1 : b] = value.split("\n")
        candidate = "\n".join(lines)
        # Compile only; never import or execute arbitrary historical code.
        compile(candidate, "<candidate>", "exec", dont_inherit=True)
        if ast.dump(ast.parse(candidate)) == ast.dump(ast.parse(source)):
            raise ValueError("no structural change")
        result.append(
            {
                "path": path,
                "base": sha(source),
                "candidate": sha(candidate),
                "edits": [
                    {"start": a, "end": b, "new": value} for a, b, value in sorted(rows)
                ],
            }
        )
    return result
