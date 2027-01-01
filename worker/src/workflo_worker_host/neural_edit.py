"""CPU inference for bounded two-condition Python edits. No source evaluation."""

import ast
import hashlib
import json
import math
import re
import sys
import time

if __name__ == "__main__":
    import os

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from edit_weights import WEIGHTS
    from investigate import confine
    from roles import critique
else:
    from workflo_worker_host.edit_weights import WEIGHTS


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


MODEL = digest(json.dumps(WEIGHTS, sort_keys=True, separators=(",", ":")))


def hidden(text, matrix):
    terms = set(re.findall("[a-z]+", text.lower()))
    vectors = [
        row
        for token, row in zip(WEIGHTS["words"], matrix, strict=True)
        if token in terms
    ]
    return [math.tanh(sum(col) / 1000) for col in zip(*vectors, strict=True)]


def retrieve(index, query):
    if not 0 < len(query.strip()) <= 200:
        raise ValueError("query length")

    def vector(value):
        return hidden(value, WEIGHTS["encoder"])

    q = vector(query)
    hits = []
    for path, item in index.items():
        v = vector(path + " " + " ".join(item["symbols"]))
        if not q or not v:
            continue
        score = sum(a * b for a, b in zip(q, v, strict=True)) / (
            math.hypot(*q) * math.hypot(*v)
        )
        if score >= 0.50:
            hits.append(
                {
                    "path": path,
                    "score": round(score, 3),
                    "reason": f"Cosine {score:.2f}",
                }
            )
    return sorted(hits, key=lambda hit: (-hit["score"], hit["path"]))


def decode(instruction):
    if not 4 <= len(instruction) <= 250 or not instruction.isascii():
        raise ValueError("unsupported instruction")
    words = re.findall("[a-z]+", instruction.lower())
    if set(words) & {
        "not",
        "never",
        "except",
        "without",
        "delete",
        "remove",
        "disable",
        "reject",
        "deny",
        "exclude",
        "dont",
        "don",
        "ignore",
        "skip",
        "preserve",
        "retain",
        "keep",
    }:
        raise ValueError("unsupported constraint")
    # Existing grant supplies the expansion operation. Feedback only controls ordering.
    focus = re.split(r"\bbefore\b|\bahead of\b", instruction.lower())[0]
    first, second = WEIGHTS["decoder"]
    h = hidden("extend " + focus, first)
    logits = [
        sum(a * b for a, b in zip(h, col, strict=True)) / 1000
        for col in zip(*second, strict=True)
    ]
    vocab = WEIGHTS["tokens"]
    result = []
    confidence = 1.0
    for i in range(0, len(logits), len(vocab)):
        scores = logits[i : i + len(vocab)]
        best = max(scores)
        confidence = min(confidence, 1 / sum(math.exp(x - best) for x in scores))
        token = vocab[scores.index(best)]
        if token == "END":
            break
        result.append(token)
    if confidence < 0.86 or "in" not in result:
        raise ValueError("uncertain edit")
    return result, round(confidence, 4)


def generate(path, source, new, instruction):
    tree = ast.parse(source)
    fn = tree.body[-1]
    ret = fn.body[-1]
    expr = ret.value
    if (
        not isinstance(expr, ast.IfExp)
        or not isinstance(expr.test, ast.BoolOp)
        or not isinstance(expr.test.op, ast.And)
    ):
        raise TypeError("unsupported rule")
    a, b = expr.test.values
    if not all(
        isinstance(n, ast.Compare)
        and len(n.ops) == 1
        and isinstance(n.ops[0], ast.Eq)
        and isinstance(n.left, ast.Name)
        for n in [a, b]
    ):
        raise ValueError("only equality supported")
    slots = {"A": a.left.id, "B": b.left.id, "NEW": json.dumps(new)}
    for name, node in [
        ("OLD", a.comparators[0]),
        ("VALUE", b.comparators[0]),
        ("YES", expr.body),
        ("NO", expr.orelse),
    ]:
        value = ast.literal_eval(node)
        if not isinstance(value, str):
            raise TypeError("only strings supported")
        slots[name] = json.dumps(value)
    tokens, confidence = decode(instruction)
    line = (
        " ".join(slots.get(t, t) for t in tokens)
        .replace("( ", "(")
        .replace(" )", ")")
        .replace(" ,", ",")
    )
    lines = source.splitlines(keepends=True)
    lines[ret.lineno - 1 : ret.end_lineno] = [" " * ret.col_offset + line + "\n"]
    candidate = "".join(lines)
    return {
        "file": path,
        "base": digest(source),
        "original": source,
        "source": candidate,
        "candidate": digest(candidate),
        "confidence": confidence,
        "tokens": tokens,
    }


if __name__ == "__main__":
    confine()
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise ValueError("request budget")
    req = json.loads(raw)
    if (
        req["permission"] != "propose"
        or len(req["files"]) > 12
        or len(req["targets"]) > 4
    ):
        raise PermissionError("scope")
    started = time.monotonic_ns()
    changes = []
    for path in req["targets"]:
        source = req["files"][path]
        change = generate(path, source, req["literal"], req["instruction"])
        critique(source, change, ast.parse(source).body[-1].name)
        changes.append(change)
    print(
        json.dumps(
            {
                "changes": changes,
                "model": MODEL,
                "micros": (time.monotonic_ns() - started) // 1000,
            }
        )
    )
