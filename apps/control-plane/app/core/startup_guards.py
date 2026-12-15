"""Fail-closed production startup guards.

Every setting checked here has a *permissive development default*: a placeholder
JWT secret, RLS off, credential encryption off. Those defaults are correct for
local work - and they are also exactly the configuration an operator ends up
running in production by simply not setting three environment variables. The
security posture then degrades silently: tokens are signed with a value that is
in this file, the database stops enforcing tenant isolation, and credential
columns are written in plaintext.

Rather than trusting operators to remember the variables (and trusting every
future deploy path to pass them), the application refuses to start when
production posture is declared and any of these invariants does not hold.

Production posture is declared by either:
  * ``ENVIRONMENT=production`` (or ``prod``), or
  * ``PRODUCTION=true``

The check runs from :func:`create_app`, i.e. at import time for
``uvicorn app.main:app``, so a misconfigured process dies during startup instead
of serving traffic with a downgraded posture.
"""

from __future__ import annotations

import re
from ipaddress import ip_address
from urllib.parse import urlsplit

from app.core.config import Settings

# The placeholder shipped in config.py. Its presence in production means the
# operator never set JWT_SECRET, so every token is signed with a public value.
DEFAULT_JWT_SECRET = "change-me-in-production"

# RFC 7518 §3.2: an HMAC key must be at least as long as the hash output it
# signs with (HS256 -> 256 bits / 32 bytes).
MIN_JWT_SECRET_BYTES = 32

PRODUCTION_ENVIRONMENTS = frozenset({"production", "prod"})


class ProductionConfigError(RuntimeError):
    """Raised instead of starting a production deployment with an unsafe posture."""


def is_production(settings: Settings) -> bool:
    """True when the settings declare a production posture."""
    if bool(getattr(settings, "production", False)):
        return True
    environment = str(getattr(settings, "environment", "") or "").strip().lower()
    return environment in PRODUCTION_ENVIRONMENTS


def production_config_errors(settings: Settings) -> list[str]:
    """Return the list of fatal configuration problems (empty when acceptable).

    Pure function of the settings: no side effects beyond probing the
    credential-encryption provider, which is exactly what a real sealing
    operation would do.
    """
    if not is_production(settings):
        return []

    errors: list[str] = []
    from app.services.oauth_token_service import keys

    try:
        keys(settings)
    except ValueError:
        errors.append("TOKEN_LOOKUP_KEYS requires distinct versioned keys")

    # 1. Token signing key must not be the shipped placeholder or weak.
    secret = str(getattr(settings, "jwt_secret", "") or "").strip()
    if not secret:
        errors.append(
            "JWT_SECRET is empty: access tokens would be signed with an empty key. "
            "Set JWT_SECRET to a random value of at least 32 bytes."
        )
    elif secret == DEFAULT_JWT_SECRET:
        errors.append(
            f"JWT_SECRET is still the shipped placeholder {DEFAULT_JWT_SECRET!r}: "
            "anyone with this source tree could mint valid access tokens. "
            "Set JWT_SECRET to a random value of at least 32 bytes."
        )
    elif len(secret.encode("utf-8")) < MIN_JWT_SECRET_BYTES:
        errors.append(
            f"JWT_SECRET is shorter than {MIN_JWT_SECRET_BYTES} bytes, which "
            "weakens HS256 signing. Use at least 32 random bytes."
        )

    # 2. Row-level security is the database-side tripwire behind app-layer
    #    tenant scoping; production must not run without it.
    if not bool(getattr(settings, "rls_enabled", False)):
        errors.append(
            "RLS_ENABLED is false: PostgreSQL will not enforce tenant isolation, "
            "leaving application-layer bugs as the only control. Set RLS_ENABLED=true."
        )

    # 3. Credential columns must be encryptable; without a usable KEK the
    #    envelope helpers pass values through in plaintext.
    from app.core import envelope

    kek_reason = envelope.availability_error(settings)
    if kek_reason:
        errors.append(
            f"credential encryption is unavailable ({kek_reason}): credential "
            "columns would be stored in plaintext. Configure MASTER_KEK_HEX "
            "(or a KMS KEK provider) before starting production."
        )

    # 4. Durable dispatch (brief §8): an admitted run's dispatch intent must
    #    survive an API restart. The in-process spawn is a development-only
    #    mode; production runs the dispatcher loop.
    if not bool(getattr(settings, "dispatcher_enabled", False)):
        errors.append(
            "DISPATCHER_ENABLED is false: runs would execute through the "
            "in-process dev worker, losing dispatch intent on API restart. "
            "Set DISPATCHER_ENABLED=true (the lifespan starts the "
            "lease-based dispatcher loop)."
        )

    # 5. Run-creation idempotency (brief §9): retried submissions must not
    #    duplicate runs. Clients must supply Idempotency-Key in production.
    if not bool(getattr(settings, "require_idempotency_key", False)):
        errors.append(
            "REQUIRE_IDEMPOTENCY_KEY is false: run creation accepts requests "
            "without an Idempotency-Key, so client retries can create "
            "duplicate runs. Set REQUIRE_IDEMPOTENCY_KEY=true."
        )

    # 6. Runner assignments are privileged execution instructions. Every
    # claim response must be signed by a dedicated Ed25519 key so a runner
    # can authenticate the exact immutable assignment before acting on it.
    assignment_key_id = str(
        getattr(settings, "runner_assignment_signing_key_id", "") or ""
    ).strip()
    assignment_private = str(
        getattr(settings, "runner_assignment_signing_private_key_hex", "") or ""
    ).strip().lower()
    assignment_reserved = {
        settings.master_kek_hex.lower(),
        settings.jwt_secret.lower(),
        settings.jwt_secret.encode("utf-8").hex(),
        settings.login_proxy_key_hex.lower(),
    }
    assignment_reserved.update(
        item.partition(":")[2].lower()
        for item in settings.token_lookup_keys.split(",")
    )
    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", assignment_key_id)
        or not re.fullmatch(r"[a-f0-9]{64}", assignment_private)
        or len(set(assignment_private)) == 1
        or assignment_private in assignment_reserved
    ):
        errors.append(
            "RUNNER_ASSIGNMENT_SIGNING_KEY_ID and "
            "RUNNER_ASSIGNMENT_SIGNING_PRIVATE_KEY_HEX require a valid key id "
            "and a distinct 32-byte Ed25519 private key"
        )

    # The API owns attribution and Redis. Session keys stay on the dashboard.
    try:
        peers = [ip_address(p.strip()) for p in settings.login_proxy_peers.split(",")]
        if "%" in settings.login_proxy_peers or any(
            ip.is_unspecified or ip.is_multicast for ip in peers
        ):
            raise ValueError
    except ValueError:
        errors.append("LOGIN_PROXY_PEERS requires exact unicast addresses")

    proxy = settings.login_proxy_key_hex
    reserved = {settings.master_kek_hex.lower(), settings.jwt_secret.lower(),
                settings.jwt_secret.encode().hex()}
    reserved.update(item.partition(":")[2].lower() for item in settings.token_lookup_keys.split(","))
    if not re.fullmatch("[a-f0-9]{64}", proxy) or len(set(proxy)) == 1 or proxy in reserved:
        errors.append("LOGIN_PROXY_KEY_HEX requires a distinct 32-byte key")

    # Always require a shared backend. A replica cannot infer fleet size.
    try:
        url = urlsplit(settings.redis_url)
        local = url.hostname in {"127.0.0.1", "::1"}
        if (not settings.redis_url.startswith(("redis://","rediss://")) or not url.hostname or url.port == 0 or url.query or url.fragment
            or not re.fullmatch(r"/?[0-9]*", url.path)
            or not (url.scheme == "rediss" or (local and url.scheme == "redis"))):
            raise ValueError
    except ValueError:
        errors.append("REDIS_URL requires shared Redis with TLS outside loopback")

    return errors


def enforce_production_config(settings: Settings) -> None:
    """Raise :class:`ProductionConfigError` if production posture is unsafe.

    Deliberately raises - there is no warning-only mode. A startup that cannot
    satisfy the invariants must not serve requests.
    """
    errors = production_config_errors(settings)
    if not errors:
        return

    details = "\n".join(f"  - {error}" for error in errors)
    raise ProductionConfigError(
        "Refusing to start in production with an unsafe configuration:\n"
        f"{details}\n"
        "Every item above has a permissive development default; production "
        "requires each one to be set explicitly."
    )
