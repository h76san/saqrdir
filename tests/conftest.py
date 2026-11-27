from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from saqrdir.config import ScanConfig

BASE = "https://target.test/"


@pytest.fixture(autouse=True)
def _isolated_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep the first-run disclaimer marker out of the real home directory."""
    monkeypatch.setenv("SAQRDIR_HOME", str(tmp_path_factory.mktemp("home")))


@pytest.fixture
def make_wordlist(tmp_path: Path) -> Callable[..., Path]:
    def _make(*words: str, name: str = "words.txt") -> Path:
        path = tmp_path / name
        path.write_text("\n".join(words) + "\n", encoding="utf-8")
        return path

    return _make


@pytest.fixture
def make_config(make_wordlist: Callable[..., Path]) -> Callable[..., ScanConfig]:
    def _make(words: tuple[str, ...] = ("admin", "login"), **overrides: object) -> ScanConfig:
        params: dict[str, object] = {
            "url": BASE,
            "wordlist": make_wordlist(*words),
            "threads": 4,
            "rate": 0,
            "retries": 0,
            "timeout": 2,
        }
        params.update(overrides)
        return ScanConfig(**params)  # type: ignore[arg-type]

    return _make
