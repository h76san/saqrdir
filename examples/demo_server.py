"""A tiny, safe local target for trying SaqrDir.

Run it, then scan it from another terminal:

    python examples/demo_server.py            # listens on http://127.0.0.1:8000/
    saqrdir -u http://127.0.0.1:8000/ -x php,bak -r

    python examples/demo_server.py --wildcard # answers 200 for every unknown path (soft 404)

It binds to 127.0.0.1 only and serves a handful of fake pages.
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGES: dict[str, tuple[int, dict[str, str], bytes]] = {
    "/": (200, {}, b"<h1>Demo shop</h1>"),
    "/admin": (301, {"Location": "/admin/"}, b""),
    "/admin/": (403, {}, b"<h1>403 Forbidden</h1>"),
    "/admin/config.php": (200, {}, b"<?php // db credentials would live here ?>"),
    "/admin/backup": (301, {"Location": "/admin/backup/"}, b""),
    "/admin/backup/": (200, {}, b"<h1>Index of /admin/backup</h1>"),
    "/login.php": (200, {}, b"<form>user / pass</form>"),
    "/backup.bak": (200, {}, b"-- old database dump --"),
    "/.git/HEAD": (200, {}, b"ref: refs/heads/main\n"),
    "/api": (401, {"WWW-Authenticate": "Bearer"}, b'{"error":"unauthorized"}'),
    "/old": (302, {"Location": "/new-home"}, b""),
    "/robots.txt": (200, {}, b"User-agent: *\nDisallow: /backup.bak\n"),
}


def make_handler(wildcard: bool) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "DemoServer/1.0"
        protocol_version = "HTTP/1.1"  # keep-alive, so the demo isn't bottlenecked on connects

        def _respond(self, body_wanted: bool) -> None:
            path = self.path.split("?", 1)[0]
            if path in PAGES:
                status, headers, body = PAGES[path]
            elif wildcard:
                status, headers, body = 200, {}, f"<p>Sorry, {path} was not found.</p>".encode()
            else:
                status, headers, body = 404, {}, b"<h1>404 Not Found</h1>"
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body_wanted:
                self.wfile.write(body)

        def do_GET(self) -> None:
            self._respond(True)

        def do_HEAD(self) -> None:
            self._respond(False)

        def log_message(self, format: str, *args: object) -> None:
            pass

    return Handler


class DemoServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--wildcard", action="store_true", help="return 200 for unknown paths")
    args = parser.parse_args()
    server = DemoServer(("127.0.0.1", args.port), make_handler(args.wildcard))
    mode = " (wildcard mode)" if args.wildcard else ""
    print(f"Demo target on http://127.0.0.1:{server.server_address[1]}/{mode} - Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
