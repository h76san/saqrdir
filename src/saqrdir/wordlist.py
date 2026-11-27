"""Streaming wordlist reader and extension expansion.

Wordlists are never loaded fully into memory: every function here works
line by line, so multi-gigabyte lists are fine.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from importlib import resources
from pathlib import Path


def default_wordlist() -> Path:
    """Return the path of the bundled ``common.txt`` wordlist."""
    bundled = resources.files("saqrdir").joinpath("wordlists/common.txt")
    if bundled.is_file():
        return Path(str(bundled))
    # Editable / source checkout: <repo>/wordlists/common.txt
    return Path(__file__).resolve().parents[2] / "wordlists" / "common.txt"


def parse_extensions(raw: str | Iterable[str] | None) -> list[str]:
    """Turn ``"php, .html,txt"`` (or an iterable of such strings) into ``["php", "html", "txt"]``.

    Leading dots and whitespace are stripped, empties dropped and duplicates
    removed while keeping the original order.
    """
    if raw is None:
        return []
    chunks = [raw] if isinstance(raw, str) else list(raw)
    seen: dict[str, None] = {}
    for chunk in chunks:
        for part in chunk.split(","):
            ext = part.strip().lstrip(".")
            if ext:
                seen.setdefault(ext, None)
    return list(seen)


def iter_words(path: Path) -> Iterator[str]:
    """Yield cleaned words from ``path``, one at a time.

    Blank lines and lines starting with ``#`` are skipped; surrounding
    whitespace and a leading ``/`` are removed. Undecodable bytes are ignored.
    """
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for raw in handle:
            word = raw.strip()
            if not word or word.startswith("#"):
                continue
            word = word.lstrip("/")
            if word:
                yield word


def expand(word: str, extensions: Iterable[str]) -> Iterator[str]:
    """Yield ``word`` itself followed by ``word.<ext>`` for every extension.

    Words that end with ``/`` are treated as directories and never get an
    extension appended.
    """
    yield word
    if word.endswith("/"):
        return
    for ext in extensions:
        yield f"{word}.{ext}"


def iter_candidates(path: Path, extensions: Iterable[str] = ()) -> Iterator[str]:
    """Stream every unique path to request for ``path`` + ``extensions``.

    Duplicates are dropped, e.g. ``login`` + ``-x php`` and a literal
    ``login.php`` line yield ``login.php`` only once. Only 64-bit hashes are
    kept (not the strings), which is roughly 60 MB per million candidates.
    """
    exts = list(extensions)
    seen: set[int] = set()
    for word in iter_words(path):
        for candidate in expand(word, exts):
            key = hash(candidate)
            if key not in seen:
                seen.add(key)
                yield candidate


def count_candidates(path: Path, extensions: Iterable[str] = ()) -> int:
    """Count the candidates :func:`iter_candidates` would yield."""
    return sum(1 for _ in iter_candidates(path, extensions))
