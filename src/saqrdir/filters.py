"""Status / size / word filtering and wildcard (soft-404) calibration."""

from __future__ import annotations

import secrets
import string
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from urllib.parse import urljoin

from saqrdir.config import DEFAULT_STATUS_CODES
from saqrdir.models import Result

Fetcher = Callable[[str], Awaitable[Result]]

_ALPHABET = string.ascii_lowercase + string.digits
# Probe names of different lengths: if the server reflects the requested path
# in its error page, the spread of response sizes tells us how much to tolerate.
PROBE_LENGTHS: tuple[int, ...] = (12, 24, 36)
MAX_EXTENSION_PROBES = 3


def parse_int_set(spec: str | None) -> frozenset[int]:
    """Parse ``"200,301,400-404"`` into ``{200, 301, 400, 401, 402, 403, 404}``.

    Raises:
        ValueError: on malformed input.
    """
    if not spec:
        return frozenset()
    values: set[int] = set()
    for raw in spec.split(","):
        part = raw.strip()
        if not part:
            continue
        try:
            if "-" in part:
                low_s, high_s = part.split("-", 1)
                low, high = int(low_s), int(high_s)
                if low > high:
                    raise ValueError
                values.update(range(low, high + 1))
            else:
                values.add(int(part))
        except ValueError:
            raise ValueError(f"Invalid number or range: {part!r}") from None
    return frozenset(values)


#: Extra bytes of tolerance on top of the fit's own noise.
SIZE_TOLERANCE = 2


@dataclass(frozen=True)
class Baseline:
    """Fingerprint of the server's response to paths that cannot exist.

    Many soft-404 pages echo the requested path, so their size grows with the
    URL. Probes of different lengths let us fit ``size = intercept + slope * len(url)``
    and predict the junk size for any candidate URL, instead of using a
    blunt size window that would hide small real pages.
    """

    status: int
    intercept: float
    slope: float
    tolerance: float
    min_length: int
    max_length: int
    words: frozenset[int]
    lines: frozenset[int]
    redirect: str | None = None

    def expected_length(self, url: str) -> float:
        return self.intercept + self.slope * len(url)

    def matches(self, result: Result) -> bool:
        """Return ``True`` if ``result`` looks like the same junk response."""
        if result.status != self.status:
            return False
        if self.redirect is not None and result.redirect == self.redirect:
            return True
        if abs(result.length - self.expected_length(result.url)) <= self.tolerance:
            return True
        # Same shape (word + line count) even though the size moved, e.g. a
        # reflected path that got URL-decoded. Only meaningful for real bodies.
        return result.words > 0 and result.words in self.words and result.lines in self.lines

    @classmethod
    def from_group(cls, results: Sequence[Result]) -> Baseline:
        xs = [float(len(r.url)) for r in results]
        ys = [float(r.length) for r in results]
        n = len(results)
        mean_x, mean_y = sum(xs) / n, sum(ys) / n
        var_x = sum((x - mean_x) ** 2 for x in xs)
        slope = (
            sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / var_x
            if var_x
            else 0.0
        )
        intercept = mean_y - slope * mean_x
        noise = max(abs(y - (intercept + slope * x)) for x, y in zip(xs, ys, strict=True))
        redirects = {r.redirect for r in results}
        return cls(
            status=results[0].status,
            intercept=intercept,
            slope=slope,
            tolerance=2 * noise + SIZE_TOLERANCE,
            min_length=int(min(ys)),
            max_length=int(max(ys)),
            words=frozenset(r.words for r in results),
            lines=frozenset(r.lines for r in results),
            redirect=next(iter(redirects)) if len(redirects) == 1 else None,
        )

    def describe(self) -> str:
        size = (
            f"{self.min_length} bytes"
            if self.min_length == self.max_length
            else f"{self.min_length}-{self.max_length} bytes"
        )
        if abs(self.slope) >= 0.5:
            size += ", reflects the path"
        target = f", redirect -> {self.redirect}" if self.redirect else ""
        return f"status {self.status}, {size}{target}"


class ResultFilter:
    """Decide whether a response is interesting enough to report.

    Status rules:

    * neither include nor exclude given -> the default set (200, 204, 301, 302, 307, 401, 403)
    * only ``include_status`` -> exactly those codes
    * only ``exclude_status`` -> every code except those
    * both -> ``include_status`` minus ``exclude_status``
    """

    def __init__(
        self,
        include_status: Iterable[int] | None = None,
        exclude_status: Iterable[int] = (),
        filter_sizes: Iterable[int] = (),
        filter_words: Iterable[int] = (),
    ) -> None:
        self.include_status = frozenset(include_status) if include_status is not None else None
        self.exclude_status = frozenset(exclude_status)
        self.filter_sizes = frozenset(filter_sizes)
        self.filter_words = frozenset(filter_words)

    def status_allowed(self, status: int) -> bool:
        if status in self.exclude_status:
            return False
        if self.include_status is not None:
            return status in self.include_status
        if self.exclude_status:
            return True
        return status in DEFAULT_STATUS_CODES

    def reason(self, result: Result, baselines: Sequence[Baseline] = ()) -> str | None:
        """Return why ``result`` is filtered out, or ``None`` if it should be shown."""
        if not self.status_allowed(result.status):
            return "status"
        if result.length in self.filter_sizes:
            return "size"
        if result.words in self.filter_words:
            return "words"
        if any(b.matches(result) for b in baselines):
            return "wildcard"
        return None

    def is_interesting(self, result: Result, baselines: Sequence[Baseline] = ()) -> bool:
        return self.reason(result, baselines) is None


def random_token(length: int) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def probe_paths(extensions: Sequence[str] = ()) -> list[tuple[str, str]]:
    """Return ``(group, path)`` pairs of random paths that should not exist."""
    probes = [("bare", random_token(n)) for n in PROBE_LENGTHS]
    for ext in list(extensions)[:MAX_EXTENSION_PROBES]:
        probes.extend((f"ext:{ext}", f"{random_token(n)}.{ext}") for n in PROBE_LENGTHS[:2])
    return probes


async def calibrate(
    fetch: Fetcher,
    base_url: str,
    result_filter: ResultFilter,
    extensions: Sequence[str] = (),
) -> list[Baseline]:
    """Detect wildcard / soft-404 behaviour under ``base_url``.

    Requests a handful of random paths. Every group of junk responses whose
    status would otherwise be reported becomes a :class:`Baseline`; matching
    responses are then hidden during the scan.

    Raises:
        RequestError: if the target cannot be reached at all.
    """
    groups: dict[tuple[str, int], list[Result]] = defaultdict(list)
    for group, path in probe_paths(extensions):
        result = await fetch(urljoin(base_url, path))
        if result.status != 404 and result_filter.status_allowed(result.status):
            groups[(group, result.status)].append(result)
    return [Baseline.from_group(items) for items in groups.values()]
