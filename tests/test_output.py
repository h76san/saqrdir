from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from saqrdir.models import Result
from saqrdir.output import format_csv, format_json, format_txt, infer_format, render, write_results

RESULTS = [
    Result(url="https://t.test/b", status=403, length=10, words=1, lines=1, path="/b"),
    Result(
        url="https://t.test/a",
        status=301,
        length=0,
        words=0,
        lines=0,
        redirect="https://t.test/a/",
        elapsed=0.1,
        path="/a",
    ),
]


@pytest.mark.parametrize(
    ("name", "fmt", "expected"),
    [
        ("out.json", None, "json"),
        ("out.CSV", None, "csv"),
        ("out.txt", None, "txt"),
        ("out.log", None, "txt"),
        ("out.json", "csv", "csv"),
    ],
)
def test_infer_format(name: str, fmt: str | None, expected: str) -> None:
    assert infer_format(Path(name), fmt) == expected


def test_infer_format_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="Unknown format"):
        infer_format(Path("x"), "xml")
    with pytest.raises(ValueError, match="Unknown format"):
        render(RESULTS, "xml")


def test_json() -> None:
    data = json.loads(format_json(RESULTS, {"target": "https://t.test/"}))
    assert data["tool"] == "saqrdir"
    assert data["target"] == "https://t.test/"
    assert data["count"] == 2
    assert [r["path"] for r in data["results"]] == ["/a", "/b"]  # sorted
    assert data["results"][0]["redirect"] == "https://t.test/a/"


def test_csv() -> None:
    rows = list(csv.DictReader(io.StringIO(format_csv(RESULTS))))
    assert rows[0]["url"] == "https://t.test/a"
    assert rows[0]["status"] == "301"
    assert rows[1]["redirect"] == ""


def test_txt() -> None:
    lines = format_txt(RESULTS).splitlines()
    assert lines[0].startswith("301")
    assert lines[0].endswith("-> https://t.test/a/")
    assert "https://t.test/b" in lines[1]
    assert format_txt([]) == ""


def test_write_results(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "out.json"
    assert write_results(RESULTS, target) == "json"
    assert json.loads(target.read_text(encoding="utf-8"))["count"] == 2
    assert write_results(RESULTS, tmp_path / "out.dat", "csv") == "csv"
