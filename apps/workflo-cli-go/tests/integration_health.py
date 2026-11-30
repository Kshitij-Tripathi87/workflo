"""Exercise the native health probe against the real FastAPI app over TCP.

Run with a previously built CLI binary as the first argument. This starts a
short-lived, loopback-only development server without application lifespan or
persistent storage. It does not test authentication, execution, or isolation.
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

binary = str(Path(sys.argv[1]).resolve())
repo = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(repo / "apps" / "control-plane"))

# The integration server uses synthetic configuration and never inherits secrets.
os.environ.clear()
os.environ.update(
    {
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "REDIS_URL": "",
        "ENVIRONMENT": "development",
        "PRODUCTION": "false",
    }
)

with tempfile.TemporaryDirectory(prefix="workflo-health-integration-") as tmp:
    os.chdir(tmp)  # Do not load the operator's .env file.
    import uvicorn
    from app.main import create_app

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(
        uvicorn.Config(create_app(), log_level="error", lifespan="off")
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
    thread.start()

    def check(_):
        result = subprocess.run(
            [
                binary,
                "doctor",
                "--control-plane",
                origin,
                "--allow-insecure-loopback",
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            env={},
            check=True,
        )
        report = json.loads(result.stdout)
        assert report["control_plane"]["status"] == "AVAILABLE", report
        assert report["client"]["status"] == "NOT_ASSESSED", report
        assert report["runner"]["status"] == "NOT_ASSESSED", report

    try:
        with ThreadPoolExecutor(max_workers=15) as executor:
            list(executor.map(check, range(45)))
        print(
            "PASS: 45 native health probes against real FastAPI; readiness not assessed"
        )
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
        if thread.is_alive():
            raise RuntimeError("integration server failed to shut down")
