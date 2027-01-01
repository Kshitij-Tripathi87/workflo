"""Offline adaptive context for operator-approved public Python snapshots.

Read-only inspection, independent of edit grants. Never imports repository code,
reads paths from disk, changes a source snapshot or invokes a model.
"""

import ast
import re
from collections import defaultdict

from workflo_worker_host.diagnose import sha, terms
from workflo_worker_host.retrieve import retrieve
from workflo_worker_host.symbol_repair import DEFS, build

MAX_LINES = 1000
MAX_BYTES = 96000
MAX_WINDOWS = 48
MAX_WINDOW = 160
PATH = re.compile(r"(?:[a-zA-Z0-9_]+/)*[a-zA-Z0-9_]+\.py")


def _validate(files, ticket):
    if (
        type(files) is not dict
        or not 1 <= len(files) <= 500
        or not isinstance(ticket, str)
        or not 1 <= len(ticket.strip()) <= 500
        or any(
            not isinstance(path, str)
            or not PATH.fullmatch(path)
            or not isinstance(src, str)
            or "\r" in src
            or "\x00" in src
            for path, src in files.items()
        )
    ):
        raise ValueError("snapshot scope")
    if sum(len(s.encode()) for s in files.values()) > 4_000_000:
        raise ValueError("snapshot byte budget")
    if len(ticket) > 500 or any(
        len(line.encode()) > 8192 for s in files.values() for line in s.split("\n")
    ):
        raise ValueError("line or ticket budget")


def read_context(files, window):
    """Rehydrate one exact digest-bound read window from the same snapshot."""
    if (
        not isinstance(window, dict)
        or set(window) != {"path", "start", "end", "base", "digest", "reason"}
        or not isinstance(window["path"], str)
        or not PATH.fullmatch(window["path"])
        or window["path"] not in files
        or type(window["start"]) is not int
        or type(window["end"]) is not int
    ):
        raise ValueError("context shape")
    src = files[window["path"]]
    start, end = window["start"], window["end"]
    lines = src.splitlines()
    if (
        not 1 <= start <= end <= len(lines)
        or end - start >= MAX_WINDOW
        or sha(src) != window["base"]
    ):
        raise ValueError("stale context")
    text = "\n".join(lines[start - 1 : end])
    if sha(text) != window["digest"]:
        raise ValueError("context digest")
    return text


def assemble(files, ticket):
    _validate(files, ticket)
    sources = {path: src.splitlines() for path, src in files.items()}
    definitions = {
        path: sorted(
            (
                (min([n.lineno] + [d.lineno for d in n.decorator_list]), n.end_lineno)
                for n in ast.walk(ast.parse(src))
                if isinstance(n, DEFS)
            ),
            key=lambda pair: (pair[1] - pair[0], pair[0]),
        )
        for path, src in files.items()
    }
    indexed = build(files, ticket)
    # Preserve the wider function retrieval baseline. If the repository has
    # no functions, only the AST statement ranking is meaningful.
    function_pool = []
    if any(definitions.values()):
        try:
            function_pool = retrieve(files, ticket)["pool"]
        except ValueError as exc:
            if str(exc) != "empty index":
                raise
    windows = []
    covered = defaultdict(set)
    source_lines = source_bytes = 0
    bases = {path: sha(src) for path, src in files.items()}
    query = terms(ticket)

    def add(path, start, end, reason):
        nonlocal source_lines, source_bytes
        lines = sources[path]
        start, end = max(1, start), min(len(lines), end)
        if end < start:
            return
        if end - start + 1 > MAX_WINDOW:
            # For a long enclosing definition, center the window on local
            # lexical relevance instead of always dropping its trailing body.
            center = max(
                range(start, end + 1),
                key=lambda i: (len(terms(lines[i - 1]) & query), -i),
            )
            start = max(start, min(center - 60, end - MAX_WINDOW + 1))
            end = min(end, start + MAX_WINDOW - 1)
        unseen = [i for i in range(start, end + 1) if i not in covered[path]]
        runs = []
        for i in unseen:
            if not runs or i != runs[-1][-1] + 1:
                runs.append([])
            runs[-1].append(i)
        for run in runs:
            if len(windows) >= MAX_WINDOWS or source_lines + len(run) > MAX_LINES:
                continue
            a, b = run[0], run[-1]
            text = "\n".join(lines[a - 1 : b])
            size = len(text.encode())
            if source_bytes + size > MAX_BYTES:
                continue
            windows.append(
                {
                    "path": path,
                    "start": a,
                    "end": b,
                    "base": bases[path],
                    "digest": sha(text),
                    "reason": reason,
                }
            )
            source_lines += len(run)
            source_bytes += size
            covered[path].update(run)

    # Diversified narrow hits first keep a ranked top-file signal. Then retain
    # whole functions (when reasonably sized) and dependency-expanded spans.
    by_id = {d["id"]: d for d in indexed["pool"]}
    if indexed["initial"]:
        top = by_id[indexed["initial"][0]]
        add(top["path"], top["start"], top["end"], "ranked_statement")
    for d in function_pool:
        add(d["path"], d["start"], d["end"], "function_retrieval")
    # Expand selected anchor context to the nearest complete enclosing
    # definition, or a tight neighborhood for module statements/large bodies.
    for d in indexed["pool"]:
        path, a, b = d["path"], d["start"], d["end"]
        scope = next(
            ((lo, hi) for lo, hi in definitions[path] if lo <= a <= b <= hi),
            None,
        )
        if scope and scope[1] - scope[0] < MAX_WINDOW:
            add(path, *scope, "enclosing_definition")
        add(path, a - 12, b + 12, "statement_neighborhood")
    return {
        "mode": "shadow",
        "execution_allowed": False,
        "edit_authority": False,
        "windows": windows,
        "source_lines": source_lines,
        "source_bytes": source_bytes,
        "ranked_edit_anchor_count": len(indexed["pool"]),
    }
