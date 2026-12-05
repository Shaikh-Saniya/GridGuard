#!/bin/sh
set -eu

# Alembic owns the schema. Never rely on create_all() at startup.
alembic upgrade head

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
