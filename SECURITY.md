# Security Policy

## Responsible use

SaqrDir is a content-discovery tool for **authorized** security testing. Only use it against
systems you own or have explicit, written permission to test. Unauthorized scanning may be
illegal. The maintainers do not provide help with testing targets you are not authorized to test.

If you believe SaqrDir is being used against your systems without permission, contact the party
running the scan or your hosting provider. The SaqrDir project does not operate any scanning
infrastructure and cannot see who uses the tool. The default User-Agent is `SaqrDir/<version>`,
which makes scans easy to spot in logs.

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.1.x   | ✅        |

## Reporting a vulnerability in SaqrDir

Please **do not open a public issue** for security problems in SaqrDir itself. Examples:

- unsafe handling of server responses (e.g. terminal escape-sequence injection),
- writing files outside the requested output path,
- leaking headers, cookies or proxy credentials,
- dependency vulnerabilities that affect SaqrDir.

Instead, report them privately through
[GitHub Security Advisories](https://github.com/h76san/saqrdir/security/advisories/new).
Please include:

1. a description of the issue and its impact,
2. steps to reproduce (against a local test server, never a third-party site),
3. the affected version (`saqrdir --version`) and your environment.

We aim to acknowledge reports within **5 business days** and to ship a fix or mitigation within
**30 days** for confirmed issues. We are happy to credit reporters in the changelog unless you
prefer to stay anonymous.

## Hardening notes for users

- Results files can contain sensitive paths. Store them carefully and don't commit them.
- Values passed with `-H` / `-c` (tokens, cookies) can show up in your shell history. Consider
  environment variables, e.g. `-H "Authorization: Bearer $TOKEN"`.
- `-k/--insecure` disables TLS verification. Use it only for lab targets you control.
