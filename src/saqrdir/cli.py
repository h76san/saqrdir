"""Command-line interface (``saqrdir``)."""

from __future__ import annotations

import asyncio
import os
from enum import Enum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from saqrdir import __version__
from saqrdir.config import DEFAULT_USER_AGENT, ScanConfig
from saqrdir.engine import ScanError, Scanner
from saqrdir.filters import parse_int_set
from saqrdir.output import write_results
from saqrdir.ui import RichReporter, print_banner, render_summary
from saqrdir.wordlist import default_wordlist, parse_extensions

EXIT_FOUND = 0
EXIT_NOTHING_FOUND = 1
EXIT_ERROR = 2

DISCLAIMER = (
    "LEGAL NOTICE: Only use SaqrDir against systems you own or have explicit, "
    "written authorization to test. Unauthorized scanning may be illegal in your "
    "jurisdiction. You are solely responsible for how you use this tool."
)


class Method(str, Enum):
    GET = "GET"
    HEAD = "HEAD"


class OutputFormat(str, Enum):
    json = "json"
    csv = "csv"
    txt = "txt"


def config_dir() -> Path:
    return Path(os.environ.get("SAQRDIR_HOME") or Path.home() / ".saqrdir")


def show_first_run_disclaimer(console: Console) -> None:
    """Print the full legal notice once per machine/user."""
    marker = config_dir() / "disclaimer-shown"
    if marker.exists():
        return
    console.print(f"[bold yellow]{DISCLAIMER}[/]\n")
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"shown by saqrdir {__version__}\n", encoding="utf-8")
    except OSError:  # pragma: no cover - read-only home etc.
        pass


def parse_headers(values: list[str]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for raw in values:
        name, sep, value = raw.partition(":")
        if not sep or not name.strip():
            raise typer.BadParameter(f"Header must look like 'Name: value' (got {raw!r})")
        headers[name.strip()] = value.strip()
    return headers


def parse_cookies(values: list[str]) -> dict[str, str]:
    cookies: dict[str, str] = {}
    for raw in values:
        for pair in raw.split(";"):
            if not pair.strip():
                continue
            name, sep, value = pair.partition("=")
            if not sep or not name.strip():
                raise typer.BadParameter(f"Cookie must look like 'name=value' (got {pair!r})")
            cookies[name.strip()] = value.strip()
    return cookies


def _int_set(value: str | None, flag: str) -> frozenset[int]:
    try:
        return parse_int_set(value)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint=flag) from exc


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"saqrdir {__version__}")
        raise typer.Exit()


app = typer.Typer(
    add_completion=False,
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
)


@app.command(
    help=(
        "Fast, polite, async directory & file brute-forcer.\n\n"
        "Requests BASE_URL/<word> for every word in a wordlist and reports the paths "
        "that exist, based on status code and response size.\n\n"
        f"[bold yellow]{DISCLAIMER}[/]"
    ),
    epilog=(
        "Exit codes: 0 = paths found, 1 = nothing found, 2 = error or interrupted.  "
        "Example: saqrdir -u https://example.com -w common.txt -x php,bak -t 100"
    ),
)
def main(
    url: Annotated[
        str, typer.Option("-u", "--url", help="Target base URL, e.g. https://example.com/")
    ],
    wordlist: Annotated[
        Path | None,
        typer.Option(
            "-w",
            "--wordlist",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Wordlist file (streamed line by line). Defaults to the bundled common.txt.",
        ),
    ] = None,
    extensions: Annotated[
        list[str] | None,
        typer.Option("-x", "--extensions", help="Extensions to append, e.g. php,html,bak."),
    ] = None,
    threads: Annotated[
        int, typer.Option("-t", "--threads", min=1, max=1000, help="Concurrent workers.")
    ] = 50,
    include_status: Annotated[
        str | None,
        typer.Option(
            "-s",
            "--include-status",
            help="Status codes to show, e.g. 200,301,400-499. "
            "[dim]Default: 200,204,301,302,307,401,403[/]",
        ),
    ] = None,
    exclude_status: Annotated[
        str | None,
        typer.Option(
            "-b",
            "--exclude-status",
            help="Status codes to hide. Alone, it means 'show everything except these'.",
        ),
    ] = None,
    filter_size: Annotated[
        str | None, typer.Option("--filter-size", help="Hide responses of these byte sizes.")
    ] = None,
    filter_words: Annotated[
        str | None, typer.Option("--filter-words", help="Hide responses with these word counts.")
    ] = None,
    recursive: Annotated[
        bool, typer.Option("-r", "--recursive", help="Re-scan discovered directories.")
    ] = False,
    depth: Annotated[
        int, typer.Option("-d", "--depth", min=1, max=20, help="Maximum recursion depth.")
    ] = 2,
    follow_redirects: Annotated[
        bool, typer.Option("-L", "--follow-redirects", help="Follow HTTP redirects.")
    ] = False,
    header: Annotated[
        list[str] | None,
        typer.Option("-H", "--header", help="Extra header 'Name: value' (repeatable)."),
    ] = None,
    cookie: Annotated[
        list[str] | None,
        typer.Option("-c", "--cookie", help="Cookies 'a=1; b=2' (repeatable)."),
    ] = None,
    user_agent: Annotated[
        str, typer.Option("-a", "--user-agent", help="User-Agent header.")
    ] = DEFAULT_USER_AGENT,
    method: Annotated[
        Method,
        typer.Option("-m", "--method", case_sensitive=False, help="HEAD is faster (no body)."),
    ] = Method.GET,
    proxy: Annotated[
        str | None,
        typer.Option("-p", "--proxy", help="Proxy URL, e.g. http://127.0.0.1:8080 (Burp/ZAP)."),
    ] = None,
    rate: Annotated[
        float, typer.Option("--rate", min=0, help="Max requests per second (0 = unlimited).")
    ] = 30.0,
    delay: Annotated[
        float, typer.Option("--delay", min=0, help="Minimum seconds between requests.")
    ] = 0.0,
    timeout: Annotated[
        float, typer.Option("--timeout", min=0.1, help="Per-request timeout in seconds.")
    ] = 10.0,
    retries: Annotated[
        int, typer.Option("--retries", min=0, max=10, help="Retries on connection errors.")
    ] = 2,
    respect_robots: Annotated[
        bool, typer.Option("--respect-robots", help="Skip paths disallowed by robots.txt.")
    ] = False,
    no_calibrate: Annotated[
        bool, typer.Option("--no-calibrate", help="Disable wildcard / soft-404 detection.")
    ] = False,
    insecure: Annotated[
        bool, typer.Option("-k", "--insecure", help="Do not verify TLS certificates.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("-o", "--output", help="Write results to this file.")
    ] = None,
    fmt: Annotated[
        OutputFormat | None,
        typer.Option("-f", "--format", help="Output format (default: from file extension)."),
    ] = None,
    quiet: Annotated[
        bool, typer.Option("-q", "--quiet", help="Print only found URLs (pipe-friendly).")
    ] = False,
    verbose: Annotated[
        bool, typer.Option("-v", "--verbose", help="Also print failed requests.")
    ] = False,
    no_banner: Annotated[
        bool, typer.Option("--no-banner", help="Do not print the start-up banner.")
    ] = False,
    version: Annotated[
        bool | None,
        typer.Option(
            "-V", "--version", callback=_version_callback, is_eager=True, help="Show version."
        ),
    ] = None,
) -> None:
    out = Console(highlight=False)
    err = Console(stderr=True, highlight=False)
    show_first_run_disclaimer(err)

    wordlist_path = wordlist or default_wordlist()
    try:
        config = ScanConfig(
            url=url,
            wordlist=wordlist_path,
            extensions=parse_extensions(extensions),
            threads=threads,
            include_status=_int_set(include_status, "--include-status") or None,
            exclude_status=_int_set(exclude_status, "--exclude-status"),
            filter_sizes=_int_set(filter_size, "--filter-size"),
            filter_words=_int_set(filter_words, "--filter-words"),
            recursive=recursive,
            depth=depth,
            follow_redirects=follow_redirects,
            headers=parse_headers(header or []),
            cookies=parse_cookies(cookie or []),
            user_agent=user_agent,
            method=method.value,
            proxy=proxy,
            rate=rate,
            delay=delay,
            timeout=timeout,
            retries=retries,
            respect_robots=respect_robots,
            auto_calibrate=not no_calibrate,
            verify_tls=not insecure,
        )
    except ValueError as exc:
        err.print(f"[bold red]error:[/] {exc}")
        raise typer.Exit(EXIT_ERROR) from exc

    if not quiet and not no_banner:
        label = str(wordlist_path) if wordlist else f"{wordlist_path.name} (bundled)"
        print_banner(out, config, label)

    reporter = RichReporter(out, err, quiet=quiet, verbose=verbose)
    scanner = Scanner(config, reporter)
    with reporter:
        try:
            asyncio.run(scanner.run())
        except KeyboardInterrupt:
            scanner.stats.interrupted = True
        except ScanError as exc:
            reporter.stop()
            err.print(f"[bold red]error:[/] {exc}")
            raise typer.Exit(EXIT_ERROR) from exc

    if scanner.stats.interrupted:
        err.print("[bold yellow]Interrupted - showing partial results.[/]")
    if not quiet:
        render_summary(out, scanner.results, scanner.stats)

    if output is not None:
        meta = {
            "target": config.base_url,
            "interrupted": scanner.stats.interrupted,
            "requests": scanner.stats.requests,
            "errors": scanner.stats.errors,
        }
        used = write_results(scanner.results, output, fmt.value if fmt else None, meta)
        err.print(f"[green]Saved {len(scanner.results)} result(s) to {output} ({used}).[/]")

    if scanner.stats.interrupted:
        raise typer.Exit(EXIT_ERROR)
    raise typer.Exit(EXIT_FOUND if scanner.results else EXIT_NOTHING_FOUND)


def run() -> None:
    """Console-script entry point."""
    app()
