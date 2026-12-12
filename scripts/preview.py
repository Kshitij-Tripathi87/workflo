"""Local lifecycle and offline inspection. Run with Python 3.11+."""

import argparse
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
import logging

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "apps/control-plane"),
    str(ROOT / "packages/workflo-schema/src"),
]
from app.preview import create_preview
from app.preview_checks import encode
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
import uvicorn

PORT = 8765
URL = f"http://127.0.0.1:{PORT}/"
OUT = ROOT / "apps/dashboard/out"


def healthy():
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=1)
    try:
        conn.request("GET", "/v2/preview/health")
        return json.loads(conn.getresponse().read(256))["service"] == "workflo-preview"
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def serve(folder, config):
    sock = socket.socket()
    if os.name != "nt":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", PORT))
    session = secrets.token_urlsafe(32)
    app = create_preview(folder, config["roots"], session, PORT, config["model"], OUT)
    server = uvicorn.Server(
        uvicorn.Config(app, access_log=False, log_config=None, proxy_headers=False)
    )

    def monitor():
        while not server.should_exit:
            time.sleep(0.25)
            if not server.started:
                continue
            for action in ("stop", "open"):
                marker = folder / action
                if marker.exists():
                    if action == "stop":
                        server.should_exit = True
                        return
                    marker.unlink()
                    webbrowser.open(URL + "#session=" + session)

    threading.Thread(target=monitor, daemon=True).start()
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()
        (folder / "stop").unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["start", "stop", "restart", "status", "serve", "verify"]
    )
    parser.add_argument("--repo", action="append")
    parser.add_argument("--model")
    parser.add_argument("--file")
    parser.add_argument("--public-key")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if args.action == "verify":
        data = json.loads(Path(args.file).read_text(encoding="utf8"))
        receipt = data["receipt"]
        if receipt["version"] != "preview-1" or receipt["signer"] != args.public_key:
            raise SystemExit("Unexpected signer or version")
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(args.public_key)).verify(
            bytes.fromhex(receipt["signature"]), encode(data["payload"])
        )
        print(
            "Development signature valid for the supplied key. No production assurance."
        )
        return
    folder = (
        Path(os.getenv("LOCALAPPDATA", Path.home() / ".local/share")) / "WorkfloPreview"
    )
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = folder / "config.json"
    if args.action == "serve":
        logging.basicConfig(
            level=logging.INFO,
            handlers=[
                RotatingFileHandler(
                    folder / "preview.log", maxBytes=512000, backupCount=2
                )
            ],
        )
        try:
            serve(folder, json.loads(config.read_text()))
        except Exception:
            logging.exception("Preview startup failed")
            raise
        return
    if args.action == "status":
        print("Running" if healthy() else "Stopped", folder)
        return
    if args.action in ("stop", "restart") and healthy():
        (folder / "stop").touch()
        for _ in range(100):
            time.sleep(0.2)
            if not healthy() and not (folder / "stop").exists():
                break
        else:
            raise SystemExit("Stop pending. Check the local log.")
    if args.action == "stop":
        return
    if not healthy():
        if not (OUT / "index.html").exists():
            raise SystemExit("Run preview.ps1 setup first.")
        previous = json.loads(config.read_text()) if config.exists() else {}
        roots = (
            [str(Path(p).resolve(strict=True)) for p in args.repo]
            if args.repo
            else previous.get("roots", [str(ROOT)])
        )
        if not 1 <= len(roots) <= 8 or any(
            not (Path(p) / ".git").exists() for p in roots
        ):
            raise SystemExit("Select 1 to 8 local Git checkout roots.")
        config.write_text(json.dumps(dict(roots=roots, model=args.model or None)))
        (folder / "stop").unlink(missing_ok=True)
        child = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "serve"],
            cwd=ROOT,
            creationflags=0x08000000 if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            time.sleep(0.2)
            if child.poll() is not None:
                raise SystemExit(
                    f"Cannot start. Check {folder / 'preview.log'} and port {PORT}."
                )
            if healthy():
                break
        else:
            raise SystemExit("Health check timed out")
    elif args.repo or args.model:
        raise SystemExit("Use restart to change checkouts or planner.")
    if not args.no_browser:
        (folder / "open").touch()
    print("Workflo preview ready", URL, folder)


if __name__ == "__main__":
    main()
