"""The async scan engine: a bounded worker pool fed by a streaming wordlist."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import quote, urljoin, urlsplit

from saqrdir.config import REDIRECT_CODES, ScanConfig
from saqrdir.filters import Baseline, ResultFilter, calibrate
from saqrdir.http_client import HttpClient, RequestError
from saqrdir.models import Result
from saqrdir.robots import RobotsPolicy, load_robots
from saqrdir.wordlist import count_candidates, iter_candidates

# Characters left untouched when turning a wordlist entry into a URL path.
_SAFE_PATH_CHARS = "/:@!$&'()*+,;=-._~%"
_DIRECTORY_STATUSES = frozenset({200, 204, 401, 403})


class Reporter(Protocol):
    """Receives live events from the scanner (progress bar, printing, ...)."""

    def on_start(self, target: str, total: int) -> None: ...
    def add_total(self, amount: int) -> None: ...
    def advance(self, amount: int = 1) -> None: ...
    def on_directory(self, url: str, depth: int) -> None: ...
    def on_found(self, result: Result) -> None: ...
    def on_warning(self, message: str) -> None: ...
    def on_error(self, url: str, reason: str) -> None: ...


class NullReporter:
    """A reporter that ignores everything (used by tests and library callers)."""

    def on_start(self, target: str, total: int) -> None:
        pass

    def add_total(self, amount: int) -> None:
        pass

    def advance(self, amount: int = 1) -> None:
        pass

    def on_directory(self, url: str, depth: int) -> None:
        pass

    def on_found(self, result: Result) -> None:
        pass

    def on_warning(self, message: str) -> None:
        pass

    def on_error(self, url: str, reason: str) -> None:
        pass


class ScanError(Exception):
    """The scan could not start (e.g. the target is unreachable)."""


@dataclass
class ScanStats:
    requests: int = 0
    errors: int = 0
    filtered: int = 0
    skipped_robots: int = 0
    directories: int = 0
    started: float = 0.0
    finished: float = 0.0
    interrupted: bool = False

    @property
    def duration(self) -> float:
        end = self.finished or time.monotonic()
        return max(end - self.started, 0.0) if self.started else 0.0

    @property
    def rate(self) -> float:
        duration = self.duration
        return (self.requests + self.errors) / duration if duration > 0 else 0.0


def is_directory(result: Result) -> bool:
    """Heuristic: does ``result`` look like a directory we could recurse into?"""
    path = urlsplit(result.url).path
    if path.endswith("/"):
        return result.status in _DIRECTORY_STATUSES
    if result.redirect:
        followed_or_redirected = result.status in REDIRECT_CODES or result.status < 300
        target_path = urlsplit(result.redirect).path
        return followed_or_redirected and target_path == path + "/"
    return False


class Scanner:
    """Runs a scan described by a :class:`ScanConfig`.

    Results are collected in :attr:`results` as they are found, so partial
    results survive cancellation (Ctrl+C).
    """

    def __init__(self, config: ScanConfig, reporter: Reporter | None = None) -> None:
        self.config = config
        self.reporter: Reporter = reporter or NullReporter()
        self.filter = ResultFilter(
            include_status=config.include_status,
            exclude_status=config.exclude_status,
            filter_sizes=config.filter_sizes,
            filter_words=config.filter_words,
        )
        self.results: list[Result] = []
        self.stats = ScanStats()
        self.robots = RobotsPolicy.allow_all(config.user_agent)
        self._pending: deque[tuple[str, int]] = deque()
        self._seen_dirs: set[str] = set()
        self._per_dir_total = 0

    async def run(self) -> list[Result]:
        """Run the whole scan (including recursion) and return what was found."""
        self.stats = ScanStats(started=time.monotonic())
        try:
            async with HttpClient(self.config) as client:
                if self.config.respect_robots:
                    await self._load_robots(client)
                self._per_dir_total = count_candidates(self.config.wordlist, self.config.extensions)
                base = self.config.base_url
                self._seen_dirs.add(base)
                self._pending.append((base, 0))
                self.reporter.on_start(base, self._per_dir_total)
                while self._pending:
                    dir_url, depth = self._pending.popleft()
                    await self._scan_directory(client, dir_url, depth)
        except asyncio.CancelledError:
            self.stats.interrupted = True
            raise
        finally:
            self.stats.finished = time.monotonic()
        if self.stats.requests == 0 and self.stats.errors > 0:
            self.reporter.on_warning(
                f"All {self.stats.errors} requests failed - is the target reachable?"
            )
        return self.results

    async def _load_robots(self, client: HttpClient) -> None:
        try:
            self.robots = await load_robots(
                client.get_text, self.config.base_url, self.config.user_agent
            )
        except RequestError as exc:
            self.reporter.on_warning(f"Could not fetch robots.txt ({exc.reason}); ignoring it.")
            return
        if self.robots.active:
            self.reporter.on_warning("robots.txt loaded: disallowed paths will be skipped.")

    async def _calibrate(self, client: HttpClient, dir_url: str, depth: int) -> list[Baseline]:
        if not self.config.auto_calibrate:
            return []

        async def fetch(url: str) -> Result:
            return await client.fetch(url, depth=depth)

        try:
            baselines = await calibrate(fetch, dir_url, self.filter, self.config.extensions)
        except RequestError as exc:
            if depth == 0:
                raise ScanError(f"Cannot reach {dir_url} ({exc.reason})") from exc
            self.reporter.on_warning(f"Calibration failed for {dir_url}: {exc.reason}")
            return []
        for baseline in baselines:
            self.reporter.on_warning(
                f"Wildcard response detected under {dir_url} ({baseline.describe()}). "
                "Auto-calibrated: matching responses will be hidden."
            )
        return baselines

    async def _scan_directory(self, client: HttpClient, dir_url: str, depth: int) -> None:
        self.stats.directories += 1
        self.reporter.on_directory(dir_url, depth)
        baselines = await self._calibrate(client, dir_url, depth)

        workers = self.config.threads
        queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=workers * 4)

        async def producer() -> None:
            for candidate in iter_candidates(self.config.wordlist, self.config.extensions):
                await queue.put(candidate)
            for _ in range(workers):
                await queue.put(None)

        async def worker() -> None:
            while True:
                candidate = await queue.get()
                if candidate is None:
                    return
                await self._probe(client, dir_url, candidate, depth, baselines)

        tasks = [asyncio.create_task(producer())]
        tasks.extend(asyncio.create_task(worker()) for _ in range(workers))
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _probe(
        self,
        client: HttpClient,
        dir_url: str,
        candidate: str,
        depth: int,
        baselines: list[Baseline],
    ) -> None:
        url = urljoin(dir_url, quote(candidate, safe=_SAFE_PATH_CHARS))
        try:
            if not self.robots.allowed(url):
                self.stats.skipped_robots += 1
                return
            try:
                result = await client.fetch(url, depth=depth)
            except RequestError as exc:
                self.stats.errors += 1
                self.reporter.on_error(url, exc.reason)
                return
            self.stats.requests += 1
            if self.filter.reason(result, baselines) is not None:
                self.stats.filtered += 1
                return
            self.results.append(result)
            self.reporter.on_found(result)
            self._maybe_recurse(result, depth)
        finally:
            self.reporter.advance()

    def _maybe_recurse(self, result: Result, depth: int) -> None:
        if not self.config.recursive or depth + 1 > self.config.depth:
            return
        if not is_directory(result):
            return
        dir_url = result.url if result.url.endswith("/") else result.url + "/"
        if dir_url in self._seen_dirs:
            return
        self._seen_dirs.add(dir_url)
        self._pending.append((dir_url, depth + 1))
        self.reporter.add_total(self._per_dir_total)
