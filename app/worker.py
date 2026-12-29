"""Proceso aparte que comprueba los precios pendientes y envía los avisos.

Puede haber varios a la vez: se reparten el trabajo (ver services.claim_due).

python -m app.worker          # se queda funcionando
python -m app.worker --once   # una sola pasada (útil con cron)
"""

import argparse
import logging
import time

from app.config import settings
from app.db import SessionLocal
from app.services import check_due, deliver_pending

log = logging.getLogger(__name__)


def run_once() -> None:
    with SessionLocal() as db:
        checked = check_due(db)
        sent = deliver_pending(db)
    log.info("Productos comprobados: %s. Avisos enviados: %s", checked, sent)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Comprueba los precios")
    parser.add_argument("--once", action="store_true", help="hace una pasada y termina")
    args = parser.parse_args()

    if args.once:
        run_once()
        return
    while True:
        try:
            run_once()
        except Exception:
            # Por ejemplo, la base de datos se está reiniciando: lo intentamos en la próxima.
            log.exception("La pasada ha fallado")
        time.sleep(settings.worker_interval_minutes * 60)


if __name__ == "__main__":
    main()
