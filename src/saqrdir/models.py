"""Core data structures."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Result:
    """A single HTTP response that SaqrDir considered worth reporting.

    Attributes:
        url: Full URL that was requested.
        status: HTTP status code (the final one if redirects were followed).
        length: Body size in bytes (``Content-Length`` for bodiless HEAD responses).
        words: Number of whitespace-separated words in the body.
        lines: Number of lines in the body.
        redirect: Redirect target (``Location`` header, or the final URL when
            redirects were followed). ``None`` if there was no redirect.
        elapsed: Round-trip time in seconds.
        path: The URL path (e.g. ``/admin/login.php``), handy for display.
        depth: Recursion depth at which the result was discovered (0 = base URL).
    """

    url: str
    status: int
    length: int
    words: int
    lines: int
    redirect: str | None = None
    elapsed: float = 0.0
    path: str = ""
    depth: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Return the result as a plain, JSON-serialisable dict."""
        return asdict(self)
