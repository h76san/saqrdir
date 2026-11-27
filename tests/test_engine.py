from __future__ import annotations

import asyncio
from collections.abc import Callable

import httpx
import pytest
import respx

from saqrdir.config import ScanConfig
from saqrdir.engine import NullReporter, ScanError, Scanner, ScanStats, is_directory
from saqrdir.models import Result

BASE = "https://target.test/"
ANY = r"https://target\.test/.*"


class Recorder(NullReporter):
    def __init__(self) -> None:
        self.found: list[str] = []
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self.dirs: list[tuple[str, int]] = []
        self.total = 0
        self.done = 0

    def on_start(self, target: str, total: int) -> None:
        self.total = total

    def add_total(self, amount: int) -> None:
        self.total += amount

    def advance(self, amount: int = 1) -> None:
        self.done += amount

    def on_directory(self, url: str, depth: int) -> None:
        self.dirs.append((url, depth))

    def on_found(self, result: Result) -> None:
        self.found.append(result.path)

    def on_warning(self, message: str) -> None:
        self.warnings.append(message)

    def on_error(self, url: str, reason: str) -> None:
        self.errors.append(url)


def paths(scanner: Scanner) -> set[str]:
    return {r.path for r in scanner.results}


@respx.mock
async def test_basic_scan_with_extensions(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}admin").respond(301, headers={"Location": f"{BASE}admin/"})
    respx.get(f"{BASE}login.php").respond(200, text="login form")
    respx.get(f"{BASE}secret").respond(403)
    respx.get(url__regex=ANY).respond(404)

    rec = Recorder()
    cfg = make_config(("admin", "login", "secret", "nothing"), extensions=["php"])
    scanner = Scanner(cfg, rec)
    results = await scanner.run()

    assert paths(scanner) == {"/admin", "/login.php", "/secret"}
    assert results is scanner.results
    assert rec.total == rec.done == 8
    assert scanner.stats.requests == 8
    assert scanner.stats.filtered == 5
    assert rec.warnings == []
    admin = next(r for r in results if r.path == "/admin")
    assert admin.redirect == f"{BASE}admin/"


@respx.mock
async def test_wildcard_is_calibrated_away(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}real").respond(200, text="a genuinely different page " * 40)
    # Soft-404 that echoes the requested path back, so its size varies.
    respx.get(url__regex=ANY).mock(
        side_effect=lambda req: httpx.Response(200, text=f"<h1>Oops</h1> {req.url.path} not found")
    )
    rec = Recorder()
    scanner = Scanner(make_config(("real", "fake1", "anotherfake", "x")), rec)
    await scanner.run()
    assert paths(scanner) == {"/real"}
    assert any("Wildcard" in w for w in rec.warnings)


@respx.mock
async def test_no_calibrate_reports_everything(make_config: Callable[..., ScanConfig]) -> None:
    route = respx.get(url__regex=ANY).respond(200, text="same")
    scanner = Scanner(make_config(("a", "b"), auto_calibrate=False))
    await scanner.run()
    assert paths(scanner) == {"/a", "/b"}
    assert route.call_count == 2


@respx.mock
async def test_size_and_status_filters(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}a").respond(200, text="12345")
    respx.get(f"{BASE}b").respond(200, text="123456")
    respx.get(f"{BASE}c").respond(500)
    respx.get(url__regex=ANY).respond(404)
    cfg = make_config(("a", "b", "c"), filter_sizes=frozenset({5}), exclude_status=frozenset({404}))
    scanner = Scanner(cfg)
    await scanner.run()
    assert paths(scanner) == {"/b", "/c"}


@respx.mock
async def test_recursion_respects_depth(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}a").respond(301, headers={"Location": f"{BASE}a/"})
    respx.get(f"{BASE}a/a").respond(301, headers={"Location": f"{BASE}a/a/"})
    respx.get(f"{BASE}a/a/a").respond(301, headers={"Location": f"{BASE}a/a/a/"})
    respx.get(url__regex=ANY).respond(404)

    rec = Recorder()
    scanner = Scanner(make_config(("a",), recursive=True, depth=2), rec)
    await scanner.run()
    assert [d for d, _ in rec.dirs] == [BASE, f"{BASE}a/", f"{BASE}a/a/"]
    assert paths(scanner) == {"/a", "/a/a", "/a/a/a"}
    assert scanner.stats.directories == 3
    assert rec.total == 3


@respx.mock
async def test_no_recursion_by_default(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}a").respond(301, headers={"Location": f"{BASE}a/"})
    respx.get(url__regex=ANY).respond(404)
    rec = Recorder()
    await Scanner(make_config(("a",)), rec).run()
    assert rec.dirs == [(BASE, 0)]


@respx.mock
async def test_errors_are_counted(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}broken").mock(side_effect=httpx.ReadTimeout("slow"))
    respx.get(f"{BASE}ok").respond(200)
    respx.get(url__regex=ANY).respond(404)
    rec = Recorder()
    scanner = Scanner(make_config(("broken", "ok")), rec)
    await scanner.run()
    assert scanner.stats.errors == 1
    assert rec.errors == [f"{BASE}broken"]
    assert paths(scanner) == {"/ok"}


@respx.mock
async def test_unreachable_target_raises(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(url__regex=ANY).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(ScanError, match="Cannot reach"):
        await Scanner(make_config()).run()


@respx.mock
async def test_all_failed_warning_without_calibration(
    make_config: Callable[..., ScanConfig],
) -> None:
    respx.get(url__regex=ANY).mock(side_effect=httpx.ConnectError("refused"))
    rec = Recorder()
    await Scanner(make_config(auto_calibrate=False), rec).run()
    assert any("All 2 requests failed" in w for w in rec.warnings)


@respx.mock
async def test_respect_robots(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}robots.txt").respond(200, text="User-agent: *\nDisallow: /private\n")
    respx.get(f"{BASE}private").respond(200, text="secret")
    respx.get(f"{BASE}public").respond(200, text="hello")
    respx.get(url__regex=ANY).respond(404)
    rec = Recorder()
    scanner = Scanner(make_config(("private", "public"), respect_robots=True), rec)
    await scanner.run()
    assert paths(scanner) == {"/public"}
    assert scanner.stats.skipped_robots == 1
    assert rec.done == 2


@respx.mock
async def test_robots_fetch_failure_is_a_warning(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}robots.txt").mock(side_effect=httpx.ConnectError("nope"))
    respx.get(url__regex=ANY).respond(404)
    rec = Recorder()
    await Scanner(make_config(respect_robots=True), rec).run()
    assert any("robots.txt" in w for w in rec.warnings)


@respx.mock
async def test_cancellation_keeps_partial_results(make_config: Callable[..., ScanConfig]) -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/first":
            return httpx.Response(200, text="found")
        await asyncio.sleep(10)
        return httpx.Response(404)

    respx.get(url__regex=ANY).mock(side_effect=slow)
    words = ("first", *(f"w{i}" for i in range(20)))
    scanner = Scanner(make_config(words, threads=2, auto_calibrate=False))
    task = asyncio.create_task(scanner.run())
    await asyncio.sleep(0.3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert scanner.stats.interrupted
    assert paths(scanner) == {"/first"}


def _r(url: str, status: int, redirect: str | None = None) -> Result:
    return Result(url=url, status=status, length=0, words=0, lines=0, redirect=redirect)


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (_r(f"{BASE}a", 301, f"{BASE}a/"), True),
        (_r(f"{BASE}a", 301, "http://target.test/a/"), True),
        (_r(f"{BASE}a", 302, f"{BASE}login"), False),
        (_r(f"{BASE}a", 200, f"{BASE}a/"), True),  # followed redirect
        (_r(f"{BASE}a/", 403), True),
        (_r(f"{BASE}a/", 500), False),
        (_r(f"{BASE}a", 200), False),
    ],
)
def test_is_directory(result: Result, expected: bool) -> None:
    assert is_directory(result) is expected


def test_stats_math() -> None:
    stats = ScanStats(requests=8, errors=2, started=10.0, finished=12.0)
    assert stats.duration == 2.0
    assert stats.rate == 5.0
    assert ScanStats().rate == 0.0
