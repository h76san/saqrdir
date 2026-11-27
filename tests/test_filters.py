from __future__ import annotations

import httpx
import pytest
import respx

from saqrdir.filters import Baseline, ResultFilter, calibrate, parse_int_set, probe_paths
from saqrdir.models import Result


def res(
    status: int = 200,
    length: int = 100,
    words: int = 10,
    lines: int = 5,
    url: str = "https://t.test/x",
    **kw: object,
) -> Result:
    return Result(url=url, status=status, length=length, words=words, lines=lines, **kw)  # type: ignore[arg-type]


# --------------------------------------------------------------------- parsing
def test_parse_int_set_values_and_ranges() -> None:
    assert parse_int_set("200, 301,400-403") == {200, 301, 400, 401, 402, 403}
    assert parse_int_set("") == frozenset()
    assert parse_int_set(None) == frozenset()
    assert parse_int_set("200,,") == {200}


@pytest.mark.parametrize("bad", ["abc", "500-400", "1-x"])
def test_parse_int_set_rejects_garbage(bad: str) -> None:
    with pytest.raises(ValueError, match="Invalid"):
        parse_int_set(bad)


# --------------------------------------------------------------------- status rules
def test_default_statuses() -> None:
    f = ResultFilter()
    for code in (200, 204, 301, 302, 307, 401, 403):
        assert f.status_allowed(code)
    for code in (404, 500, 400, 308):
        assert not f.status_allowed(code)


def test_include_overrides_default() -> None:
    f = ResultFilter(include_status={500})
    assert f.status_allowed(500)
    assert not f.status_allowed(200)


def test_exclude_alone_means_everything_else() -> None:
    f = ResultFilter(exclude_status={404})
    assert f.status_allowed(500)
    assert f.status_allowed(200)
    assert not f.status_allowed(404)


def test_include_minus_exclude() -> None:
    f = ResultFilter(include_status={200, 403}, exclude_status={403})
    assert f.status_allowed(200)
    assert not f.status_allowed(403)


# --------------------------------------------------------------------- size / words
def test_reason_reports_each_filter() -> None:
    f = ResultFilter(filter_sizes={100}, filter_words={7})
    assert f.reason(res(status=404)) == "status"
    assert f.reason(res(length=100)) == "size"
    assert f.reason(res(length=5, words=7)) == "words"
    assert f.reason(res(length=5, words=8)) is None
    assert f.is_interesting(res(length=5, words=8))


# --------------------------------------------------------------------- baselines
def at(path: str, length: int, **kw: object) -> Result:
    return res(length=length, url=f"https://t.test/{path}", **kw)


def test_baseline_static_size_is_exact() -> None:
    b = Baseline.from_group([at("a" * 12, 1000), at("b" * 24, 1000), at("c" * 36, 1000)])
    assert b.slope == 0
    assert b.matches(at("x", 1001, words=99))
    assert not b.matches(at("x", 1010, words=99))
    assert not b.matches(res(status=403, length=1000))


def test_baseline_models_reflected_path() -> None:
    # Junk page = 30 bytes of template + the path, echoed twice.
    probes = [
        at(p, 30 + 2 * (len("https://t.test/") + len(p))) for p in ("a" * 12, "b" * 24, "c" * 36)
    ]
    b = Baseline.from_group(probes)
    assert b.slope == pytest.approx(2.0)
    assert b.matches(at("login.php", 30 + 2 * len("https://t.test/login.php"), words=99))
    # A small real page under the same status is NOT hidden.
    assert not b.matches(at("login.php", 18, words=1))
    assert "reflects the path" in b.describe()


def test_baseline_matches_by_shape() -> None:
    b = Baseline.from_group([res(length=500, words=40, lines=12)] * 2)
    assert b.matches(res(length=900, words=40, lines=12))
    assert not b.matches(res(length=900, words=41, lines=12))


def test_baseline_empty_body_shape_is_not_a_match() -> None:
    b = Baseline.from_group([res(length=0, words=0, lines=0)] * 2)
    assert not b.matches(res(length=50, words=0, lines=0))


def test_baseline_redirect_wildcard() -> None:
    probe = res(status=302, length=0, words=0, lines=0, redirect="https://t.test/login")
    b = Baseline.from_group([probe, probe])
    assert b.redirect == "https://t.test/login"
    assert b.matches(res(status=302, length=999, redirect="https://t.test/login"))
    assert "redirect" in b.describe()


def test_baseline_mixed_redirects_have_no_shared_target() -> None:
    a = res(status=301, redirect="https://t.test/a/")
    c = res(status=301, redirect="https://t.test/b/")
    assert Baseline.from_group([a, c]).redirect is None


def test_reason_wildcard() -> None:
    b = Baseline.from_group([res(length=300)] * 3)
    assert ResultFilter().reason(res(length=300), [b]) == "wildcard"
    assert "300 bytes" in b.describe()


def test_probe_paths_shapes() -> None:
    probes = probe_paths(["php", "bak", "old", "zip"])
    bare = [p for g, p in probes if g == "bare"]
    assert sorted(len(p) for p in bare) == [12, 24, 36]
    ext_groups = {g for g, _ in probes if g.startswith("ext:")}
    assert ext_groups == {"ext:php", "ext:bak", "ext:old"}  # capped at 3


# --------------------------------------------------------------------- calibration (HTTP)
async def _fetch_via(client: httpx.AsyncClient, url: str) -> Result:
    r = await client.get(url)
    return Result(
        url=url, status=r.status_code, length=len(r.content), words=len(r.content.split()), lines=1
    )


@respx.mock
async def test_calibrate_detects_soft_404() -> None:
    respx.get(url__regex=r"https://t\.test/.*").respond(200, text="<html>Not here, sorry</html>")
    async with httpx.AsyncClient() as client:
        baselines = await calibrate(
            lambda u: _fetch_via(client, u), "https://t.test/", ResultFilter()
        )
    assert len(baselines) == 1
    assert baselines[0].status == 200


@respx.mock
async def test_calibrate_clean_server_has_no_baseline() -> None:
    respx.get(url__regex=r"https://t\.test/.*").respond(404)
    async with httpx.AsyncClient() as client:
        baselines = await calibrate(
            lambda u: _fetch_via(client, u), "https://t.test/", ResultFilter(), ["php"]
        )
    assert baselines == []


@respx.mock
async def test_calibrate_groups_extension_probes_separately() -> None:
    respx.get(url__regex=r"https://t\.test/[a-z0-9]+\.php$").respond(200, text="php " * 500)
    respx.get(url__regex=r"https://t\.test/.*").respond(200, text="short")
    async with httpx.AsyncClient() as client:
        baselines = await calibrate(
            lambda u: _fetch_via(client, u), "https://t.test/", ResultFilter(), ["php"]
        )
    assert sorted(b.min_length for b in baselines) == [5, 2000]
