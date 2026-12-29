#!/bin/sh
# Arranque del contenedor: migraciones pendientes, cuenta de prueba (solo en la demo) y web.
set -e
alembic upgrade head
if [ "$DEMO_MODE" = "true" ]; then
    # Que falle una tienda no debe impedir que arranque la web.
    python -m app.seed --reset || echo "No se pudo preparar la cuenta de prueba"
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers
