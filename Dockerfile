# Imagen unificada (Frontend React + Backend FastAPI) para despliegue en Railway.
# Sirve panel y API bajo el mismo origen (cookies SameSite=Strict y SSE sin proxy extra).

FROM node:20-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS backend-builder

COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./

FROM python:3.12-slim AS runtime

RUN useradd --create-home --shell /usr/sbin/nologin saint
WORKDIR /app

COPY --from=backend-builder /app/.venv /app/.venv
COPY --from=backend-builder /app/app /app/app
COPY --from=backend-builder /app/migrations /app/migrations
COPY --from=backend-builder /app/alembic.ini /app/alembic.ini
COPY --from=frontend-builder /frontend/dist /app/static

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    STATIC_DIR="/app/static"

USER saint
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
