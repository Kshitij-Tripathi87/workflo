import asyncio
import os

import pytest

from sandbox_runtime import planner


@pytest.mark.parametrize("mode,url", [
    ("direct", "https://provider.example"),
    ("direct", "http://127.0.0.1.example"),
    ("direct", "http://localhost"),
    ("gateway", "http://control.example"),
    ("gateway", "https://name:pass@control.example"),
    ("gateway", "https://control.example/path?token=x"),
    ("gateway", "https://control.example:99999"),
    ("typo", "http://127.0.0.1"),
])
def test_invalid_routes_blocked_before_io(mode, url):
    with planner.planner_credentials({"WORKFLO_LLM_MODE": mode, "WORKFLO_LLM_BASE_URL": url}):
        with pytest.raises(planner.PlannerUnavailable):
            planner.llm_config_from_env()


def test_implicit_route_uses_gateway_and_ignores_stale_environment(monkeypatch):
    monkeypatch.setenv("WORKFLO_LLM_GATEWAY_URL", "https://stale.example")
    with planner.planner_credentials({"WORKFLO_LLM_BASE_URL": "https://control.example",
                                      "WORKFLO_LLM_API_KEY": "fixture-only"}):
        cfg = planner.llm_config_from_env()
        assert cfg["gateway_url"] == cfg["base_url"] == "https://control.example"
        assert cfg["mode"] == "gateway"
        assert cfg["gateway_key"] == "fixture-only"
        assert os.getenv("WORKFLO_LLM_API_KEY") != "fixture-only"


def test_concurrent_settings_are_task_scoped_and_restored():
    async def one(key):
        with planner.planner_credentials({"WORKFLO_LLM_BASE_URL": "https://control.example",
                                          "WORKFLO_LLM_API_KEY": key}):
            await asyncio.sleep(0)
            cfg = await asyncio.to_thread(planner.llm_config_from_env)
            assert cfg["gateway_key"] == key
        assert planner.llm_config_from_env() is None

    async def both():
        with planner.planner_credentials({}):
            await asyncio.gather(one("one"), one("two"))

    asyncio.run(both())


def test_denies_redirect():
    with pytest.raises(planner.PlannerUnavailable, match="redirects"):
        planner._RejectRedirect().redirect_request(None, None, 302, "", {}, "https://other.test")


def test_direct_call_refuses_remote_endpoint(monkeypatch):
    monkeypatch.setattr(planner, "_open_endpoint", lambda *a, **kw: pytest.fail("unexpected IO"))
    with pytest.raises(planner.PlannerUnavailable, match="Direct models"):
        planner.call_llm({"base_url": "https://provider.example"}, [])


def test_redirect_target_never_receives_header():
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading

    requests = []

    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.path, self.headers.get("X-API-Key")))
            self.send_response(302)
            self.send_header("Location", "/other")
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Redirect) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            cfg = {"mode": "gateway", "gateway_key": "fixture",
                   "gateway_url": f"http://127.0.0.1:{server.server_port}"}
            with pytest.raises(planner.PlannerUnavailable, match="redirects"):
                planner.llm_available(cfg)
            assert requests == [("/v1/inference/health", "fixture")]
        finally:
            server.shutdown()
            thread.join(timeout=3)
