from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from saqrdir import wordlist as wl


def test_iter_words_skips_blanks_comments_and_leading_slash(
    make_wordlist: Callable[..., Path],
) -> None:
    path = make_wordlist("# comment", "", "  admin  ", "/login", "   ", "#another", "api/")
    assert list(wl.iter_words(path)) == ["admin", "login", "api/"]


def test_iter_words_is_lazy(make_wordlist: Callable[..., Path]) -> None:
    gen = wl.iter_words(make_wordlist("a", "b", "c"))
    assert next(gen) == "a"
    assert next(gen) == "b"


def test_iter_words_ignores_bad_bytes(tmp_path: Path) -> None:
    path = tmp_path / "bin.txt"
    path.write_bytes(b"ok\n\xff\xfebad\nfine\n")
    assert list(wl.iter_words(path)) == ["ok", "bad", "fine"]


def test_streams_large_file_without_list(tmp_path: Path) -> None:
    path = tmp_path / "big.txt"
    path.write_text("\n".join(f"w{i}" for i in range(50_000)), encoding="utf-8")
    assert wl.count_candidates(path) == 50_000
    assert sum(1 for _ in wl.iter_candidates(path, ["php"])) == 100_000


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, []),
        ("", []),
        ("php,html", ["php", "html"]),
        (" .php , .bak,,php ", ["php", "bak"]),
        (["php", "txt,bak"], ["php", "txt", "bak"]),
    ],
)
def test_parse_extensions(raw: str | list[str] | None, expected: list[str]) -> None:
    assert wl.parse_extensions(raw) == expected


def test_expand_bare_word_first() -> None:
    assert list(wl.expand("index", ["php", "bak"])) == ["index", "index.php", "index.bak"]


def test_expand_directory_gets_no_extension() -> None:
    assert list(wl.expand("admin/", ["php"])) == ["admin/"]


def test_iter_and_count_candidates_agree(make_wordlist: Callable[..., Path]) -> None:
    path = make_wordlist("a", "b/", "c")
    cands = list(wl.iter_candidates(path, ["php", "txt"]))
    assert cands == ["a", "a.php", "a.txt", "b/", "c", "c.php", "c.txt"]
    assert wl.count_candidates(path, ["php", "txt"]) == len(cands)


def test_default_wordlist_exists() -> None:
    path = wl.default_wordlist()
    assert path.is_file()
    assert wl.count_candidates(path) > 300


def test_candidates_are_deduplicated(make_wordlist: Callable[..., Path]) -> None:
    path = make_wordlist("login", "login.php", "login", "admin/", "admin/")
    cands = list(wl.iter_candidates(path, ["php"]))
    assert cands == ["login", "login.php", "login.php.php", "admin/"]
    assert wl.count_candidates(path, ["php"]) == 4
