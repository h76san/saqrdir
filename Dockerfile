# syntax=docker/dockerfile:1
# Build:  docker build -t saqrdir .
# Run:    docker run --rm saqrdir -u https://example.com -w /usr/share/saqrdir/common.txt
# Custom wordlist: docker run --rm -v "$PWD/lists:/lists:ro" saqrdir -u https://example.com -w /lists/big.txt

FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE CHANGELOG.md SECURITY.md ./
COPY src ./src
COPY wordlists ./wordlists
RUN pip install --no-cache-dir build && python -m build --wheel --outdir /dist

FROM python:3.12-slim
LABEL org.opencontainers.image.title="SaqrDir" \
      org.opencontainers.image.description="Fast, polite, async directory and file brute-forcer (authorized testing only)" \
      org.opencontainers.image.licenses="MIT"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SAQRDIR_HOME=/home/saqr/.saqrdir
COPY --from=build /dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm /tmp/*.whl \
    && useradd --create-home --uid 10001 saqr
COPY wordlists /usr/share/saqrdir
USER saqr
WORKDIR /home/saqr
ENTRYPOINT ["saqrdir"]
CMD ["--help"]
