"""Tienda inventada, para poder enseñar la aplicación sin depender de nadie.

El precio es una función del producto y del día: siempre da lo mismo para la misma fecha.
Así el histórico simulado y las consultas en vivo encajan entre sí. Cada producto tiene su
carácter: rebajas honestas, rebajas infladas, uno que no se mueve, otro que no para...
"""

import hashlib
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

HOST = "demo.local"
EPOCH = date(2026, 1, 1)


@dataclass(frozen=True)
class DemoProduct:
    name: str
    base: int  # céntimos
    cycle: int = 0  # días entre el comienzo de una rebaja y el de la siguiente
    phase: int = 0
    sale_days: int = 0
    sale: float = 0  # descuento que anuncia
    hike_days: int = 0
    hike: float = 0  # lo que sube el precio antes de rebajarlo
    wave: float = 0  # subida y bajada lenta a lo largo del año
    noise: float = 0.01
    step: int = 9  # cada cuántos días retoca el precio


DEMO_PRODUCTS = {
    "teclado": DemoProduct("Teclado mecánico", 8990, 38, 19, 6, 0.25),
    "auriculares": DemoProduct("Auriculares con cancelación", 12900, 34, 13, 5, 0.22, 11, 0.28),
    "monitor": DemoProduct("Monitor 27 pulgadas", 24900, wave=0.16, noise=0.015, step=5),
    "raton": DemoProduct("Ratón inalámbrico", 2990, noise=0.0),
    "cafetera": DemoProduct("Cafetera superautomática", 34900, 45, 0, 7, 0.3, 14, 0.15),
    "silla": DemoProduct("Silla de escritorio", 18900, noise=0.11, step=3),
    "mochila": DemoProduct("Mochila para portátil", 5990, 41, 30, 5, 0.3),
    "lampara": DemoProduct("Lámpara de escritorio", 3990, wave=-0.14, noise=0.01, step=7),
}


def _noise(key: str, slot: int) -> float:
    """Número entre -1 y 1 que depende solo del producto y del tramo de días."""
    digest = hashlib.sha256(f"{key}:{slot}".encode()).digest()
    return int.from_bytes(digest[:4]) / 0xFFFFFFFF * 2 - 1


def _shelf_price(cents: float) -> int:
    """Redondea como una tienda: 87,34 pasa a ser 86,99."""
    return max(round(cents / 100) * 100 - 1, 99)


def price_on(key: str, day: date) -> tuple[int, int | None]:
    """Devuelve (precio, precio tachado o None) de un producto en un día."""
    product = DEMO_PRODUCTS[key]
    n = (day - EPOCH).days
    price = product.base * (1 + product.noise * _noise(key, n // product.step))
    price *= 1 + product.wave * math.sin(2 * math.pi * n / 240)
    if not product.cycle:
        return _shelf_price(price), None

    position = (n + product.phase) % product.cycle
    if position < product.sale_days:
        before = _shelf_price(product.base * (1 + product.hike))
        return _shelf_price(before * (1 - product.sale)), before
    if position >= product.cycle - product.hike_days:
        return _shelf_price(product.base * (1 + product.hike)), None
    return _shelf_price(price), None


@dataclass(frozen=True)
class DemoPoint:
    cents: int
    list_cents: int | None
    checked_at: datetime


def history(key: str, until: date, days: int) -> list[DemoPoint]:
    """Un punto por día, a las 8:00 UTC, terminando en `until`."""
    points = []
    for ago in range(days, -1, -1):
        day = until - timedelta(days=ago)
        cents, before = price_on(key, day)
        points.append(
            DemoPoint(cents, before, datetime(day.year, day.month, day.day, 8, tzinfo=UTC))
        )
    return points


def last_sale_day(key: str, today: date) -> date:
    """El día más reciente en que ese producto estuvo rebajado."""
    day = today
    while price_on(key, day)[1] is None:
        day -= timedelta(days=1)
    return day
