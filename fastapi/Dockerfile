# syntax=docker/dockerfile:1
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache --no-python-downloads

COPY app/__init__.py app/
COPY app/ml app/ml
COPY --from=dataset master_clubs.parquet /data/master_clubs.parquet
RUN .venv/bin/python -m app.ml.train --dataset /data/master_clubs.parquet

FROM python:3.12-slim
WORKDIR /srv
ENV PATH="/srv/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN groupadd --system api && useradd --system --gid api --no-create-home api
COPY --from=build /srv/.venv .venv
COPY --from=build /srv/artifacts artifacts
COPY app app
COPY alembic alembic
COPY alembic.ini .
USER api
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
