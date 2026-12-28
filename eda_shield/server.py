"""Loopback-only desk. Only serve bundled assets, never a directory or arbitrary file."""

from __future__ import annotations

import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import compare_digest, token_urlsafe

from .common import Stop, canonical, parse, require
from .desk import Desk
from .intent import Encoder

STATIC = Path(__file__).with_name("web")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/ui.css": ("ui.css", "text/css"),
    "/ui.js": ("ui.js", "text/javascript"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "EDAShield"
    sys_version = ""

    def log_message(self, *args):
        # Never log local design data or proposal bodies.
        pass

    def _respond(self, status, body=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _trusted_host(self):
        return self.headers.get_all("Host") == [self.server.host_port]

    def do_GET(self):
        if not self._trusted_host():
            return self._respond(403)
        if self.path not in ASSETS:
            return self._respond(404)
        filename, mime = ASSETS[self.path]
        data = (STATIC / filename).read_bytes()
        if self.path == "/":
            data = data.replace(b"__DESK_KEY__", self.server.key.encode("ascii"))
        self._respond(200, data, mime)

    def do_POST(self):
        if (
            not self._trusted_host()
            or self.headers.get("Origin") != self.server.origin
            or self.path != "/api"
            or self.headers.get("Content-Type") != "application/json"
            or not compare_digest(
                self.headers.get("X-Desk-Key", "").encode(), self.server.key.encode()
            )
        ):
            return self._respond(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            require(
                0 < size <= 160000 and not self.headers.get("Transfer-Encoding"),
                "INPUT",
                "请求大小不合法。",
            )
            message = parse(self.rfile.read(size), 160000)
            payload = self.server.desk.dispatch(message)
            self._respond(200, canonical(payload), "application/json")
        except Stop as exc:
            self._respond(
                400, canonical({"code": exc.code, "message": exc.detail}), "application/json"
            )
        except Exception:
            self._respond(
                400,
                canonical({"code": "INPUT", "message": "本机无法处理请求，请检查输入。"}),
                "application/json",
            )


class Server(ThreadingHTTPServer):
    def __init__(self, desk, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.host_port = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host_port
        self.key = token_urlsafe(32)
        self.desk = desk


def start(args):
    encoder = Encoder(args.encoder or None) if args.encoder is not None else None
    desk = Desk(args.workspace, args.out, encoder)
    with Server(desk, args.port) as server:
        print("EDA Shield   " + server.origin + "/   ·   Ctrl+C 停止", flush=True)
        if not args.no_open:
            webbrowser.open(server.origin + "/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
