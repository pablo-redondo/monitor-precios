"""Conversión entre lo que escribe una persona ("19,99") y céntimos (1999)."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

SYMBOLS = {"EUR": "€", "GBP": "£", "USD": "$"}
MAX_PRICE = Decimal(1_000_000)


def to_cents(text: str) -> int:
    """Acepta "19.99" o "19,99". Lanza ValueError si no es un precio válido."""
    try:
        amount = Decimal(text.strip().replace(",", "."))
    except InvalidOperation:
        raise ValueError("Escribe un precio válido, por ejemplo 19,99") from None
    if not amount.is_finite() or not Decimal("0.01") <= amount <= MAX_PRICE:
        raise ValueError("El precio debe estar entre 0,01 y 1.000.000")
    return int((amount * 100).to_integral_value(ROUND_HALF_UP))


def format_money(cents: int, currency: str) -> str:
    number = f"{cents / 100:,.2f}"
    # 1,234.50 -> 1.234,50
    number = number.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{number} {SYMBOLS.get(currency, currency)}"


def price_parts(cents: int) -> tuple[str, str]:
    """1234.50 -> ("1.234", "50"), para pintar los céntimos en pequeño."""
    whole, _, decimals = format_money(cents, "").strip().partition(",")
    return whole, decimals
