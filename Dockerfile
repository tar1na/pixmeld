FROM python:3.11-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.11.14 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PIXMELD_DATA=/data PATH="/opt/pixmeld/.venv/bin:$PATH"
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/pixmeld
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --extra ai --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --extra ai --no-dev --no-editable && python scripts/inventory.py > dependency-inventory.json && useradd --uid 10001 --create-home pixmeld && mkdir /data && chown pixmeld:pixmeld /data
ARG PIXMELD_REVISION
ENV PIXMELD_REVISION=${PIXMELD_REVISION}
LABEL org.opencontainers.image.source="https://github.com/tar1na/pixmeld" org.opencontainers.image.revision="${PIXMELD_REVISION}"
USER pixmeld
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=4s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready',timeout=3)"
CMD ["pixmeld","serve","--host","0.0.0.0"]
