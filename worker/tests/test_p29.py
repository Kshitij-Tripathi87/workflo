import pytest
from workflo_worker_host.symbol_repair import apply, build, explore

FILES = {
    "src/pkg/settings.py": "LIMIT = 2\n\nclass Config:\n    enabled = False\n\ndef calculate(value):\n    return value + LIMIT\n",
    "src/pkg/worker.py": "from .settings import calculate\n\ndef work(value):\n    return calculate(value)\n",
}


def test_module_class_statement_and_expansion():
    result = build(FILES, "Config enabled LIMIT calculate")
    assert result["counts"]["module"] == 2
    assert result["counts"]["class"] == 1
    assert result["counts"]["function"] == 2
    assert result["edges"] >= 1
    assert {d["kind"] for d in result["pool"]} == {
        "module",
        "class",
        "function",
        "statement",
    }
    assert len(explore(result, result["initial"][0])) <= 3
    with pytest.raises(ValueError):
        explore(result, True)
    with pytest.raises(ValueError):
        explore(result, -1)


def test_exact_scope_hash_and_parser_constraints():
    result = build(FILES, "LIMIT setting")
    anchor = next(d for d in result["pool"] if d["text"] == "LIMIT = 2")
    patch = apply(FILES, [anchor], [{"id": anchor["id"], "replacement": "LIMIT = 3"}])
    assert patch[0]["edits"] == [{"start": 1, "end": 1, "new": "LIMIT = 3"}]
    for bad in ["LIMIT = (", "return 1", "LIMIT = 2 # comment", ""]:
        with pytest.raises((ValueError, SyntaxError)):
            apply(FILES, [anchor], [{"id": anchor["id"], "replacement": bad}])
    with pytest.raises(ValueError):
        apply(FILES, [anchor], [{"id": -1, "replacement": "LIMIT = 0"}])
    with pytest.raises(ValueError):
        apply(
            {**FILES, anchor["path"]: FILES[anchor["path"]] + "\n"},
            [anchor],
            [{"id": anchor["id"], "replacement": "LIMIT = 3"}],
        )
    with pytest.raises(ValueError):
        apply(FILES, [anchor], [{"id": anchor["id"], "replacement": "LIMIT = 3"}] * 2)


def test_duplicate_source_lines_are_distinct_spans():
    files = {"x.py": "def a():\n    return 1\n\ndef b():\n    return 1\n"}
    result = build(files, "b return")
    a = next(
        d
        for d in result["pool"]
        if d["name"] == "b" and d["text"].strip() == "return 1"
    )
    assert (
        apply(files, [a], [{"id": a["id"], "replacement": "return 2"}])[0]["edits"][0][
            "start"
        ]
        == 5
    )


def test_model_grant_is_bound_to_scope_profile_and_payload():
    import hashlib
    import json
    import time

    from workflo_worker_host.repair_model import validate_request

    payload = {"ticket": "LIMIT", "index": build(FILES, "LIMIT"), "profile": "compact"}
    grant = {
        "mode": "shadow",
        "execution_allowed": False,
        "model": "3B",
        "scope": "sha256:" + "0" * 64,
        "expires": time.time() + 20,
        "context": hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()
        ).hexdigest(),
    }
    assert validate_request({"grant": grant, "payload": payload}, "3B") == payload
    for change in (
        {"execution_allowed": True},
        {"mode": "production"},
        {"model": "7B"},
        {"expires": time.time() - 1},
        {"scope": "fake"},
    ):
        with pytest.raises((ValueError, PermissionError)):
            validate_request({"grant": {**grant, **change}, "payload": payload}, "3B")
    with pytest.raises(PermissionError):
        validate_request(
            {"grant": grant, "payload": {**payload, "ticket": "different"}}, "3B"
        )


def test_multifile_and_definition_header_edits_are_exact():
    result = build(FILES, "calculate work LIMIT")
    anchors = result["pool"]
    a = next(
        d
        for d in anchors
        if d["path"] == "src/pkg/settings.py"
        and d["text"].strip() == "return value + LIMIT"
    )
    b = next(
        d
        for d in anchors
        if d["path"] == "src/pkg/worker.py"
        and d["text"].strip() == "return calculate(value)"
    )
    patch = apply(
        FILES,
        [a, b],
        [
            {"id": a["id"], "replacement": "return value - LIMIT"},
            {"id": b["id"], "replacement": "return calculate(value) + 1"},
        ],
    )
    assert len(patch) == 2
    assert patch[0]["edits"][0]["new"] == "    return value - LIMIT"
    assert patch[1]["edits"][0]["new"] == "    return calculate(value) + 1"
    header = next(
        d for d in anchors if d["name"] == "calculate" and d["kind"] == "function"
    )
    out = apply(
        FILES,
        [header],
        [{"id": header["id"], "replacement": "def calculate(value=0):"}],
    )
    assert out[0]["edits"][0]["start"] == out[0]["edits"][0]["end"] == 6
    with pytest.raises(ValueError):
        build({"../x.py": "x = 1\n"}, "x")
