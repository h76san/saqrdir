"""Scan configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from saqrdir import __version__

DEFAULT_STATUS_CODES: frozenset[int] = frozenset({200, 204, 301, 302, 307, 401, 403})
REDIRECT_CODES: frozenset[int] = frozenset({301, 302, 303, 307, 308})
DEFAULT_USER_AGENT = f"SaqrDir/{__version__}"
SUPPORTED_METHODS: frozenset[str] = frozenset({"GET", "HEAD"})


def normalize_base_url(url: str) -> str:
    """Validate ``url`` and return it with query/fragment removed and a trailing slash.

    Raises:
        ValueError: if the URL is not an absolute http(s) URL.
    """
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"}:
        raise ValueError(f"URL must start with http:// or https:// (got {url!r})")
    if not parts.netloc:
        raise ValueError(f"URL has no host: {url!r}")
    path = parts.path or "/"
    if not path.endswith("/"):
        path += "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc, path, "", ""))


@dataclass
class ScanConfig:
    """Everything a scan needs to know. Validated on construction."""

    url: str
    wordlist: Path
    extensions: list[str] = field(default_factory=list)
    threads: int = 50
    include_status: frozenset[int] | None = None
    exclude_status: frozenset[int] = frozenset()
    filter_sizes: frozenset[int] = frozenset()
    filter_words: frozenset[int] = frozenset()
    recursive: bool = False
    depth: int = 2
    follow_redirects: bool = False
    headers: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    user_agent: str = DEFAULT_USER_AGENT
    method: str = "GET"
    proxy: str | None = None
    rate: float = 30.0
    delay: float = 0.0
    timeout: float = 10.0
    retries: int = 2
    respect_robots: bool = False
    auto_calibrate: bool = True
    verify_tls: bool = True

    def __post_init__(self) -> None:
        self.base_url = normalize_base_url(self.url)
        self.method = self.method.upper()
        if self.method not in SUPPORTED_METHODS:
            raise ValueError(f"Unsupported method {self.method!r}; use GET or HEAD")
        if self.threads < 1:
            raise ValueError("threads must be >= 1")
        if self.depth < 1:
            raise ValueError("depth must be >= 1")
        if self.rate < 0 or self.delay < 0:
            raise ValueError("rate and delay must be >= 0")
        if self.timeout <= 0:
            raise ValueError("timeout must be > 0")
        if self.retries < 0:
            raise ValueError("retries must be >= 0")
        if self.proxy is not None and urlsplit(self.proxy).scheme not in {
            "http",
            "https",
            "socks5",
            "socks5h",
        }:
            raise ValueError(f"Proxy must be an http(s):// or socks5:// URL (got {self.proxy!r})")
        if not self.wordlist.is_file():
            raise ValueError(f"Wordlist not found: {self.wordlist}")
