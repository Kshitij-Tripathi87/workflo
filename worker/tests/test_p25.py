import hashlib
import time

import pytest
from workflo_worker_host.local_coder import MODEL, propose


@pytest.mark.parametrize(
    "override",
    [
        {"mode": "execute"},
        {"model": "other"},
        {"scope": "wrong"},
        {"expires": 0},
        {"expires": 2**40},
        {"files": {}},
    ],
)
def test_denied_before_launch(override):
    lines = {"a.py": "a.matches(x)", "b.py": "b.matches(y)"}
    grant = {
        "mode": "shadow",
        "scope": "run",
        "expires": time.time() + 60,
        "model": MODEL,
        "files": {k: hashlib.sha256(v.encode()).hexdigest() for k, v in lines.items()},
    }
    with pytest.raises(PermissionError):
        propose("disabled", "disabled", "run", grant | override, lines)
