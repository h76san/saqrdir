"""End-to-end tests against a tiny HTTP server bound to 127.0.0.1 (no external network)."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from typer.testing import CliRunner

from saqrdir import cli

PAGES: dict[str, tuple[int, dict[str, str], bytes]] = {
    "/admin": (301, {"Location": "/admin/"}, b""),
    "/admin/": (403, {}, b"forbidden"),
    "/admin/config.php": (200, {}, b"<?php // secrets ?>"),
    "/login.php": (200, {}, b"<form>login</form>"),
    "/backup.bak": (200, {}, b"old backup data"),
    "/robots.txt": (200, {}, b"User-agent: *\nDisallow: /backup.bak\n"),
}


class _Handler(BaseHTTPRequestHandler):
    wildcard = False

    def _respond(self, send_body: bool) -> None:
        path = self.path.split("?")[0]
        if path in PAGES:
            status, headers, body = PAGES[path]
        elif self.wildcard:
            status, headers, body = 200, {}, f"Page {path} does not exist".encode()
        else:
            status, headers, body = 404, {}, b"not found"
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if send_body:
            self.wfile.write(body)

    def do_GET(self) -> None:
        self._respond(True)

    def do_HEAD(self) -> None:
        self._respond(False)

    def log_message(self, format: str, *args: object) -> None:
        pass


def _serve(wildcard: bool) -> Iterator[str]:
    handler = type("Handler", (_Handler,), {"wildcard": wildcard})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def local_server() -> Iterator[str]:
    yield from _serve(wildcard=False)


@pytest.fixture
def wildcard_server() -> Iterator[str]:
    yield from _serve(wildcard=True)


WORDS = ("admin", "login", "backup", "config", "missing", "nothing")


def scan(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(cli.app, ["--no-banner", "--rate", "0", "-t", "5", *args])
    return result.exit_code, result.output


def test_recursive_scan_against_local_server(
    local_server: str, make_wordlist: Callable[..., Path], tmp_path: Path
) -> None:
    out = tmp_path / "res.json"
    code, output = scan(
        "-u", local_server, "-w", str(make_wordlist(*WORDS)), "-x", "php,bak",
        "-r", "--depth", "2", "-o", str(out),
    )  # fmt: skip
    assert code == 0, output
    found = {r["path"] for r in json.loads(out.read_text(encoding="utf-8"))["results"]}
    assert found == {"/admin", "/login.php", "/backup.bak", "/admin/config.php"}


def test_respect_robots_against_local_server(
    local_server: str, make_wordlist: Callable[..., Path]
) -> None:
    code, output = scan(
        "-u", local_server, "-w", str(make_wordlist(*WORDS)), "-x", "bak", "-q", "--respect-robots"
    )
    assert code == 0
    assert "backup.bak" not in output
    assert f"{local_server}admin" in output


def test_head_method(local_server: str, make_wordlist: Callable[..., Path]) -> None:
    code, output = scan(
        "-u", local_server, "-w", str(make_wordlist("login")), "-x", "php", "-m", "HEAD", "-q"
    )
    assert code == 0
    assert output.strip().splitlines()[-1] == f"{local_server}login.php"


def test_wildcard_server_is_calibrated(
    wildcard_server: str, make_wordlist: Callable[..., Path]
) -> None:
    code, output = scan("-u", wildcard_server, "-w", str(make_wordlist(*WORDS)), "-x", "php")
    assert code == 0
    assert "Wildcard response detected" in output
    assert "/login.php" in output
    assert "/missing" not in output
    assert "/nothing.php" not in output


def test_follow_redirects(local_server: str, make_wordlist: Callable[..., Path]) -> None:
    code, output = scan("-u", local_server, "-w", str(make_wordlist("admin")), "-L", "-q")
    assert code == 0
    assert f"{local_server}admin" in output
