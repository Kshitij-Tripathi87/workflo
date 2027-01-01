from pathlib import Path

import pytest
from workflo_worker_host.localize import generate, locate


def test_no_unrelated_hypothesis():
    with pytest.raises(ValueError, match="no bounded"):
        locate({"source.py": Path(__file__).read_text()}, "Update the invoice printer")


def test_no_unscoped_inference():
    with pytest.raises(PermissionError):
        generate(None, None, {"scope": "another"}, "mine", "", [], "")
