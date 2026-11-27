from __future__ import annotations

from saqrdir.robots import RobotsPolicy, load_robots

ROBOTS = """
User-agent: SaqrDir
Disallow: /only-for-saqr

User-agent: *
Disallow: /private
Allow: /private/public
"""


def test_allow_all() -> None:
    policy = RobotsPolicy.allow_all()
    assert not policy.active
    assert policy.allowed("https://t.test/anything")


def test_from_text_generic_agent() -> None:
    policy = RobotsPolicy.from_text(ROBOTS, "Mozilla/5.0")
    assert policy.active
    assert not policy.allowed("https://t.test/private/data")
    assert policy.allowed("https://t.test/blog")


def test_from_text_specific_agent() -> None:
    policy = RobotsPolicy.from_text(ROBOTS, "SaqrDir/0.1.0")
    assert not policy.allowed("https://t.test/only-for-saqr")
    assert policy.allowed("https://t.test/private")


async def test_load_robots_uses_root() -> None:
    seen: list[str] = []

    async def fetch(url: str) -> tuple[int, str]:
        seen.append(url)
        return 200, ROBOTS

    policy = await load_robots(fetch, "https://t.test/app/", "x")
    assert seen == ["https://t.test/robots.txt"]
    assert policy.active


async def test_load_robots_missing_allows_all() -> None:
    async def fetch(url: str) -> tuple[int, str]:
        return 404, "nope"

    assert not (await load_robots(fetch, "https://t.test/", "x")).active
