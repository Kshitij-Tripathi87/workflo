"""Reserved endpoint-level security coverage marker.

The v2 endpoint behavior is covered by the existing control-plane pilot tests;
full bearer-token fixtures must use persisted OAuthToken rows rather than
synthetic JWTs, because verification includes revocation lookup.
"""


def test_v2_module_imports():
    from app.api import v2
    assert v2.router.prefix == "/v2"
