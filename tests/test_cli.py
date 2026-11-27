from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
import respx
from rich.console import Console
from typer.testing import CliRunner

from saqrdir import __version__, cli
from saqrdir.engine import ScanStats
from saqrdir.models import Result
from saqrdir.ui import RichReporter, render_summary, result_line, status_style

BASE = "https://target.test/"
ANY = r"https://target\.test/.*"
runner = CliRunner()


def invoke(*args: str) -> tuple[int, str]:
    result = runner.invoke(cli.app, ["--no-banner", "--rate", "0", *args])
    return result.exit_code, result.output


def test_version() -> None:
    result = runner.invoke(cli.app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_help_shows_disclaimer() -> None:
    # CI (e.g. GITHUB_ACTIONS) makes rich emit colour codes that split option
    # names, so strip ANSI escapes before matching.
    result = runner.invoke(cli.app, ["--help"], env={"COLUMNS": "200"})
    assert result.exit_code == 0
    text = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    assert "written authorization" in text
    assert "--recursive" in text


@respx.mock
def test_found_exit_code_and_json_output(
    make_wordlist: Callable[..., Path], tmp_path: Path
) -> None:
    respx.get(f"{BASE}admin").respond(200, text="admin panel")
    respx.get(url__regex=ANY).respond(404)
    out = tmp_path / "out.json"
    code, output = invoke("-u", BASE, "-w", str(make_wordlist("admin", "nope")), "-o", str(out))
    assert code == cli.EXIT_FOUND, output
    assert "/admin" in output
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["count"] == 1
    assert data["target"] == BASE


@respx.mock
def test_nothing_found_exit_code(make_wordlist: Callable[..., Path]) -> None:
    respx.get(url__regex=ANY).respond(404)
    code, output = invoke("-u", BASE, "-w", str(make_wordlist("a", "b")))
    assert code == cli.EXIT_NOTHING_FOUND
    assert "No paths found" in output


@respx.mock
def test_quiet_prints_only_urls(make_wordlist: Callable[..., Path], tmp_path: Path) -> None:
    respx.get(f"{BASE}a.php").respond(200, text="x")
    respx.get(f"{BASE}b").respond(403)
    respx.get(url__regex=ANY).respond(404)
    out = tmp_path / "r.csv"
    code, output = invoke(
        "-u",
        BASE,
        "-w",
        str(make_wordlist("a", "b")),
        "-x",
        "php",
        "-q",
        "-o",
        str(out),
        "-f",
        "csv",
    )
    assert code == 0
    urls = [line for line in output.splitlines() if line.startswith("http")]
    assert sorted(urls) == [f"{BASE}a.php", f"{BASE}b"]
    assert "Discovered" not in output
    assert out.read_text(encoding="utf-8").startswith("url,path,status")


@respx.mock
def test_headers_cookies_and_ua_are_sent(make_wordlist: Callable[..., Path]) -> None:
    route = respx.get(f"{BASE}x").respond(200, text="ok")
    respx.get(url__regex=ANY).respond(404)
    code, _ = invoke(
        "-u", BASE, "-w", str(make_wordlist("x")),
        "-H", "Authorization: Bearer abc", "-c", "session=1; theme=dark", "-a", "Custom/9",
        "--no-calibrate",
    )  # fmt: skip
    assert code == 0
    sent = route.calls.last.request.headers
    assert sent["authorization"] == "Bearer abc"
    assert sent["cookie"] == "session=1; theme=dark"
    assert sent["user-agent"] == "Custom/9"


@respx.mock
def test_status_flags(make_wordlist: Callable[..., Path]) -> None:
    respx.get(f"{BASE}boom").respond(500)
    respx.get(url__regex=ANY).respond(404)
    code, output = invoke("-u", BASE, "-w", str(make_wordlist("boom", "nope")), "-s", "500-599")
    assert code == 0
    assert "/boom" in output


@respx.mock
def test_unreachable_target_is_error(make_wordlist: Callable[..., Path]) -> None:
    respx.get(url__regex=ANY).mock(side_effect=httpx.ConnectError("refused"))
    code, output = invoke("-u", BASE, "-w", str(make_wordlist("a")), "--retries", "0")
    assert code == cli.EXIT_ERROR
    assert "Cannot reach" in output


@pytest.mark.parametrize(
    "args",
    [
        ("-u", "ftp://nope"),
        ("-u", BASE, "-H", "no-colon"),
        ("-u", BASE, "-c", "novalue"),
        ("-u", BASE, "-s", "abc"),
        ("-u", BASE, "--proxy", "file:///x"),
    ],
)
def test_bad_arguments(args: tuple[str, ...]) -> None:
    code, _ = invoke(*args)
    assert code == 2


def test_keyboard_interrupt_reports_partial(
    make_wordlist: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(coro: object) -> None:
        coro.close()  # type: ignore[attr-defined]
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.asyncio, "run", fake_run)
    code, output = invoke("-u", BASE, "-w", str(make_wordlist("a")))
    assert code == cli.EXIT_ERROR
    assert "Interrupted" in output


def test_disclaimer_only_first_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SAQRDIR_HOME", str(tmp_path / "h"))
    console = Console(record=True, width=200)
    cli.show_first_run_disclaimer(console)
    cli.show_first_run_disclaimer(console)
    assert console.export_text().count("LEGAL NOTICE") == 1


@respx.mock
def test_banner_printed(make_wordlist: Callable[..., Path]) -> None:
    respx.get(url__regex=ANY).respond(404)
    result = runner.invoke(
        cli.app,
        ["-u", BASE, "-w", str(make_wordlist("a")), "-x", "php", "-r", "-p", "http://127.0.0.1:1"],
    )
    # The proxy is unreachable for real traffic but respx intercepts first.
    assert "SaqrDir" in result.output
    assert "Extensions" in result.output


# --------------------------------------------------------------------- ui helpers
def test_status_styles() -> None:
    assert status_style(200) == "bold green"
    assert status_style(301) == "cyan"
    assert status_style(403) == "yellow"
    assert status_style(503) == "bold red"
    assert status_style(418) == "magenta"


def test_result_line_and_summary() -> None:
    r = Result(
        url=f"{BASE}a", status=301, length=0, words=0, lines=0, redirect=f"{BASE}a/", path="/a"
    )
    assert "-> https://target.test/a/" in result_line(r).plain
    console = Console(record=True, width=200)
    render_summary(console, [r], ScanStats(requests=3, skipped_robots=1, started=1.0, finished=2.0))
    text = console.export_text()
    assert "Discovered paths (1)" in text
    assert "skipped (robots.txt)" in text


def test_reporter_with_progress_bar() -> None:
    console = Console(record=True, width=200, force_terminal=True)
    reporter = RichReporter(console, console, verbose=True, show_progress=True)
    r = Result(url=f"{BASE}a", status=200, length=1, words=1, lines=1, path="/a")
    with reporter:
        reporter.on_start(BASE, 2)
        reporter.add_total(2)
        reporter.on_directory(BASE, 0)
        reporter.on_found(r)
        reporter.on_warning("careful")
        reporter.on_error(f"{BASE}b", "timeout")
        reporter.advance(4)
    text = console.export_text()
    assert "/a" in text
    assert "careful" in text
    assert "timeout" in text


def test_control_characters_are_neutralised() -> None:
    from saqrdir.ui import safe

    evil = Result(
        url=f"{BASE}a", status=302, length=0, words=0, lines=0,
        redirect="https://x.test/\x1b[2J\x1b]0;pwned\x07", path="/a",
    )  # fmt: skip
    plain = result_line(evil).plain
    assert "\x1b" not in plain
    assert "\x07" not in plain
    assert r"\x1b[2J" in plain
    assert safe("normal/path") == "normal/path"
