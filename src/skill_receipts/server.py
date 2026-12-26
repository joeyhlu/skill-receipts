"""A small read-only web server for the site, reachable from this computer only.

Folders are searched in order, so newer data in the user's profile can cover the copy
that ships with the app.
"""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}


def find(folders: list[Path], url_path: str) -> Path | None:
    """The file a request path names, or None. Paths that leave the folders are refused."""
    wanted = unquote(urlsplit(url_path).path).lstrip("/") or "index.html"
    for folder in folders:
        root = folder.resolve()
        target = (root / wanted).resolve()
        if target.is_relative_to(root) and target.is_file():
            return target
    return None


def make_server(folders: list[Path], port: int = 0) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:
            self._send(body=True)

        def do_HEAD(self) -> None:
            self._send(body=False)

        def _send(self, *, body: bool) -> None:
            # Another website could point its own name at 127.0.0.1 to read this server
            # through the visitor's browser. Requests under any other name are refused.
            host = (self.headers.get("Host") or "").rpartition(":")[0]
            target = find(folders, self.path) if host in ("127.0.0.1", "localhost") else None
            if not target:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", TYPES.get(target.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if body:
                self.wfile.write(data)

        def log_message(self, *args) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve_forever(folders: list[Path], port: int) -> None:
    server = make_server(folders, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
