"""Análisis del histórico: funciones puras, sin base de datos ni HTTP.

La pieza central es `check_sale`: compara la rebaja que anuncia la tienda con la que
hay de verdad. La Directiva Ómnibus (UE) 2019/2161 pide que el precio "antes" sea el más
bajo de los 30 días anteriores a la rebaja; usamos esa misma referencia.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import fmean, linear_regression, median, pstdev
from typing import Literal, Protocol

REFERENCE_DAYS = 30
STATS_DAYS = 90
MIN_DAYS = 7  # con menos historia no damos consejos
PERMANENT_DAYS = 60  # una "rebaja" más larga que esto ya es el precio normal


class Point(Protocol):
    @property
    def cents(self) -> int: ...
    @property
    def list_cents(self) -> int | None: ...
    @property
    def checked_at(self) -> datetime: ...


SaleKind = Literal["real", "exagerada", "inflada", "permanente", "sin_datos"]
AdviceKind = Literal["compra", "espera", "ojo", "normal", "sin_datos"]


@dataclass(frozen=True)
class Sale:
    kind: SaleKind
    claimed: float  # % que anuncia la tienda
    real: float  # % frente al mínimo de los 30 días anteriores
    reference_cents: int
    started_at: datetime
    days: int  # los que lleva con este mismo precio


@dataclass(frozen=True)
class Advice:
    kind: AdviceKind
    title: str
    text: str


@dataclass(frozen=True)
class Insight:
    current: int
    low: int
    high: int
    typical: int  # mediana
    days: int
    score: int  # 0-100: % de días en los que estuvo más caro que ahora
    trend: float  # % por semana
    volatility: float  # desviación típica / media, en %
    suggested_target: int
    is_record: bool
    sale: Sale | None
    next_drop: date | None
    advice: Advice


def discount(before: int, after: int) -> float:
    return (before - after) / before * 100


def daily_prices(points: Sequence[Point], today: date) -> list[int]:
    """Un precio por día. Los días sin consulta mantienen el anterior.

    Sin esto, un día con diez consultas pesaría diez veces más que uno con una sola.
    """
    if not points:
        return []
    last_of_day = {p.checked_at.date(): p.cents for p in points}
    day, result, price = points[0].checked_at.date(), [], points[0].cents
    while day <= max(today, points[-1].checked_at.date()):
        price = last_of_day.get(day, price)
        result.append(price)
        day += timedelta(days=1)
    return result


def check_sale(points: Sequence[Point]) -> Sale | None:
    """¿La rebaja actual es real? None si la tienda no anuncia ninguna."""
    if not points:
        return None
    current = points[-1]
    if current.list_cents is None or current.list_cents <= current.cents:
        return None

    start = len(points) - 1
    while start > 0 and points[start - 1].list_cents is not None:
        start -= 1
    started_at = points[start].checked_at
    claimed = discount(current.list_cents, current.cents)
    same = len(points) - 1
    while same > start and points[same - 1].cents == current.cents:
        same -= 1
    days = (current.checked_at - points[same].checked_at).days

    kind: SaleKind
    before = points[:start]
    if not before or started_at - before[0].checked_at < timedelta(days=MIN_DAYS):
        kind = "permanente" if days >= PERMANENT_DAYS else "sin_datos"
        return Sale(kind, claimed, 0.0, current.list_cents, started_at, days)

    window_start = started_at - timedelta(days=REFERENCE_DAYS)
    window = [p.cents for p in before if p.checked_at >= window_start]
    # El precio que ya estaba vigente al empezar la ventana también cuenta.
    window += [p.cents for p in before if p.checked_at < window_start][-1:]
    reference = min(window)
    real = discount(reference, current.cents)

    if days >= PERMANENT_DAYS:
        kind = "permanente"
    elif real <= 1:
        kind = "inflada"
    elif claimed - real <= 3:
        kind = "real"
    else:
        kind = "exagerada"
    return Sale(kind, claimed, real, reference, started_at, days)


def percentile(values: Sequence[int], percent: float) -> int:
    ordered = sorted(values)
    return ordered[round((len(ordered) - 1) * percent / 100)]


def predict_next_drop(daily: Sequence[int], today: date) -> date | None:
    """Si las bajadas fuertes se repiten con regularidad, estima la siguiente."""
    limit = median(daily) * 0.9
    starts = [i for i in range(1, len(daily)) if daily[i] <= limit < daily[i - 1]]
    gaps = [b - a for a, b in zip(starts, starts[1:], strict=False)]
    if len(gaps) < 2 or pstdev(gaps) > 0.2 * fmean(gaps):
        return None
    days_ago = len(daily) - 1 - starts[-1]
    expected = today + timedelta(days=round(fmean(gaps)) - days_ago)
    return expected if expected > today else None


def give_advice(score: int, trend: float, days: int, sale: Sale | None, record: bool) -> Advice:
    """Convierte los números en una recomendación. El orden de los casos importa."""
    if sale and sale.kind == "permanente":
        return Advice(
            "normal",
            "Ya es su precio normal",
            f"Lo anuncian con un {sale.claimed:.0f} % menos, pero lleva {sale.days} días así. "
            "No hay prisa.",
        )
    if days < MIN_DAYS:
        since = "hoy" if days == 1 else "ayer" if days == 2 else f"hace {days - 1} días"
        return Advice(
            "sin_datos",
            "Lo estamos conociendo",
            f"Lo vigilamos desde {since}. Con {MIN_DAYS} días de historia "
            "ya podremos decirte si es buen momento.",
        )
    if sale and sale.kind == "inflada":
        return Advice(
            "ojo",
            "No está más barato",
            f"Anuncian un {sale.claimed:.0f} %, pero en los 30 días anteriores "
            "ya costó esto o menos.",
        )
    if record:
        return Advice("compra", "Cómpralo", "Nunca lo hemos visto más barato.")
    if score >= 80:
        return Advice("compra", "Cómpralo", f"Estuvo más caro el {score} % de los días.")
    if trend <= -1.5:
        return Advice(
            "espera",
            "Espera un poco",
            f"Está bajando un {-trend:.1f} % por semana.".replace(".", ",", 1),
        )
    if score <= 30:
        return Advice(
            "espera", "Mejor espera", f"Solo el {score} % de los días estuvo más caro que hoy."
        )
    return Advice("normal", "Precio normal", "Ni ganga ni abuso: es lo que suele costar.")


def analyze(points: Sequence[Point], today: date) -> Insight:
    """Resume el histórico de un producto. Necesita al menos un punto."""
    daily = daily_prices(points, today)
    recent = daily[-STATS_DAYS:]
    current = points[-1].cents

    dearer = sum(p > current for p in recent) + 0.5 * sum(p == current for p in recent)
    flat = min(recent) == max(recent)
    score = 50 if flat else round(100 * dearer / len(recent))

    fortnight = daily[-14:]
    trend = 0.0
    if len(fortnight) >= MIN_DAYS:
        slope = linear_regression(range(len(fortnight)), fortnight).slope
        trend = slope * 7 / fmean(fortnight) * 100

    low, high = min(daily), max(daily)
    is_record = len(daily) >= MIN_DAYS and current <= low and current < high
    sale = check_sale(points)

    return Insight(
        current=current,
        low=low,
        high=high,
        typical=round(median(recent)),
        days=len(daily),
        score=score,
        trend=trend,
        volatility=pstdev(recent) / fmean(recent) * 100,
        suggested_target=percentile(recent, 10),
        is_record=is_record,
        sale=sale,
        next_drop=predict_next_drop(daily, today),
        advice=give_advice(score, trend, len(daily), sale, is_record),
    )
