# Builds the React frontend (frontend/dist) separately so the final image
# never needs Node installed — only the static build output is copied in.
FROM node:24-slim AS frontend-build

WORKDIR /frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ .
RUN npm run build

FROM python:3.15-slim AS base

# MALLOC_ARENA_MAX: glibc otherwise gives each thread its own memory arena and
# rarely returns it to the system; Railway bills the RAM held, not the RAM used.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2

WORKDIR /app

# requirements.txt is the human-edited source (version ranges) pip-compile
# reads; requirements.lock.txt is what actually gets installed — every
# version pinned exactly, regenerated with `pip-compile requirements.txt
# -o requirements.lock.txt` whenever requirements.txt changes, so a given
# build is reproducible/auditable instead of resolving afresh each time
# (security audit 2026-08-20, L3). No `--generate-hashes`/`--require-hashes`
# here: this file is generated on a Python 3.14 host, this image runs
# 3.13 — a hash pins the exact wheel file, which can differ by
# interpreter/ABI, so enforcing hashes here could break a build over a
# wheel mismatch that isn't actually a supply-chain problem.
COPY requirements.txt requirements.lock.txt ./
RUN pip install --no-cache-dir -r requirements.lock.txt

# `pg_dump` for the nightly backup (scripts/respaldar_base.py). Installed in the
# shared image because every Railway service builds from this Dockerfile.
# pg_dump refuses to dump a server NEWER than itself, and Railway's Postgres is
# 18 while Debian's own package is 17 — so the client comes from the official
# PostgreSQL apt repository (PGDG). Keep this number equal to the server's major
# version (check `SHOW server_version;`) and bump both together.
ARG PG_CLIENT_MAJOR=18
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
        https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends "postgresql-client-${PG_CLIENT_MAJOR}" \
    && apt-get purge -y curl \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

COPY . .
COPY --from=frontend-build /frontend/dist ./frontend/dist

# Migrates the database, then starts the API/UI (`app/api/main.py` serves
# the React build from `frontend/dist/`, copied in above). Shell form (not
# exec-form JSON array) so $PORT — which Railway injects at runtime, and
# which varies per deploy — actually gets expanded; it defaults to 8000 for
# local `docker compose up`, where nothing sets $PORT. `python -m` for
# both, not the bare `alembic`/`uvicorn` console scripts: whether they
# land on PATH depends on how pip installs them, `python -m` never does.
# Non-root (security audit 2026-11-05). A mounted media volume must be
# writable by uid 10001 — on Railway set RAILWAY_RUN_UID=0 if the volume
# mounts as root-owned.
RUN useradd --system --create-home --uid 10001 app \
    && mkdir -p /app/database /app/logs \
    && chown -R app:app /app/database /app/logs
USER app

# --proxy-headers/--forwarded-allow-ips: Railway's proxy sits in front, so
# without them request.client.host is the proxy and per-IP rate limits
# would be meaningless.
CMD ["sh", "-c", "python -m alembic upgrade head && python -m uvicorn app.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
