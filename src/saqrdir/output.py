"""Export results as JSON, CSV or plain text."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from saqrdir import __version__
from saqrdir.models import Result

FORMATS: tuple[str, ...] = ("json", "csv", "txt")
CSV_FIELDS: tuple[str, ...] = (
    "url",
    "path",
    "status",
    "length",
    "words",
    "lines",
    "redirect",
    "elapsed",
    "depth",
)


def infer_format(path: Path, fmt: str | None = None) -> str:
    """Pick the output format: explicit ``fmt`` wins, else the file extension, else txt."""
    if fmt:
        chosen = fmt.lower()
        if chosen not in FORMATS:
            raise ValueError(f"Unknown format {fmt!r}; choose one of {', '.join(FORMATS)}")
        return chosen
    suffix = path.suffix.lower().lstrip(".")
    return suffix if suffix in FORMATS else "txt"


def _sorted(results: Sequence[Result]) -> list[Result]:
    return sorted(results, key=lambda r: (r.url, r.status))


def format_json(results: Sequence[Result], meta: Mapping[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {
        "tool": "saqrdir",
        "version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **(meta or {}),
        "count": len(results),
        "results": [r.to_dict() for r in _sorted(results)],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def format_csv(results: Sequence[Result]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for result in _sorted(results):
        row = result.to_dict()
        row["redirect"] = row["redirect"] or ""
        writer.writerow({key: row[key] for key in CSV_FIELDS})
    return buffer.getvalue()


def format_txt(results: Sequence[Result]) -> str:
    lines = []
    for r in _sorted(results):
        line = f"{r.status:<4} {r.length:>9}  {r.url}"
        if r.redirect:
            line += f"  -> {r.redirect}"
        lines.append(line)
    return "\n".join(lines) + ("\n" if lines else "")


def render(results: Sequence[Result], fmt: str, meta: Mapping[str, Any] | None = None) -> str:
    if fmt == "json":
        return format_json(results, meta)
    if fmt == "csv":
        return format_csv(results)
    if fmt == "txt":
        return format_txt(results)
    raise ValueError(f"Unknown format {fmt!r}")


def write_results(
    results: Sequence[Result],
    path: Path,
    fmt: str | None = None,
    meta: Mapping[str, Any] | None = None,
) -> str:
    """Write ``results`` to ``path``. Returns the format that was used."""
    chosen = infer_format(path, fmt)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(results, chosen, meta), encoding="utf-8", newline="")
    return chosen
