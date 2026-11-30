from types import SimpleNamespace

import pytest

from app.services.authorization import ROLE_PERMISSIONS


@pytest.mark.parametrize(
    ("role", "permission", "allowed"),
    [
        ("owner", "run:create", True),
        ("admin", "membership:write", True),
        ("developer", "run:create", True),
        ("developer", "membership:write", False),
        ("developer", "run:cancel", False),
        ("viewer", "run:read", True),
        ("viewer", "run:create", False),
        ("unknown", "run:read", False),
    ],
)
def test_pilot_role_permissions_are_centralized(role, permission, allowed):
    assert (permission in ROLE_PERMISSIONS.get(role, frozenset())) is allowed


def test_role_permissions_are_immutable():
    assert isinstance(ROLE_PERMISSIONS["owner"], frozenset)
    with pytest.raises(AttributeError):
        ROLE_PERMISSIONS["owner"].add("admin:everything")
