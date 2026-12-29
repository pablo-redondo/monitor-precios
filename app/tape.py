"""La tira de cada producto: su histórico en una línea de tiempo con las rebajas pegadas.

Las pegatinas que llevan meses en un escaparate pierden el rojo con el sol. Aquí pasa lo
mismo: cuanto más tiempo lleva una rebaja, más descolorida se pinta.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from math import exp, log1p

from app.analytics import Point

SPAN_DAYS = 365
SECONDS_PER_DAY = 86400
# Marcas del eje: días y cómo se leen.
TICKS = [(180, "6 meses"), (90, "3 meses"), (30, "1 mes"), (7, "1 semana")]


def position(days_ago: float) -> float:
    """Sitio en la tira, de 0 (hace un año) a 100 (hoy).

    La escala es logarítmica: la última semana ocupa más que un mes de hace medio año,
    así que una rebaja de ayer se ve sin perder de vista las de hace meses.
    """
    share = log1p(min(max(days_ago, 0), SPAN_DAYS)) / log1p(SPAN_DAYS)
    return round(100 * (1 - share), 2)


def fade(days: float) -> int:
    """Cuánto se ha decolorado una pegatina, en %. A los dos meses ya casi no queda rojo."""
    return round(100 * (1 - exp(-max(days, 0) / 40)))


def ink(faded: int) -> str:
    return f"color-mix(in oklab, var(--fresh), var(--faded) {faded}%)"


@dataclass(frozen=True)
class Band:
    """Una rebaja: de dónde a dónde va y cómo cambia de color por el camino."""

    left: float
    width: float
    gradient: str


@dataclass(frozen=True)
class Tape:
    bands: list[Band]
    path: str  # línea escalonada del precio, bajo las rebajas, en un lienzo de 100 x 100
    start: float  # desde dónde hay datos


def make_band(start: float, end: float) -> Band:
    """`start` y `end` son días atrás; el color depende de los días que lleva pegada."""
    stops = []
    for step in range(6):
        share = step / 5
        days_ago = exp(log1p(start) * (1 - share) + log1p(end) * share) - 1
        stops.append(f"{ink(fade(start - days_ago))} {share:.0%}")
    left = position(start)
    return Band(left, round(position(end) - left, 2), f"linear-gradient(90deg, {', '.join(stops)})")


def make_tape(points: Sequence[Point], today: datetime) -> Tape:
    ages = [(today - p.checked_at).total_seconds() / SECONDS_PER_DAY for p in points]
    prices = [p.cents for p in points]
    low, high = min(prices), max(prices)

    bands: list[Band] = []
    path = ""
    since: float | None = None  # cuándo se puso la pegatina actual
    for i, point in enumerate(points):
        y = 90.0 if low == high else round(80 + 18 * (high - point.cents) / (high - low), 1)
        path += f"H{position(ages[i])}V{y}" if path else f"M{position(ages[i])} {y}"
        on_sale = point.list_cents is not None and point.list_cents > point.cents
        # Otro precio es otra pegatina, y las pegatinas nuevas son rojas.
        if since is not None and (not on_sale or point.cents != points[i - 1].cents):
            bands.append(make_band(since, ages[i]))
            since = None
        if on_sale and since is None:
            since = ages[i]
    if since is not None:
        bands.append(make_band(since, 0))
    return Tape(bands, path + "H100", position(ages[0]))
