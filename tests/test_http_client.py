from __future__ import annotations

import itertools
import time
from collections.abc import Callable

import httpx
import pytest
import respx

from saqrdir.config import ScanConfig
from saqrdir.http_client import HttpClient, RequestError, build_headers
from saqrdir.ratelimit import RateLimiter

BASE = "https://target.test/"


def test_build_headers_merges_cookies(make_config: Callable[..., ScanConfig]) -> None:
    cfg = make_config(
        headers={"Cookie": "a=1", "X-Test": "yes"}, cookies={"b": "2"}, user_agent="UA/1"
    )
    headers = build_headers(cfg)
    assert headers["user-agent"] == "UA/1"
    assert headers["x-test"] == "yes"
    assert headers["cookie"] == "a=1; b=2"


def test_build_headers_cookie_only(make_config: Callable[..., ScanConfig]) -> None:
    assert build_headers(make_config(cookies={"s": "x"}))["cookie"] == "s=x"


async def test_client_requires_context(make_config: Callable[..., ScanConfig]) -> None:
    with pytest.raises(RuntimeError):
        _ = HttpClient(make_config()).client


@respx.mock
async def test_fetch_builds_result(make_config: Callable[..., ScanConfig]) -> None:
    route = respx.get(f"{BASE}admin").respond(200, text="hello big\nworld")
    async with HttpClient(make_config(headers={"X-A": "1"})) as client:
        result = await client.fetch(f"{BASE}admin", depth=1)
    assert route.calls.last.request.headers["x-a"] == "1"
    assert route.calls.last.request.headers["user-agent"].startswith("SaqrDir/")
    assert (result.status, result.length, result.words, result.lines) == (200, 15, 3, 2)
    assert result.path == "/admin"
    assert result.depth == 1
    assert result.redirect is None


@respx.mock
async def test_fetch_reports_redirect_without_following(
    make_config: Callable[..., ScanConfig],
) -> None:
    respx.get(f"{BASE}admin").respond(301, headers={"Location": "/admin/"})
    async with HttpClient(make_config()) as client:
        result = await client.fetch(f"{BASE}admin")
    assert result.status == 301
    assert result.redirect == f"{BASE}admin/"


@respx.mock
async def test_fetch_follows_redirect(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}old").respond(302, headers={"Location": f"{BASE}new"})
    respx.get(f"{BASE}new").respond(200, text="new page")
    async with HttpClient(make_config(follow_redirects=True)) as client:
        result = await client.fetch(f"{BASE}old")
    assert result.status == 200
    assert result.redirect == f"{BASE}new"


@respx.mock
async def test_head_uses_content_length(make_config: Callable[..., ScanConfig]) -> None:
    respx.head(f"{BASE}file.zip").respond(200, headers={"Content-Length": "4096"})
    async with HttpClient(make_config(method="HEAD")) as client:
        result = await client.fetch(f"{BASE}file.zip")
    assert result.length == 4096
    assert result.words == 0


@respx.mock
async def test_head_bad_content_length(make_config: Callable[..., ScanConfig]) -> None:
    respx.head(f"{BASE}x").respond(200, headers={"Content-Length": "nope"})
    async with HttpClient(make_config(method="HEAD")) as client:
        assert (await client.fetch(f"{BASE}x")).length == 0


@respx.mock
async def test_retries_then_succeeds(make_config: Callable[..., ScanConfig]) -> None:
    route = respx.get(f"{BASE}flaky").mock(
        side_effect=[httpx.ConnectError("boom"), httpx.Response(200, text="ok")]
    )
    async with HttpClient(make_config(retries=2)) as client:
        result = await client.fetch(f"{BASE}flaky")
    assert result.status == 200
    assert route.call_count == 2


@respx.mock
async def test_gives_up_after_retries(make_config: Callable[..., ScanConfig]) -> None:
    route = respx.get(f"{BASE}down").mock(side_effect=httpx.ConnectTimeout("slow"))
    async with HttpClient(make_config(retries=1)) as client:
        with pytest.raises(RequestError, match="ConnectTimeout"):
            await client.fetch(f"{BASE}down")
    assert route.call_count == 2


@respx.mock
async def test_too_many_redirects_is_not_retried(make_config: Callable[..., ScanConfig]) -> None:
    route = respx.get(f"{BASE}loop").respond(302, headers={"Location": f"{BASE}loop"})
    async with HttpClient(make_config(follow_redirects=True, retries=3)) as client:
        with pytest.raises(RequestError, match="TooManyRedirects"):
            await client.fetch(f"{BASE}loop")
    assert route.call_count > 1  # one logical attempt, many redirect hops


@respx.mock
async def test_get_text(make_config: Callable[..., ScanConfig]) -> None:
    respx.get(f"{BASE}robots.txt").respond(200, text="User-agent: *")
    async with HttpClient(make_config(method="HEAD")) as client:
        assert await client.get_text(f"{BASE}robots.txt") == (200, "User-agent: *")


# --------------------------------------------------------------------- rate limiter
def test_rate_limiter_interval() -> None:
    assert RateLimiter(10).interval == pytest.approx(0.1)
    assert RateLimiter(10, delay=0.5).interval == pytest.approx(0.5)
    assert not RateLimiter(0, 0).enabled
    with pytest.raises(ValueError, match=">= 0"):
        RateLimiter(-1)


async def test_rate_limiter_spaces_requests() -> None:
    limiter = RateLimiter(rate=50)  # 20 ms apart
    start = time.monotonic()
    for _ in range(6):
        await limiter.acquire()
    assert time.monotonic() - start >= 0.09


async def test_disabled_rate_limiter_is_instant() -> None:
    limiter = RateLimiter()
    start = time.monotonic()
    for _ in range(1000):
        await limiter.acquire()
    assert time.monotonic() - start < 0.5


async def test_rate_limiter_reaches_high_rates() -> None:
    """Timer oversleep (~15 ms on Windows) must not cap the achievable rate."""
    limiter = RateLimiter(rate=400)
    start = time.monotonic()
    count = 0
    while time.monotonic() - start < 0.5:
        await limiter.acquire()
        count += 1
    assert 150 <= count <= 240  # ~200 expected; the window allows a small burst


async def test_delay_is_a_hard_minimum_gap() -> None:
    limiter = RateLimiter(rate=1000, delay=0.03)
    await limiter.acquire()
    stamps = []
    for _ in range(4):
        await limiter.acquire()
        stamps.append(time.monotonic())
    gaps = [b - a for a, b in itertools.pairwise(stamps)]
    assert min(gaps) >= 0.03
