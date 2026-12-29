"""Crea la cuenta de prueba con un histórico SIMULADO.

python -m app.seed           # la crea si no existe
python -m app.seed --reset   # además, deja sus productos como al principio
"""

import argparse
import random
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import PricePoint, Product, User, now
from app.security import password_hash
from app.stores import DEMO_PRODUCTS

EMAIL = "demo@example.com"
PASSWORD = "demo1234"
DAYS = 30


def demo_products() -> list[Product]:
    products = []
    for key, (name, base) in DEMO_PRODUCTS.items():
        price, points = base, []
        for day in range(DAYS, -1, -1):
            # El precio se mueve poco cada día, entre el 70 % y el 110 % del original.
            price = round(price * random.uniform(0.95, 1.05))
            price = min(max(price, round(base * 0.7)), round(base * 1.1))
            points.append(PricePoint(cents=price, checked_at=now() - timedelta(days=day)))
        target = round(base * 0.85)
        products.append(
            Product(
                url=f"https://demo.local/{key}",
                name=name,
                currency="EUR",
                current_cents=price,
                target_cents=target,
                alerted=price <= target,
                prices=points,
            )
        )
    return products


def seed(db: Session, reset: bool = False) -> str:
    user = db.scalar(select(User).where(User.email == EMAIL))
    if user and not reset:
        return "La cuenta de prueba ya existe"
    if user is None:
        user = User(email=EMAIL, password_hash=password_hash.hash(PASSWORD))
        db.add(user)
    # Primero se borran los antiguos: la misma URL no puede estar dos veces.
    user.products.clear()
    db.flush()
    user.products.extend(demo_products())
    db.commit()
    return f"Listo. Entra con {EMAIL} / {PASSWORD}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Crea la cuenta de prueba")
    parser.add_argument("--reset", action="store_true", help="restaura sus productos")
    args = parser.parse_args()
    with SessionLocal() as db:
        print(seed(db, args.reset))


if __name__ == "__main__":
    main()
