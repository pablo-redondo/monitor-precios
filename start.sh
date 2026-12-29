#!/bin/sh
# Arranque del contenedor: migraciones pendientes, cuenta de prueba (solo en la demo) y web.
set -e
alembic upgrade head
if [ "$DEMO_MODE" = "true" ]; then
    python -m app.seed --reset
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers
