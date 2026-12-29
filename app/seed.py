"""Crea el usuario de prueba con un histórico SIMULADO: python -m app.seed"""

import random
from datetime import timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models import PricePoint, Product, User, now
from app.security import password_hash
from app.stores import DEMO_PRODUCTS

EMAIL = "demo@example.com"
PASSWORD = "demo1234"
DAYS = 30


def main() -> None:
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == EMAIL)):
            print("El usuario de prueba ya existe")
            return
        user = User(email=EMAIL, password_hash=password_hash.hash(PASSWORD))
        for key, (name, base) in DEMO_PRODUCTS.items():
            price, points = base, []
            for day in range(DAYS, -1, -1):
                # El precio se mueve poco cada día, entre el 70 % y el 110 % del original.
                price = round(price * random.uniform(0.95, 1.05))
                price = min(max(price, round(base * 0.7)), round(base * 1.1))
                points.append(PricePoint(cents=price, checked_at=now() - timedelta(days=day)))
            target = round(base * 0.85)
            user.products.append(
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
        db.add(user)
        db.commit()
    print(f"Listo. Entra con {EMAIL} / {PASSWORD}")


if __name__ == "__main__":
    main()
