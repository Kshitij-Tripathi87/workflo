import hashlib

import pytest
from workflo_worker_host.adaptive_context import assemble, read_context

FILES = {
    "src/pkg/settings.py": (
        "LIMIT = 2\n\nclass Config:\n    def calculate(self, value):\n"
        "        adjustment = value + LIMIT\n        return adjustment\n"
    ),
    "src/pkg/worker.py": (
        "from .settings import Config\n\n"
        "def work(value):\n    return Config().calculate(value)\n"
    ),
}


def test_context_preserves_full_function_and_boundaries():
    result = assemble(FILES, "Config calculate adjustment LIMIT")
    assert result["mode"] == "shadow"
    assert result["execution_allowed"] is False
    assert result["edit_authority"] is False
    assert result["windows"]
    covered = {
        (w["path"], line)
        for w in result["windows"]
        for line in range(w["start"], w["end"] + 1)
    }
    assert len(covered) == result["source_lines"]
    assert {("src/pkg/settings.py", i) for i in (4, 5, 6)} <= covered
    assert "src/pkg/worker.py" in {p for p, _ in covered}
    assert (
        sum(len(read_context(FILES, w).encode()) for w in result["windows"])
        == result["source_bytes"]
    )
    assert result == assemble(
        dict(reversed(list(FILES.items()))), "Config calculate adjustment LIMIT"
    )


def test_large_context_is_bounded_and_scope_is_not_edit_permission():
    files = {
        "large.py": "def calc(x):\n"
        + "".join(f"    x += {i}\n" for i in range(1000))
        + "    return x\n"
    }
    result = assemble(files, "calc return")
    assert result["source_lines"] <= 1000
    assert result["source_bytes"] <= 96000
    assert len(result["windows"]) <= 48
    assert all(w["end"] - w["start"] < 160 for w in result["windows"])
    assert not any("replacement" in w or "allowed" in w for w in result["windows"])
    first = result["windows"][0]
    with pytest.raises(ValueError):
        read_context({"large.py": files["large.py"] + "\n"}, first)
    with pytest.raises(ValueError):
        read_context(files, {**first, "start": True})
    with pytest.raises(ValueError):
        read_context(files, {**first, "digest": hashlib.sha256(b"x").hexdigest()})
    with pytest.raises(ValueError):
        read_context(files, {**first, "path": "../large.py"})
    with pytest.raises(ValueError):
        read_context(files, {**first, "end": first["end"] + 1})


def test_module_only_and_path_input_constraints():
    result = assemble({"settings.py": "LIMIT = 2\nENABLED = False\n"}, "LIMIT")
    assert result["source_lines"] == 2
    for bad in ({"../settings.py": "x = 1"}, {"x.py": "x=1\r\n"}, {"x.py": "a" * 8193}):
        with pytest.raises(ValueError):
            assemble(bad, "x")
    with pytest.raises(ValueError):
        assemble({"x.py": "x = 1"}, " ")


def test_local_inference_rejects_forged_anchor_schema():
    import copy
    import json
    import time

    from workflo_worker_host.repair_model import validate_request
    from workflo_worker_host.symbol_repair import build

    payload = {"ticket": "LIMIT", "index": build(FILES, "LIMIT"), "profile": "full"}

    def request(p):
        return {
            "grant": {
                "mode": "shadow",
                "execution_allowed": False,
                "model": "3B",
                "scope": "sha256:" + "1" * 64,
                "expires": time.time() + 10,
                "context": hashlib.sha256(
                    json.dumps(p, sort_keys=True).encode()
                ).hexdigest(),
            },
            "payload": p,
        }

    assert validate_request(request(payload), "3B") == payload
    for field, value in [
        ("id", True),
        ("path", "../x.py"),
        ("start", True),
        ("anchor", "0" * 64),
        ("text", "unbound replacement"),
        ("kind", "execute"),
        ("execution_allowed", True),
    ]:
        altered = copy.deepcopy(payload)
        altered["index"]["pool"][0][field] = value
        with pytest.raises(ValueError):
            validate_request(request(altered), "3B")
    altered = copy.deepcopy(payload)
    altered["index"]["initial"][0] = True
    with pytest.raises(ValueError):
        validate_request(request(altered), "3B")
