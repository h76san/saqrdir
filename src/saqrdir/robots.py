"""Optional robots.txt support (``--respect-robots``)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

TextFetcher = Callable[[str], Awaitable[tuple[int, str]]]


class RobotsPolicy:
    """Answers "may I request this URL?" according to a robots.txt file."""

    def __init__(self, parser: RobotFileParser | None, user_agent: str) -> None:
        self._parser = parser
        self.user_agent = user_agent

    @classmethod
    def allow_all(cls, user_agent: str = "*") -> RobotsPolicy:
        return cls(None, user_agent)

    @classmethod
    def from_text(cls, text: str, user_agent: str) -> RobotsPolicy:
        parser = RobotFileParser()
        parser.parse(text.splitlines())
        parser.modified()
        return cls(parser, user_agent)

    @property
    def active(self) -> bool:
        return self._parser is not None

    def allowed(self, url: str) -> bool:
        if self._parser is None:
            return True
        return self._parser.can_fetch(self.user_agent, url)


async def load_robots(fetch_text: TextFetcher, base_url: str, user_agent: str) -> RobotsPolicy:
    """Download ``/robots.txt`` for the host of ``base_url``.

    A missing or non-200 robots.txt means "everything allowed".
    """
    status, text = await fetch_text(urljoin(base_url, "/robots.txt"))
    if status != 200:
        return RobotsPolicy.allow_all(user_agent)
    return RobotsPolicy.from_text(text, user_agent)
