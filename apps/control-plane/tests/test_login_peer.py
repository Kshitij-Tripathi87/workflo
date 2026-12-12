import hashlib
import hmac
import json
import secrets
import time

import pytest
from app.core.config import settings
from app.core.login_peer import login_peer
from app.core.rate_limit import LOGIN_LIMIT, LOGIN_WINDOW_SECONDS
from fastapi import HTTPException
from starlette.requests import Request

FORM = ("a@example.invalid", "test-only")


def request(*proofs, peer="192.0.2.1"):
    headers = [(b"x-forwarded-for", b"192.0.2.75"), (b"forwarded", b"for=192.0.2.80")]
    headers.extend((b"x-workflo-login", x.encode()) for x in proofs)
    return Request({"type": "http", "client": (peer, 4110), "headers": headers})


@pytest.fixture
def signed(monkeypatch):
    key = secrets.token_bytes(32)
    monkeypatch.setattr(settings, "login_proxy_key_hex", key.hex())
    monkeypatch.setattr(settings, "login_proxy_peers", "192.0.2.1")

    def make(client="::ffff:198.51.100.4", age=0):
        stamp = str(int(time.time()) - age)
        payload = json.dumps(
            ["POST /v1/auth/login", stamp, client, *FORM], separators=(",", ":")
        ).encode()
        return f"{stamp}|{client}|" + hmac.new(key, payload, hashlib.sha256).hexdigest()

    return make


def test_provenance_and_quota(signed):
    assert (LOGIN_LIMIT, LOGIN_WINDOW_SECONDS) == (5, 300)
    assert login_peer(request(signed()), *FORM) == "198.51.100.4"
    assert login_peer(request(signed("2001:db8::1")), *FORM) == "2001:db8::1"
    assert login_peer(request(peer="198.51.100.4"), *FORM) == "198.51.100.4"
    assert login_peer(request(peer="::ffff:198.51.100.4"), *FORM) == "198.51.100.4"


def test_untrusted_attribution(signed):
    proof = signed()
    for req in (
        request(),
        request(proof, proof),
        request(proof, peer="192.0.2.2"),
        request(proof.replace(".4|", ".5|")),
        request(signed(age=60)),
        request(signed(age=-60)),
        request(signed("bad")),
        request(signed("fe80::1%eth0")),
        request("junk"),
    ):
        with pytest.raises(HTTPException) as exc:
            login_peer(req, *FORM)
        assert exc.value.status_code == 403
    with pytest.raises(HTTPException):
        login_peer(request(proof), FORM[0], "different")


def test_incomplete_proxy_configuration(signed, monkeypatch):
    monkeypatch.setattr(settings, "login_proxy_peers", "*")
    with pytest.raises(HTTPException) as exc:
        login_peer(request(signed()), *FORM)
    assert exc.value.status_code == 503
