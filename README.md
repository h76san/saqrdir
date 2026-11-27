<div align="center">

# 🦅 SaqrDir

**Fast, polite, async directory & file brute-forcer for authorized content discovery.**

[![CI](https://github.com/h76san/saqrdir/actions/workflows/ci.yml/badge.svg)](https://github.com/h76san/saqrdir/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230.svg)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-strict-2a6db2.svg)](https://mypy-lang.org/)

</div>

> [!WARNING]
> **Responsible use only.** SaqrDir sends many HTTP requests to the target. Only run it against
> systems **you own** or have **explicit, written authorization** to test. Unauthorized scanning
> may be illegal where you live (e.g. the US CFAA, the UK Computer Misuse Act and similar laws)
> and can disrupt services. See [Legal / Disclaimer](#%EF%B8%8F-legal--disclaimer).

SaqrDir (*saqr* صقر = falcon) takes a base URL and a wordlist, requests `BASE_URL/<word>` for
every entry, and reports the paths that exist based on status code and response size. It is
similar in spirit to Gobuster, ffuf and dirb. It is built on `asyncio` + `httpx` and is
**polite by default**: rate limiting is on unless you turn it off.

## ✨ Features

- ⚡ **Async engine**: `httpx` + `asyncio` with a bounded worker pool (default 50 workers).
- 📜 **Streaming wordlists**: read line by line, so multi-GB lists use almost no memory. Blank lines and `#` comments are skipped.
- 🧩 **Extensions**: `-x php,html,bak` tries the bare word *and* every extension.
- 🎯 **Smart filtering**: by status (with ranges: `-s 200-299,403`), by size (`--filter-size`) and by word count (`--filter-words`).
- 🪤 **Wildcard / soft-404 auto-calibration**: detects servers that answer `200` for everything, warns you, and hides matching responses, even when the error page echoes the requested path.
- 🌲 **Recursion**: `--recursive --depth N` re-scans discovered directories, with each directory calibrated on its own.
- 🔀 **Redirects**: off by default. The redirect target is always shown; `-L` follows redirects.
- 🧾 **Headers, cookies, User-Agent, `GET`/`HEAD`**, and **proxy support** for Burp/ZAP.
- 🐢 **Politeness built in**: `--rate` (default 30 req/s), `--delay`, timeouts, retries, and `--respect-robots`.
- 📊 **Output**: a live `rich` progress bar (done/total, req/s, ETA), colour-coded findings, a final summary table, and **JSON / CSV / TXT** export.
- 🧰 **Script-friendly**: `--quiet` prints URLs only, and the exit codes tell you whether anything was found.
- 🛑 **Clean Ctrl+C**: workers stop, and partial results are printed and saved.

## 📦 Installation

```bash
# From source (recommended until the first PyPI release)
git clone https://github.com/h76san/saqrdir.git
cd saqrdir
pip install .

# Or with pipx, to keep it isolated
pipx install git+https://github.com/h76san/saqrdir.git
```

Requires **Python 3.10+**.

### Docker

```bash
docker build -t saqrdir .
docker run --rm saqrdir -u https://example.com -w /usr/share/saqrdir/common.txt
# Use your own wordlists:
docker run --rm -v "$PWD/lists:/lists:ro" saqrdir -u https://example.com -w /lists/big.txt
```

## 🚀 Usage

```bash
# Basic scan (uses the bundled wordlists/common.txt if -w is omitted)
saqrdir -u https://example.com -w wordlist.txt

# Try extensions with more workers
saqrdir -u https://example.com -w common.txt -x php,bak,old -t 100

# Recursive scan, two levels deep, at a gentle 20 req/s
saqrdir -u https://example.com -w big.txt --recursive --depth 2 --rate 20

# Route through Burp/ZAP with a session cookie
saqrdir -u https://example.com -w list.txt --proxy http://127.0.0.1:8080 -H "Cookie: session=abc"

# Pipe-friendly: only URLs on stdout, full results saved as JSON
saqrdir -u https://example.com -w list.txt -o out.json --format json --quiet

# Show everything except 404, and hide one noisy response size
saqrdir -u https://example.com -w list.txt -b 404 --filter-size 1234

# Fast existence check with HEAD
saqrdir -u https://example.com -w list.txt -m HEAD
```

### Demo

```text
╭──────────── SaqrDir v0.1.0 ────────────╮
│ Target      http://127.0.0.1:8000/      │
│ Wordlist    common.txt (bundled)        │
│ Method      GET                         │
│ Threads     50                          │
│ Rate        30/s                        │
│ Extensions  php, bak                    │
│ Recursion   depth 2                     │
╰──────── authorized testing only ────────╯
=> http://127.0.0.1:8000/  (depth 0)
301          0B  /admin  -> http://127.0.0.1:8000/admin/
200         18B  /login.php
200         15B  /backup.bak
=> http://127.0.0.1:8000/admin/  (depth 1)
200         19B  /admin/config.php
⠸ Scanning ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ 2694/2694 30 req/s 0:01:29 ETA 0:00:00
```

<!-- Replace with an asciinema recording or GIF: ![demo](docs/demo.gif) -->

## 🏁 Flag reference

| Flag | Default | Description |
|------|---------|-------------|
| `-u, --url` | *required* | Target base URL (`http://` or `https://`). |
| `-w, --wordlist` | bundled `common.txt` | Wordlist file, streamed line by line. |
| `-x, --extensions` | none | Comma-separated extensions, e.g. `php,html,bak`. Repeatable. |
| `-t, --threads` | `50` | Concurrent workers (1–1000). |
| `-s, --include-status` | `200,204,301,302,307,401,403` | Status codes to show. Ranges allowed: `200-299`. |
| `-b, --exclude-status` | none | Status codes to hide. Used alone, it means "show everything except these". |
| `--filter-size` | none | Hide responses with these byte sizes, e.g. `0,1234`. |
| `--filter-words` | none | Hide responses with these word counts. |
| `-r, --recursive` | off | Re-scan discovered directories. |
| `-d, --depth` | `2` | Maximum recursion depth. |
| `-L, --follow-redirects` | off | Follow redirects (the final URL is shown as the redirect). |
| `-H, --header` | none | Extra header `"Name: value"`. Repeatable. |
| `-c, --cookie` | none | Cookies `"a=1; b=2"`. Repeatable. |
| `-a, --user-agent` | `SaqrDir/<version>` | User-Agent header. |
| `-m, --method` | `GET` | `GET` or `HEAD` (faster, no body). |
| `-p, --proxy` | none | Proxy URL, e.g. `http://127.0.0.1:8080`. |
| `--rate` | `30` | Max requests per second (`0` = unlimited). |
| `--delay` | `0` | Minimum seconds between requests (the stricter of `--rate`/`--delay` wins). |
| `--timeout` | `10` | Per-request timeout in seconds. |
| `--retries` | `2` | Retries on connection errors and timeouts. |
| `--respect-robots` | off | Skip paths disallowed by `robots.txt`. |
| `--no-calibrate` | off | Disable wildcard / soft-404 detection. |
| `-k, --insecure` | off | Don't verify TLS certificates (self-signed lab targets). |
| `-o, --output` | none | Save results to a file. |
| `-f, --format` | from extension | `json`, `csv` or `txt`. |
| `-q, --quiet` | off | Print only found URLs, one per line. |
| `-v, --verbose` | off | Also print failed requests. |
| `--no-banner` | off | Hide the start-up banner. |
| `-V, --version` | | Print the version and exit. |

### Exit codes

| Code | Meaning |
|------|---------|
| `0` | At least one path was found. |
| `1` | The scan finished but nothing was found. |
| `2` | Error (bad arguments, unreachable target) or interrupted with Ctrl+C. |

```bash
saqrdir -u https://staging.example.com -w list.txt -q > found.txt && echo "found something"
```

## 🪤 How wildcard detection works

Some servers answer **every** path with `200 OK` and a "not found" page (a *soft 404*), or
redirect every unknown path to `/login`. A naive brute-forcer then reports thousands of false
positives. Before scanning each directory, SaqrDir does the following:

1. Requests **random paths that cannot exist**, with lengths 12, 24 and 36 characters. If you
   pass `-x`, it also requests random `name.ext` paths for up to three extensions.
2. Ignores probes that return `404` or a status you aren't showing anyway.
3. Builds a **baseline** for each remaining group of junk responses (same status):
   - it **fits a line** `size = a + b × len(url)`. Many error pages echo the requested path,
     so their size grows with the URL. Probes of different lengths reveal this. SaqrDir then
     predicts the junk size for any candidate URL, so small real pages are *not* hidden by a
     blunt size window;
   - it records the **word and line counts** of the junk responses;
   - it records a **shared redirect target**, if every probe redirected to the same place.
4. Prints a warning such as
   `Wildcard response detected under https://x/ (status 200, 57-81 bytes, reflects the path)`
   and hides every response that matches the baseline.

Use `--no-calibrate` to turn this off. Use `--filter-size` / `--filter-words` for manual control.

## 🏎️ Performance tips

- **Stay polite first.** The default `--rate 30` is deliberate. Raise it only on targets you're
  authorized to stress, e.g. your own staging server: `--rate 0 -t 200`.
- `-t` (workers) and `--rate` work together. With rate limiting on, more workers mostly help hide
  latency. Throughput is capped by `--rate`.
- **Use `-m HEAD`** when you only care whether something exists. No bodies are downloaded.
  Some servers handle HEAD differently, so spot-check with GET.
- **Keep wordlists focused.** A targeted 5k list with the right `-x` beats a 1M generic list.
- Each extension multiplies the request count: 10k words × `-x php,html,bak` = 40k requests.
- Recursion multiplies the work again. Start with `--depth 1`.
- Lower `--timeout` and `--retries` on fast LAN targets. Raise them on slow or flaky ones.

## 🧪 Development

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check src tests && ruff format --check src tests
mypy
pytest                # uses respx + a local 127.0.0.1 server; no external network calls
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

### Project layout

```
src/saqrdir/
├── cli.py          # typer CLI, disclaimer, exit codes
├── config.py       # ScanConfig + validation
├── engine.py       # async worker pool, recursion, Ctrl+C handling
├── http_client.py  # httpx client, retries, proxy, headers
├── ratelimit.py    # shared request pacing
├── filters.py      # status/size/word filters + wildcard calibration
├── wordlist.py     # streaming reader + extension expansion
├── robots.py       # --respect-robots
├── output.py       # JSON / CSV / TXT export
├── ui.py           # rich progress, colours, summary table
└── models.py       # Result dataclass
```

## ⚖️ Legal / Disclaimer

**SaqrDir is intended for lawful security testing, research and education only.**

- Use it **only** against systems you **own**, or for which you hold **explicit, written
  permission** from the owner (for example a signed penetration-testing agreement or a bug-bounty
  programme whose scope includes the target *and* allows automated scanning).
- Unauthorized scanning or access attempts may break computer-misuse laws in your country and
  others. These include the U.S. Computer Fraud and Abuse Act, the UK Computer Misuse Act 1990,
  the EU directive on attacks against information systems, and local cybercrime laws.
- Even with permission, respect the agreed scope, testing windows and rate limits. Keep
  `--rate` modest and consider `--respect-robots` on shared infrastructure.
- The software is provided **"as is", without warranty of any kind** (see [LICENSE](LICENSE)).
  The authors and contributors are **not responsible** for any misuse or damage. **You alone are
  responsible** for making sure your use is legal and authorized.

SaqrDir shows a short legal notice on first run and in `--help`.

## 📄 License

[MIT](LICENSE) © SaqrDir contributors
