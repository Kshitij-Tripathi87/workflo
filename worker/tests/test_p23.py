import time

import pytest
from workflo_worker_host.advisory import Advisory, Policy, search
from workflo_worker_host.roles import critique, locate, revise


def test_advisory_policy():
    for p in (
        None,
        Policy("other", "ollama", "local", time.time() + 5),
        Policy("m", "cloud", "local", time.time() + 5),
        Policy("m", "llama.cpp", "local", 0),
    ):
        with pytest.raises(PermissionError):
            Advisory(p).recommend("m", 2, 1)
    with pytest.raises(ValueError):
        Advisory(Policy("m", "ollama", "local", time.time() + 10)).recommend(
            "m", "raw prompt", 1
        )


def test_concepts():
    index = {
        "fee.py": {"symbols": ["shipping_fee"]},
        "checkout.py": {"symbols": ["quote"]},
    }
    hits = search(
        index, [{"caller": "checkout.py", "definition": "fee.py"}], "postage cost"
    )
    assert [h["path"] for h in hits] == ["fee.py", "checkout.py"]
    assert not search(index, [], "weather")


def test_critic():
    src = 'def shipping_fee(plan,destination):\n    return (\n        "waived" if plan in ("plus", "business") and destination == "domestic" else "charged"\n    )'
    assert locate({"fees.py": src}, "shipping_fee") == "fees.py"
    for instruction in ["document-trial", "destination-first"]:
        change = {"file": "fees.py", "source": src}
        revise(change, instruction)
        assert change["source"] != src
        critique(src, change, "shipping_fee")
        change["source"] += "\nextra=1"
        with pytest.raises(ValueError):
            critique(src, change, "shipping_fee")
