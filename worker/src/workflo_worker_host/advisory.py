"""Local-only, one-shot advisory model client and symbol/dependency retrieval."""

import http.client
import json
import re
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    scope: str
    backend: str
    model: str
    expires: int


class Advisory:
    """One instance per authorized job. No caller prompt, repository bytes or tools."""

    def __init__(self, policy=None):
        self.policy = policy
        self.lock = threading.Lock()
        self.spent = False

    def recommend(self, scope, files, callers):
        p = self.policy
        with self.lock:
            if (
                not p
                or not scope
                or scope != p.scope
                or time.time() >= p.expires
                or self.spent
                or p.backend not in ("ollama", "llama.cpp")
                or not re.fullmatch(r"[a-zA-Z0-9._:/-]{1,80}", p.model)
            ):
                raise PermissionError("model denied")
            if (
                type(files) is not int
                or not 1 <= files <= 12
                or type(callers) is not int
                or not 0 <= callers <= 32
            ):
                raise ValueError("invalid observations")
            self.spent = True
        prompt = f"Static review of {files} files and {callers} direct callers. Choose one review focus. Reply only with callers or conditions."
        ollama = p.backend == "ollama"
        body = {"model": p.model, "stream": False}
        if ollama:
            body.update(prompt=prompt, options={"num_predict": 8, "temperature": 0})
        else:
            body.update(
                messages=[{"role": "user", "content": prompt}],
                max_tokens=8,
                temperature=0,
            )
        conn = http.client.HTTPConnection(
            "127.0.0.1", 11434 if ollama else 8080, timeout=2
        )
        try:
            conn.request(
                "POST",
                "/api/generate" if ollama else "/v1/chat/completions",
                json.dumps(body),
                {"Content-Type": "application/json"},
            )
            r = conn.getresponse()
            raw = r.read(8193)
            if r.status != 200 or len(raw) > 8192 or time.time() >= p.expires:
                raise ValueError("model unavailable")
            reply = json.loads(raw)
            if reply["model"] != p.model:
                raise ValueError("model mismatch")
            answer = (
                reply["response"]
                if ollama
                else reply["choices"][0]["message"]["content"]
            ).strip()
            if answer not in ("callers", "conditions"):
                raise ValueError("invalid recommendation")
            return answer
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            AttributeError,
            TypeError,
            KeyError,
            IndexError,
            RecursionError,
        ) as exc:
            raise RuntimeError("no verified recommendation") from exc
        finally:
            conn.close()


# Explicit vocabulary keeps domain matches explainable without sending text to a model.
CONCEPTS = (
    "shipping delivery freight postage shipment",
    "fee fees cost charge charged waived price pricing",
    "checkout quote cart basket",
    "label labels display caption",
    "plan subscription subscribers tier account",
    "region destination domestic foreign location",
    "trial evaluation introductory",
)


def terms(text):
    words = set(re.findall("[a-z]+", text.lower()))
    for group in CONCEPTS:
        if words.intersection(group.split()):
            words.update(group.split())
    return words


def search(index, references, query):
    if not 1 <= len(query.strip()) <= 200:
        raise ValueError("search length")
    words = terms(query)
    scores = {}
    for path, item in index.items():
        matches = words & terms(path[:-3] + " " + " ".join(item["symbols"]))
        if matches:
            scores[path] = (len(matches), "Symbol or concept")
    for edge in references:
        if edge["definition"] in scores and scores[edge["definition"]][0] > 0:
            scores.setdefault(edge["caller"], (0, "Direct caller"))
    return [
        {"path": path, "reason": scores[path][1]}
        for path in sorted(scores, key=lambda name: (-scores[name][0], name))
    ]
