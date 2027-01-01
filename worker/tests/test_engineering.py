import pytest
from workflo_worker_host.engineering import plan

TEXT = 'def price(kind, region):\n    return "low" if region == "in" and kind == "staff" else "full"\n'
CASES = [
    ["staff", "in", "low"],
    ["student", "in", "low"],
    ["staff", "us", "full"],
    ["other", "in", "full"],
]


def test_inspect_and_repair():
    files = {"billing/pricing.py": TEXT, "more.py": "raise RuntimeError()"}
    result = plan(files, "price", CASES)
    assert 'kind in ("student", "staff")' in result["source"]
    assert result["file"] == "billing/pricing.py"
    assert result["trace"][-1]["tool"] == "propose"
    assert files["billing/pricing.py"] == TEXT


@pytest.mark.parametrize("name", ["../secret.py", "/etc/config.py", "code.sh"])
def test_path(name):
    with pytest.raises(ValueError):
        plan({name: TEXT}, "price", CASES)


def test_closed():
    with pytest.raises(ValueError, match="budget"):
        plan({"a.py": TEXT}, "price", CASES, budget=1)
    with pytest.raises(ValueError, match="ambiguous"):
        plan({"a.py": TEXT, "b.py": TEXT}, "price", CASES)
    with pytest.raises(ValueError, match="unique"):
        plan({"a.py": TEXT}, "price", [*CASES, ["student", "in", "full"]])
    with pytest.raises(ValueError):
        plan({"a.py": TEXT.replace('kind == "staff"', "allow(kind)")}, "price", CASES)
