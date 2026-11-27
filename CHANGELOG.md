# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-11-28

### Added
- Async scan engine (`httpx` + `asyncio`) with a bounded worker pool (`-t`, default 50).
- Streaming wordlist reader (skips blank lines and `#` comments) and extension expansion (`-x`).
- Status filtering with ranges (`-s` / `-b`), `--filter-size`, `--filter-words`.
- Wildcard / soft-404 auto-calibration per directory, including path-reflecting error pages
  and redirect-everything servers (`--no-calibrate` to disable).
- Recursive scanning (`--recursive --depth N`).
- Optional redirect following (`-L`). Redirect targets are always shown.
- Custom headers, cookies, User-Agent, `GET`/`HEAD`, proxy support, `--insecure`.
- Rate limiting (`--rate`, default 30 req/s) and `--delay`, timeouts and retries.
- `--respect-robots` to skip paths disallowed by robots.txt.
- First-run legal notice, also shown in `--help`.
- Live `rich` progress bar, colour-coded findings, summary table, clean Ctrl+C with partial results.
- JSON / CSV / TXT export (`-o`, `-f`) and pipe-friendly `--quiet` mode.
- Exit codes: `0` found, `1` nothing found, `2` error/interrupted.
- Bundled `wordlists/common.txt`, Dockerfile, GitHub Actions CI.

[Unreleased]: https://github.com/h76san/saqrdir/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/h76san/saqrdir/releases/tag/v0.1.0
