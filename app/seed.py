"""Prepara la cuenta de prueba, que vigila productos reales de tiendas reales.

python -m app.seed           # la crea si no existe
python -m app.seed --reset   # además, deshace lo que hayan cambiado las visitas

Los precios y el histórico no se tocan: son los que se han ido leyendo de cada tienda.
"""

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog import CATALOG
from app.config import DEMO_EMAIL, DEMO_PASSWORD
from app.db import SessionLocal
from app.fetch import StoreError
from app.models import User
from app.rules import RULES
from app.security import password_hash
from app.services import add_watch, set_rules, sync_rules
from app.stores import normalize_url


def seed(db: Session, reset: bool = False) -> str:
    user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user and not reset:
        return "La cuenta de prueba ya existe"
    if user is None:
        user = User(email=DEMO_EMAIL, password_hash=password_hash.hash(DEMO_PASSWORD))
        db.add(user)
        db.commit()

    wanted = {normalize_url(s.url): s.target_cents for s in CATALOG if s.target_cents}
    for watch in list(user.watches):
        target = wanted.pop(watch.listing.url, None)
        if target is None:
            db.delete(watch)
            continue
        if watch.target_cents != target:
            watch.target_cents = target
            sync_rules(db, watch)
        set_rules(db, watch, set(RULES))
    db.commit()

    for url, target in wanted.items():
        try:
            add_watch(db, user, url, target)
        except StoreError as error:
            # Una tienda caída no debe impedir que arranque la web.
            print(f"Omitido {url}: {error}")
    return f"Listo. Entra con {DEMO_EMAIL} / {DEMO_PASSWORD}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepara la cuenta de prueba")
    parser.add_argument("--reset", action="store_true", help="deshace los cambios de las visitas")
    args = parser.parse_args()
    with SessionLocal() as db:
        print(seed(db, args.reset))


if __name__ == "__main__":
    main()
