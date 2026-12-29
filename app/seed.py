"""Prepara la cuenta de prueba con un histórico SIMULADO.

python -m app.seed           # la crea si no existe
python -m app.seed --reset   # además, la deja como al principio
"""

import argparse
from datetime import timedelta

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.analytics import analyze, percentile
from app.db import SessionLocal
from app.demo_store import DEMO_PRODUCTS, HOST, history
from app.models import AlertRule, Listing, PricePoint, User, Watch, now
from app.rules import RULES
from app.security import password_hash
from app.services import check_interval, evaluate_rules

EMAIL = "demo@example.com"
PASSWORD = "demo1234"
DAYS = 200
REPLAY_DAYS = 45  # días que se repasan para generar los avisos


def seed(db: Session, reset: bool = False) -> str:
    user = db.scalar(select(User).where(User.email == EMAIL))
    if user and not reset:
        return "La cuenta de prueba ya existe"
    if user is None:
        user = User(email=EMAIL, password_hash=password_hash.hash(PASSWORD))
        db.add(user)
    # La cuenta se conserva, así quien esté dentro no pierde la sesión.
    user.watches.clear()
    db.flush()

    today = now().date()
    for key, product in DEMO_PRODUCTS.items():
        points = [p for p in history(key, today, DAYS) if p.checked_at <= now()]
        last = points[-1]
        url = f"https://{HOST}/{key}"
        listing = db.scalar(select(Listing).where(Listing.url == url))
        if listing is None:
            listing = Listing(url=url, name=product.name, currency="EUR", current_cents=0)
            db.add(listing)
        listing.name = product.name
        listing.current_cents, listing.list_cents = last.cents, last.list_cents
        listing.last_checked_at, listing.last_error, listing.failures = now(), None, 0
        volatility = analyze(points, today).volatility
        listing.next_check_at = now() + check_interval(volatility)
        db.flush()

        db.execute(delete(PricePoint).where(PricePoint.listing_id == listing.id))
        rows = [
            {
                "listing_id": listing.id,
                "cents": p.cents,
                "list_cents": p.list_cents,
                "checked_at": p.checked_at,
            }
            for p in points
        ]
        db.execute(insert(PricePoint), rows)

        # Objetivos creíbles: un poco por encima de sus rebajas, o por debajo de lo habitual.
        recent = [p.cents for p in points[-90:]]
        cheap, usual = percentile(recent, 5), percentile(recent, 50)
        target = -(-cheap // 500) * 500 if cheap < usual * 0.93 else int(usual * 0.93) // 500 * 500
        watch = Watch(user=user, listing=listing, target_cents=target)
        watch.rules = [AlertRule(kind=kind) for kind in RULES]
        db.add(watch)
        db.flush()
        # Repasa los últimos días como si el worker hubiera estado funcionando.
        for end in range(len(points) - REPLAY_DAYS, len(points) + 1):
            when = points[end - 1].checked_at
            alert = evaluate_rules(db, watch, analyze(points[:end], when.date()), deliver=False)
            if alert:
                alert.created_at = when
                # Los antiguos aparecen ya leídos.
                alert.read_at = when if when < now() - timedelta(days=4) else None
    db.commit()
    return f"Listo. Entra con {EMAIL} / {PASSWORD}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepara la cuenta de prueba")
    parser.add_argument("--reset", action="store_true", help="la deja como al principio")
    args = parser.parse_args()
    with SessionLocal() as db:
        print(seed(db, args.reset))


if __name__ == "__main__":
    main()
