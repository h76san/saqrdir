"""Terminal presentation with :mod:`rich`: banner, live progress, found lines, summary."""

from __future__ import annotations

from collections.abc import Sequence
from types import TracebackType

from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    ProgressColumn,
    SpinnerColumn,
    Task,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

from saqrdir import __version__
from saqrdir.config import ScanConfig
from saqrdir.engine import ScanStats
from saqrdir.models import Result


def safe(value: str) -> str:
    """Neutralise control characters (e.g. ANSI escapes from a hostile ``Location`` header)."""
    if value.isprintable():
        return value
    return "".join(ch if ch.isprintable() else ch.encode("unicode_escape").decode() for ch in value)


def status_style(status: int) -> str:
    if 200 <= status < 300:
        return "bold green"
    if 300 <= status < 400:
        return "cyan"
    if status in (401, 403):
        return "yellow"
    if status >= 500:
        return "bold red"
    return "magenta"


def result_line(result: Result) -> Text:
    """One coloured line for a discovered path."""
    line = Text()
    line.append(f"{result.status:<4}", style=status_style(result.status))
    line.append(f"{result.length:>10}B  ", style="dim")
    line.append(safe(result.path or result.url))
    if result.redirect:
        line.append("  -> ", style="dim")
        line.append(safe(result.redirect), style="cyan")
    return line


class RateColumn(ProgressColumn):
    """Requests per second, from rich's own speed estimate."""

    def render(self, task: Task) -> Text:
        speed = task.speed
        label = f"{speed:,.0f} req/s" if speed else "-- req/s"
        return Text(label, style="progress.data.speed")


def print_banner(console: Console, config: ScanConfig, wordlist_label: str) -> None:
    rows = Table.grid(padding=(0, 2))
    rows.add_column(style="bold")
    rows.add_column()
    rows.add_row("Target", Text(config.base_url))
    rows.add_row("Wordlist", Text(wordlist_label))
    rows.add_row("Method", config.method)
    rows.add_row("Threads", str(config.threads))
    rate = f"{config.rate:g}/s" if config.rate else "unlimited"
    rows.add_row("Rate", rate + (f" (delay {config.delay:g}s)" if config.delay else ""))
    if config.extensions:
        rows.add_row("Extensions", ", ".join(config.extensions))
    if config.recursive:
        rows.add_row("Recursion", f"depth {config.depth}")
    if config.proxy:
        rows.add_row("Proxy", Text(config.proxy))
    console.print(
        Panel(
            rows,
            title=f"[bold]SaqrDir[/] v{__version__}",
            subtitle="[dim]authorized testing only[/]",
            border_style="blue",
            expand=False,
        )
    )


class RichReporter:
    """Engine reporter that draws a progress bar and prints findings live.

    In ``quiet`` mode only the URLs of found paths are written to stdout,
    one per line, so the output can be piped into other tools.
    """

    def __init__(
        self,
        console: Console,
        err_console: Console | None = None,
        *,
        quiet: bool = False,
        verbose: bool = False,
        show_progress: bool | None = None,
    ) -> None:
        self.console = console
        self.err = err_console or Console(stderr=True)
        self.quiet = quiet
        self.verbose = verbose
        enabled = (not quiet and console.is_terminal) if show_progress is None else show_progress
        self._progress: Progress | None = None
        if enabled:
            self._progress = Progress(
                SpinnerColumn(),
                TextColumn("[bold blue]{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                RateColumn(),
                TimeElapsedColumn(),
                TextColumn("ETA"),
                TimeRemainingColumn(),
                console=console,
                transient=True,
            )
        self._task: TaskID | None = None
        self._total = 0

    def __enter__(self) -> RichReporter:
        if self._progress is not None:
            self._progress.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.stop()

    def stop(self) -> None:
        if self._progress is not None:
            self._progress.stop()

    def _info(self, renderable: Text) -> None:
        """Human-oriented message: above the progress bar, or on stderr."""
        if self._progress is not None:
            self._progress.console.print(renderable)
        else:
            self.err.print(renderable)

    # -- Reporter protocol -------------------------------------------------
    def on_start(self, target: str, total: int) -> None:
        self._total = total
        if self._progress is not None:
            self._task = self._progress.add_task("Scanning", total=total)

    def add_total(self, amount: int) -> None:
        self._total += amount
        if self._progress is not None and self._task is not None:
            self._progress.update(self._task, total=self._total)

    def advance(self, amount: int = 1) -> None:
        if self._progress is not None and self._task is not None:
            self._progress.advance(self._task, amount)

    def on_directory(self, url: str, depth: int) -> None:
        if self.quiet:
            return
        self._info(
            Text.assemble(("=> ", "bold blue"), (safe(url), "bold"), (f"  (depth {depth})", "dim"))
        )

    def on_found(self, result: Result) -> None:
        if self.quiet:
            self.console.print(safe(result.url), markup=False, highlight=False, soft_wrap=True)
        elif self._progress is not None:
            self._progress.console.print(result_line(result))
        else:
            self.console.print(result_line(result))

    def on_warning(self, message: str) -> None:
        self._info(Text.assemble(("[!] ", "bold yellow"), (safe(message), "yellow")))

    def on_error(self, url: str, reason: str) -> None:
        if self.verbose:
            self._info(
                Text.assemble(("[x] ", "red"), (safe(url), "dim"), (f"  {safe(reason)}", "red"))
            )


def render_summary(console: Console, results: Sequence[Result], stats: ScanStats) -> None:
    """Print the final table of discovered paths plus scan statistics."""
    if results:
        table = Table(title=f"Discovered paths ({len(results)})", header_style="bold")
        table.add_column("Path", overflow="fold")
        table.add_column("Status", justify="right")
        table.add_column("Size", justify="right")
        table.add_column("Redirect", overflow="fold")
        for r in sorted(results, key=lambda item: (item.url, item.status)):
            table.add_row(
                Text(safe(r.path or r.url)),
                Text(str(r.status), style=status_style(r.status)),
                str(r.length),
                Text(safe(r.redirect or ""), style="cyan"),
            )
        console.print(table)
    else:
        console.print("[yellow]No paths found.[/]")
    parts = [
        f"{stats.requests} requests",
        f"{stats.errors} errors",
        f"{stats.filtered} filtered",
    ]
    if stats.skipped_robots:
        parts.append(f"{stats.skipped_robots} skipped (robots.txt)")
    parts += [f"{stats.directories} dirs", f"{stats.duration:.1f}s", f"{stats.rate:.1f} req/s"]
    console.print("[dim]" + " | ".join(parts) + "[/]")
