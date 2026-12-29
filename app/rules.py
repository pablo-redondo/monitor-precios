"""Reglas de alerta.

Cada regla es una función que recibe el análisis y devuelve el mensaje del aviso, o None
si no se cumple. Para añadir una: escribe la función y regístrala en RULES.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.analytics import MIN_DAYS, Insight, discount
from app.money import format_money

BIG_DROP = 15


@dataclass(frozen=True)
class Context:
    insight: Insight
    target_cents: int
    currency: str

    def money(self, cents: int) -> str:
        return format_money(cents, self.currency)


def target_reached(ctx: Context) -> str | None:
    if ctx.insight.current > ctx.target_cents:
        return None
    current, target = ctx.money(ctx.insight.current), ctx.money(ctx.target_cents)
    return f"Está a {current} y tu objetivo era {target}"


def record_low(ctx: Context) -> str | None:
    if not ctx.insight.is_record:
        return None
    return f"Mínimo histórico: {ctx.money(ctx.insight.current)}"


def big_drop(ctx: Context) -> str | None:
    drop = discount(ctx.insight.typical, ctx.insight.current)
    if ctx.insight.days < MIN_DAYS or drop < BIG_DROP:
        return None
    return f"Ha caído un {drop:.0f} % frente a lo que suele costar"


def real_sale(ctx: Context) -> str | None:
    sale = ctx.insight.sale
    if sale is None or sale.kind != "real":
        return None
    return f"Rebaja real del {sale.real:.0f} %: no inflaron el precio antes"


@dataclass(frozen=True)
class Rule:
    label: str
    help: str
    evaluate: Callable[[Context], str | None]


RULES: dict[str, Rule] = {
    "target": Rule("Llega a mi objetivo", "El precio que marcas en la gráfica", target_reached),
    "record": Rule("Mínimo histórico", "Más barato que nunca desde que lo vigilamos", record_low),
    "drop": Rule("Caída fuerte", f"Un {BIG_DROP} % o más bajo su precio habitual", big_drop),
    "sale": Rule("Rebaja real", "La tienda lo rebaja y no lo ha inflado antes", real_sale),
}
