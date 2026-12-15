"""Resolve login quota identity. Run Uvicorn with --no-proxy-headers."""

import hashlib
import hmac
import json
import re
import time
from ipaddress import ip_address

from fastapi import HTTPException, Request

from app.core.config import settings


def address(raw: str) -> str:
    if "%" in raw:
        raise ValueError("Scoped addresses are unsupported")
    ip = ip_address(raw)
    return str(getattr(ip, "ipv4_mapped", None) or ip)


def login_peer(request: Request, email: str, password: str) -> str:
    key = settings.login_proxy_key_hex
    peers = settings.login_proxy_peers
    assertions = request.headers.getlist("x-workflo-login")
    raw = request.client.host if request.client else ""
    try:
        peer = address(raw)
    except ValueError:
        # Starlette test transports use a non-IP host. Never grant it proxy trust.
        if key or peers or assertions:
            raise HTTPException(403, "Invalid login path") from None
        return raw or "unknown"
    if not (peers or key or assertions):
        return peer
    if not (peers or key):
        raise HTTPException(403, "Invalid login path")
    try:
        trusted = {address(p.strip()) for p in peers.split(",")}
        if not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError
    except ValueError:
        raise HTTPException(503, "Login attribution unavailable") from None

    if peer not in trusted and not assertions:
        return peer
    if peer not in trusted or len(assertions) != 1:
        raise HTTPException(403, "Invalid login path")

    try:
        stamp, client, tag = assertions[0].split("|")
        if not re.fullmatch("[0-9]{10}", stamp) or abs(time.time() - int(stamp)) > 30:
            raise ValueError
        resolved = address(client)
        payload = json.dumps(
            ["POST /v1/auth/login", stamp, client, email, password],
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
        expected = hmac.new(bytes.fromhex(key), payload, hashlib.sha256).hexdigest()
        if not re.fullmatch("[0-9a-f]{64}", tag) or not hmac.compare_digest(
            tag, expected
        ):
            raise ValueError
        return resolved
    except ValueError:
        raise HTTPException(403, "Invalid login path") from None
