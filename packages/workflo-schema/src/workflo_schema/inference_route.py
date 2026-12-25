"""Shared transport boundary for the CLI and the host-side planner."""
from urllib.parse import urlsplit


def validate_inference_route(mode: str, url: str) -> None:
    if mode not in ("direct", "gateway"):
        raise ValueError("Invalid inference mode. Reconfigure the Workflo gateway.")
    if not isinstance(url, str) or not url or any(
        ord(c) <= 32 or ord(c) == 127 or c in "\\?#@" for c in url
    ):
        raise ValueError("Invalid inference endpoint")
    parsed = urlsplit(url)
    if (parsed.scheme not in ("https", "http") or not parsed.hostname
            or parsed.port == 0 or "%" in parsed.netloc):
        raise ValueError("Invalid inference endpoint")
    # No DNS resolution for the local-only direct path.
    local = parsed.hostname in {"127.0.0.1", "::1"}
    if mode == "direct" and not local:
        raise ValueError("Direct models require 127.0.0.1 or [::1]. Configure a gateway for hosted inference.")
    if parsed.scheme != "https" and not local:
        raise ValueError("Remote inference gateways require HTTPS")
