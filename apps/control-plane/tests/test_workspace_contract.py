from itertools import product

import pytest

from app.api.v1.workspaces import RIGHTS, Role
from app.core.config import Settings
from app.main import create_app
from app.services.oauth_token_service import keys


@pytest.mark.parametrize(
    "role,action",
    product(
        Role,
        [
            "projects.read",
            "members.manage",
            "projects.manage",
            "organization.manage",
            "policies.manage",
            "reviews.write",
            "runs.submit",
            "audit.read",
        ],
    ),
)
def test_matrix(role, action):
    allowed = {
        "projects.read": set(Role),
        "members.manage": {"owner", "admin"},
        "projects.manage": {"owner", "admin"},
        "organization.manage": {"owner"},
        "policies.manage": {"lead"},
        "reviews.write": {"lead", "reviewer"},
        "runs.submit": {"developer"},
        "audit.read": {"owner", "admin"},
    }
    assert (action in RIGHTS[role]) == (role in allowed[action])


def test_contract():
    paths = create_app().openapi()["paths"]
    assert {
        "/v1/workspaces",
        "/v1/workspaces/{org}/projects",
        "/v1/workspaces/{org}/members",
        "/oauth/token",
        "/oauth/revoke",
        "/v1/auth/token/refresh",
    } <= paths.keys()


def test_lookup_versions():
    a, b = "ab" * 32, "cd" * 32
    assert list(keys(Settings(token_lookup_keys=f"2:{a},1:{b}"))) == [2, 1]
    for invalid in ["", "1:short", f"1:{a},1:{b}", f"1:{a},2:{a}", "0:" + a]:
        with pytest.raises(ValueError):
            keys(Settings(token_lookup_keys=invalid))
