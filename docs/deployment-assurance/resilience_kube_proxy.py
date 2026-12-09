"""Local fault gate: forward real named-Deployment requests, then hold one reply."""

import json
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx


def main():
    config = json.loads(Path(sys.argv[1]).read_text())
    lock = threading.Lock()
    gated = False
    client = httpx.Client(
        base_url=config["upstream"], verify=config["ca"], trust_env=False, timeout=10
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def handle_request(self):
            nonlocal gated
            if self.path != config["path"]:
                self.send_error(403)
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 65536:
                self.send_error(413)
                return
            body = self.rfile.read(length)
            response = client.request(
                self.command,
                self.path,
                content=body,
                headers={
                    name: self.headers[name]
                    for name in ["Authorization", "Content-Type"]
                    if name in self.headers
                },
            )
            with lock:
                with Path(config["trace"]).open("a") as output:
                    output.write(
                        json.dumps(
                            {
                                "method": self.command,
                                "status": response.status_code,
                                "at": time.time(),
                            }
                        )
                        + "\n"
                    )
                hold = (
                    not gated
                    and self.command == config["gate_method"]
                    and response.status_code == 200
                )
                if hold:
                    gated = True
            if hold:
                Path(config["marker"]).write_text(
                    "upstream request completed; downstream response withheld"
                )
                deadline = time.monotonic() + 15
                while (
                    not Path(config["release"]).exists() and time.monotonic() < deadline
                ):
                    time.sleep(0.05)
            try:
                self.send_response(response.status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response.content)))
                self.end_headers()
                self.wfile.write(response.content)
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                pass

        do_GET = handle_request
        do_PATCH = handle_request

    server = ThreadingHTTPServer(("127.0.0.1", config["port"]), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(config["cert"], config["key"])
    server.socket = context.wrap_socket(server.socket, server_side=True)
    Path(config["ready"]).write_text("ready")
    try:
        server.serve_forever()
    finally:
        client.close()
        server.server_close()


if __name__ == "__main__":
    main()
