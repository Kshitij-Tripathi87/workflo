"""Shadow-only Python incident localization and coordinated edit proposals."""

import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def locate(files, ticket):
    """Rank by incident terms, then group matching sites by source file."""
    terms = set(re.findall("[a-z]+", ticket.lower()))
    hits = []
    if len(files) > 200 or sum(len(s) for s in files.values()) > 2_000_000:
        raise ValueError("snapshot budget")
    for path, text in files.items():
        tree = ast.parse(text)
        lines = text.splitlines()
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for node in ast.walk(fn):
                score = 0
                if (
                    isinstance(node, ast.ExceptHandler)
                    and node.name
                    and isinstance(node.type, ast.Name)
                    and node.type.id.lower() in terms
                ):
                    for stmt in node.body:
                        if (
                            isinstance(stmt, ast.Raise)
                            and stmt.cause is None
                            and isinstance(stmt.exc, ast.Call)
                            and isinstance(stmt.exc.func, ast.Name)
                        ):
                            score = 2 + int(stmt.exc.func.id.lower() in terms)
                            hits.append(
                                (
                                    score,
                                    path,
                                    stmt.lineno,
                                    "cause",
                                    node.name,
                                    lines[stmt.lineno - 1],
                                )
                            )
                if fn.name.lower() not in terms or "none" not in terms:
                    continue
                if (
                    isinstance(node, ast.Compare)
                    and len(node.ops) == 1
                    and isinstance(node.ops[0], ast.NotIn)
                    and isinstance(node.left, ast.Constant)
                    and node.left.value in terms
                    and isinstance(node.comparators[0], ast.Name)
                ):
                    hits.append(
                        (
                            3,
                            path,
                            node.lineno,
                            "membership",
                            node.comparators[0].id,
                            lines[node.lineno - 1],
                        )
                    )
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "setdefault"
                    and isinstance(node.func.value, ast.Name)
                    and len(node.args) == 2
                    and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value in terms
                ):
                    hits.append(
                        (
                            2,
                            path,
                            node.lineno,
                            "default",
                            node.func.value.id,
                            lines[node.lineno - 1],
                        )
                    )
    ranked = sorted(set(hits), key=lambda x: (-x[0], x[1], x[2]))
    if not ranked or len(ranked) > 8 or len({h[1] for h in ranked}) > 4:
        raise ValueError("no bounded hypothesis")
    return ranked


def generate(runtime, weights, grant, scope, ticket, hits, feedback):
    from workflo_worker_host.local_coder import MODEL

    payload = json.dumps([ticket, hits, feedback])
    if (
        os.geteuid() == 0
        or not scope
        or grant["scope"] != scope
        or grant["mode"] != "shadow"
        or grant["model"] != MODEL
        or not 0 < grant["expires"] - time.time() <= 300
        or not 1 <= len(hits) <= 8
        or len(payload) > 4096
        or grant["context"] != hashlib.sha256(payload.encode()).hexdigest()
    ):
        raise PermissionError("unapproved inference")
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [
                str(Path(runtime).absolute()),
                "-IB",
                str(Path(__file__).resolve()),
                str(Path(weights).absolute()),
            ],
            env={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "2"},
            cwd=tmp,
            input=payload.encode(),
            capture_output=True,
            timeout=min(120, max(1, grant["expires"] - time.time())),
            check=True,
        )
    output = json.loads(result.stdout)
    if time.time() >= grant["expires"]:
        raise PermissionError("expired")
    fragment = output["fragment"]
    edits = []
    for _, path, num, kind, var, source in hits:
        if kind == "cause" and fragment in ("from exc", "from None", "from exc.args"):
            after = source + " " + fragment.replace("exc", var)
        elif kind in ("membership", "default") and fragment in (
            "is None",
            "is not None",
            "== False",
            "is True",
        ):
            if kind == "membership":
                m = re.search(r'("[a-z_]+") not in (\w+):$', source)
                after = source[: m.start()] + f"{var}.get({m[1]}) {fragment}:"
            else:
                m = re.fullmatch(
                    r'(\s*)(\w+)\.setdefault\(("[a-z_]+"), (\w+)\)', source
                )
                after = f"{m[1]}if {var}.get({m[3]}) {fragment}:\n{m[1]}    {var}[{m[3]}] = {m[4]}"
        else:
            raise ValueError("unexpected edit")
        edits.append({"path": path, "line": num, "before": source, "after": after})
    return {**output, "edits": edits}


def infer():
    sys.path.insert(0, str(Path(__file__).parent))
    from local_coder import MODEL, restrict

    restrict()
    import llama_cpp

    if llama_cpp.__version__ != "0.3.38":
        raise ValueError("runtime drift")
    with open(sys.argv[1], "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MODEL:
            raise ValueError("weight drift")
        llm = llama_cpp.Llama(
            model_path=f"/proc/self/fd/{f.fileno()}",
            verbose=False,
            n_ctx=1024,
            n_threads=3,
            n_threads_batch=3,
            n_gpu_layers=0,
            seed=26,
        )
        ticket, hits, feedback = json.load(sys.stdin)
        if hits[0][3] == "cause":
            prefix = "except Exception as exc:\n    raise ValueError(str(exc))"
            grammar = 'root ::= " from " ("exc" | "None" | "exc.args")'
        else:
            prefix = 'if options.get("cls")'
            grammar = (
                'root ::= " " ("is None" | "is not None" | "== False" | "is True")'
            )
        if isinstance(feedback, dict):
            rejected = feedback["rejected"]
            options = (
                ["from exc", "from None", "from exc.args"]
                if hits[0][3] == "cause"
                else ["is None", "is not None", "== False", "is True"]
            )
            remaining = [item for item in options if item not in rejected]
            if len(remaining) < 2:
                raise ValueError("insufficient alternatives")
            grammar = "root ::= " + " | ".join(
                json.dumps(" " + item) for item in remaining
            )
            feedback = feedback["reason"]
        context = "\n".join(h[-1].strip() for h in hits)
        prompt = f"<|im_start|>system\nComplete the last Python statement. Return only the missing suffix.<|im_end|>\n<|im_start|>user\n{ticket}\nAffected code:\n{context}\n{feedback}\nUse the same rule at all sites.<|im_end|>\n<|im_start|>assistant\n{prefix}"
        result = llm(
            prompt,
            temperature=0,
            max_tokens=10,
            grammar=llama_cpp.LlamaGrammar.from_string(grammar, verbose=False),
        )
        print(
            json.dumps(
                {
                    "fragment": result["choices"][0]["text"].strip(),
                    "tokens": result["usage"]["total_tokens"],
                    "prompt": hashlib.sha256(prompt.encode()).hexdigest(),
                }
            )
        )


if __name__ == "__main__":
    infer()
