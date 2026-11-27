"""Thin async HTTP layer on top of :mod:`httpx` with retries and rate limiting."""

from __future__ import annotations

import asyncio
import time
from types import TracebackType
from urllib.parse import urljoin, urlsplit

import httpx

from saqrdir.config import REDIRECT_CODES, ScanConfig
from saqrdir.models import Result
from saqrdir.ratelimit import RateLimiter


class RequestError(Exception):
    """A request failed permanently (after all retries)."""

    def __init__(self, url: str, reason: str) -> None:
        super().__init__(f"{url}: {reason}")
        self.url = url
        self.reason = reason


def build_headers(config: ScanConfig) -> httpx.Headers:
    """Merge User-Agent, custom headers and cookies into one header set."""
    headers = httpx.Headers({"User-Agent": config.user_agent, "Accept": "*/*"})
    headers.update(config.headers)
    if config.cookies:
        jar = "; ".join(f"{name}={value}" for name, value in config.cookies.items())
        existing = headers.get("cookie")
        headers["Cookie"] = f"{existing}; {jar}" if existing else jar
    return headers


def _describe(exc: BaseException | None) -> str:
    if exc is None:
        return "unknown error"
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _content_length(response: httpx.Response) -> int:
    try:
        return max(int(response.headers.get("content-length", "0")), 0)
    except ValueError:
        return 0


class HttpClient:
    """Async HTTP client used by the scan engine.

    Use as an async context manager::

        async with HttpClient(config) as client:
            result = await client.fetch("https://example.com/admin")
    """

    def __init__(self, config: ScanConfig, limiter: RateLimiter | None = None) -> None:
        self.config = config
        self.limiter = limiter or RateLimiter(config.rate, config.delay)
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> HttpClient:
        pool = max(self.config.threads, 1)
        self._client = httpx.AsyncClient(
            headers=build_headers(self.config),
            timeout=httpx.Timeout(self.config.timeout),
            follow_redirects=self.config.follow_redirects,
            verify=self.config.verify_tls,
            proxy=self.config.proxy,
            limits=httpx.Limits(max_connections=pool, max_keepalive_connections=pool),
        )
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("HttpClient must be used as an async context manager")
        return self._client

    async def _send(self, method: str, url: str) -> tuple[httpx.Response, float]:
        attempts = self.config.retries + 1
        last: BaseException | None = None
        for attempt in range(attempts):
            await self.limiter.acquire()
            started = time.perf_counter()
            try:
                response = await self.client.request(method, url)
            except httpx.TransportError as exc:  # timeouts, refused connections, proxy errors
                last = exc
                if attempt + 1 < attempts:
                    await asyncio.sleep(min(0.25 * 2**attempt, 2.0))
                continue
            except httpx.HTTPError as exc:  # too many redirects, invalid URL, decoding...
                raise RequestError(url, _describe(exc)) from exc
            return response, time.perf_counter() - started
        raise RequestError(url, _describe(last))

    async def fetch(
        self, url: str, *, method: str | None = None, path: str | None = None, depth: int = 0
    ) -> Result:
        """Request ``url`` and turn the response into a :class:`Result`.

        Raises:
            RequestError: if the request still fails after all retries.
        """
        verb = (method or self.config.method).upper()
        response, elapsed = await self._send(verb, url)
        body = response.content
        length = len(body) if body else _content_length(response)

        redirect: str | None = None
        if response.history:
            redirect = str(response.url)
        elif response.status_code in REDIRECT_CODES:
            location = response.headers.get("location")
            redirect = urljoin(url, location) if location else None

        return Result(
            url=url,
            status=response.status_code,
            length=length,
            words=len(body.split()),
            lines=body.count(b"\n") + 1 if body else 0,
            redirect=redirect,
            elapsed=round(elapsed, 4),
            path=path if path is not None else (urlsplit(url).path or "/"),
            depth=depth,
        )

    async def get_text(self, url: str) -> tuple[int, str]:
        """GET ``url`` and return ``(status, text)``. Used for robots.txt."""
        response, _ = await self._send("GET", url)
        return response.status_code, response.text
