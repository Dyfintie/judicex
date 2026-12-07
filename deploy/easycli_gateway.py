"""Laptop-side adapter for the private Judicex model endpoint."""

import hmac
import os
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address, IPv4Network


class ModelGateway(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return

        token = self.headers.get("Authorization", "").encode("latin-1")
        if not hmac.compare_digest(token, self.server.bearer):
            self.send_error(401)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400)
            return
        if not 0 < length <= 4 * 1024 * 1024:
            self.send_error(413)
            return

        upstream = HTTPConnection("127.0.0.1", 8317, timeout=40)
        try:
            try:
                upstream.request("POST", self.path, self.rfile.read(length), {
                    "Content-Type": "application/json",
                    "Accept": self.headers.get("Accept", "application/json"),
                })
                response = upstream.getresponse()
            except (HTTPException, OSError):
                self.send_error(502, "EasyCLIProxyAPI unavailable")
                return

            self.send_response(response.status)
            self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
            if response.length is not None:
                self.send_header("Content-Length", str(response.length))
            self.end_headers()
            while chunk := response.read1(65536):
                self.wfile.write(chunk)
        except (HTTPException, OSError):
            self.close_connection = True
        finally:
            upstream.close()


if __name__ == "__main__":
    key = os.environ["JUDICEX_INTAKE_AGENT_KEY"].strip()
    if not key:
        raise SystemExit("Set JUDICEX_INTAKE_AGENT_KEY for the gateway.")
    bind = IPv4Address(os.environ["JUDICEX_GATEWAY_BIND"])
    if bind not in IPv4Network("100.64.0.0/10"):
        raise SystemExit("JUDICEX_GATEWAY_BIND must be the laptop's Tailscale IPv4 address.")
    with ThreadingHTTPServer((str(bind), 8318), ModelGateway) as server:
        server.bearer = f"Bearer {key}".encode("ascii")
        server.serve_forever()
