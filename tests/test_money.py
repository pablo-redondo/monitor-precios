import pytest

from app.money import format_money, price_parts, to_cents


@pytest.mark.parametrize(
    ("text", "cents"), [("19,99", 1999), ("19.99", 1999), (" 20 ", 2000), ("0,1", 10)]
)
def test_to_cents(text, cents):
    assert to_cents(text) == cents


@pytest.mark.parametrize("text", ["", "hola", "0", "-5", "NaN", "Infinity", "1.234,50", "9999999"])
def test_to_cents_rejects_invalid(text):
    with pytest.raises(ValueError):
        to_cents(text)


def test_format_money():
    assert format_money(123450, "EUR") == "1.234,50 €"
    assert price_parts(123450) == ("1.234", "50")
