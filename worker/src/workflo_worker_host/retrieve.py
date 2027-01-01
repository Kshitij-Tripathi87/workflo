"""Function retrieval: lexical rarity, corpus distributional similarity, dependency expansion."""

import ast
import math
from collections import Counter, defaultdict

from workflo_worker_host.diagnose import index, sha, terms


def retrieve(files, ticket):
    graph = index(files, ticket)
    docs = []
    for path, source in sorted(files.items()):
        lines = source.splitlines()
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            text = "\n".join(lines[node.lineno - 1 : node.end_lineno])
            docs.append(
                {
                    "path": path,
                    "name": node.name,
                    "start": node.lineno,
                    "end": node.end_lineno,
                    "text": text,
                    "words": terms(text + " " + path + " " + node.name),
                }
            )
    if not docs:
        raise ValueError("empty index")
    query = terms(ticket)
    df = Counter(t for d in docs for t in d["words"])
    # Distributional query expansion from local function co-occurrence. No trained embedding claim.
    co = Counter()
    for d in docs:
        overlap = d["words"] & query
        if overlap:
            for term in d["words"] - query:
                co[term] += sum(1 / max(1, df[q]) for q in overlap) / math.sqrt(
                    len(d["words"])
                )
    sem = {t: v / math.sqrt(df[t]) for t, v in co.items() if df[t] > 1}
    sem = dict(sorted(sem.items(), key=lambda x: (-x[1], x[0]))[:24])
    peak = max(sem.values(), default=1)
    for d in docs:
        words = d.pop("words")
        lex = sum(math.log1p(len(docs) / df[t]) for t in sorted(words & query))
        latent = sum(sem[t] / peak for t in sorted(words & sem.keys()))
        exact = 8 if len(d["name"]) > 3 and d["name"].lower() in ticket.lower() else 0
        d["score"] = round(
            lex / (1 + len(words) / 160)
            + 0.65 * latent
            + exact
            + 2 * len(terms(d["name"]) & query),
            4,
        )
    ranked = sorted(docs, key=lambda d: (-d["score"], d["path"], d["start"]))
    first = ranked[:10]
    linked = {b for a, b, _ in graph["edges"] if a in {d["path"] for d in first[:3]}}
    linked |= {a for a, b, _ in graph["edges"] if b in {d["path"] for d in first[:3]}}
    expansions = [d for d in ranked if d["path"] in linked and d not in first][:6]
    pool = first + expansions
    for i, d in enumerate(pool):
        d["id"] = i
        d["base"] = sha(files[d["path"]])
    return {
        "pool": pool,
        "modules": graph["modules"],
        "edges": len(graph["edges"]),
        "functions": len(docs),
        "expanded": len(expansions),
        "semantic_terms": list(sem),
    }


def apply(files, contexts, edits):
    if not isinstance(edits, list) or not 1 <= len(edits) <= 4:
        raise ValueError("edit count")
    patches = defaultdict(list)
    budget = 0
    for e in edits:
        if (
            set(e) != {"id", "old", "new"}
            or type(e["id"]) != int
            or not isinstance(e["old"], str)
            or not isinstance(e["new"], str)
        ):
            raise ValueError("shape")
        matches = [c for c in contexts if c["id"] == e["id"]]
        if len(matches) != 1:
            raise ValueError("context")
        c = matches[0]
        path = c["path"]
        if sha(files[path]) != c["base"]:
            raise ValueError("stale")
        old, new = e["old"], e["new"]
        budget += len(old.encode()) + len(new.encode())
        if (
            budget > 2500
            or not old.strip()
            or new == old
            or old.count("\n") > 5
            or new.count("\n") > 7
            or any(not (ch.isprintable() or ch == "\n") for ch in old + new)
        ):
            raise ValueError("bounds")
        lines = files[path].split("\n")
        words = old.split("\n")
        loc = [
            i
            for i in range(c["start"] - 1, c["end"] - len(words) + 1)
            if lines[i].lstrip() == words[0].lstrip()
            and lines[i + 1 : i + len(words)] == words[1:]
        ]
        if len(loc) != 1:
            raise ValueError("anchor")
        i = loc[0]
        allowed = {
            n.lineno - 1
            for n in ast.walk(ast.parse(files[path]))
            if isinstance(n, ast.stmt)
            and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))
        }
        if i not in allowed:
            raise ValueError("non-statement")
        indent = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
        replacement = indent + new.lstrip() if new else ""
        if any(a < i + len(words) and i < b for a, b, _ in patches[path]):
            raise ValueError("overlap")
        patches[path].append((i, i + len(words), replacement))
    if len(patches) > 2:
        raise ValueError("files")
    result = []
    for path, rows in sorted(patches.items()):
        lines = files[path].split("\n")
        for a, b, value in sorted(rows, reverse=True):
            lines[a:b] = value.split("\n") if value else []
        candidate = "\n".join(lines)
        if ast.dump(ast.parse(candidate)) == ast.dump(ast.parse(files[path])):
            raise ValueError("no structural change")
        result.append(
            {
                "path": path,
                "base": sha(files[path]),
                "candidate": sha(candidate),
                "edits": [
                    {"start": a + 1, "end": b, "new": value}
                    for a, b, value in sorted(rows)
                ],
            }
        )
    return result
