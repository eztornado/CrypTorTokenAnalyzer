# syntax=docker/dockerfile:1

# --- web-dist: build the React SPA -------------------------------------------
FROM node:20-alpine AS web-dist
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# --- build stage: install the package (postgres driver + web) into a venv ----
FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install ".[postgres,web]"

# --- runtime stage -----------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    # Health probes for the container platform (0 would disable them).
    CTA_HEALTH_PORT=8000 \
    TZ=UTC

# Non-root runtime; only /app/data is writable (SQLite fallback / local files).
RUN groupadd --system --gid 10001 cta \
    && useradd --system --uid 10001 --gid cta --home-dir /app --shell /usr/sbin/nologin cta \
    && mkdir -p /app/data \
    && chown -R cta:cta /app/data

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
# Scoring calibration ships with the image and stays overridable:
# mount a file/dir on /app/config to tune weights without rebuilding.
COPY config ./config
# Built dashboard SPA (served by the `web` compose service).
COPY --from=web-dist /web/dist ./web/dist
COPY --chmod=0755 docker/entrypoint.sh /usr/local/bin/cta-entrypoint

USER cta
EXPOSE 8000 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=5 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/ready', timeout=4)"]

ENTRYPOINT ["cta-entrypoint"]
# Production default: the scheduler daemon. The compose `web` service overrides
# this with `python -m cta.web` (dashboard on 8080).
CMD ["cta", "daemon"]
