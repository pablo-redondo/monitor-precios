from datetime import timedelta

import pytest

from app.analytics import analyze, check_sale, daily_prices, predict_next_drop
from tests.conftest import START, FakePoint, series


def insight(*blocks):
    points = series(*blocks)
    return analyze(points, points[-1].checked_at.date())


@pytest.mark.parametrize(
    ("blocks", "kind", "real"),
    [
        # Costaba 100, dicen "antes 100" y ahora 80: el 20 % es verdad.
        ([(40, 100), (3, 80, 100)], "real", 20),
        # Costaba 80, lo suben a 100 y lo "rebajan" a 80.
        ([(30, 80), (10, 100), (3, 80, 100)], "inflada", 0),
        # Costaba 90, dicen "antes 120" y ahora 80: baja, pero no un 33 %.
        ([(40, 90), (3, 80, 120)], "exagerada", 11.1),
        # Tras "rebajarlo" es incluso más caro que antes.
        ([(30, 80), (10, 120), (3, 90, 120)], "inflada", -12.5),
        # La subida fue hace más de 30 días: el precio alto ya es la referencia.
        ([(30, 80), (31, 100), (3, 80, 100)], "real", 20),
        # Sin una semana de historia no se puede juzgar.
        ([(3, 100), (3, 80, 100)], "sin_datos", 0),
    ],
)
def test_check_sale(blocks, kind, real):
    sale = check_sale(series(*blocks))
    assert sale.kind == kind
    assert sale.real == pytest.approx(real, abs=0.1)


def test_no_sale_without_list_price():
    assert check_sale(series((40, 100), (3, 80))) is None
    assert check_sale([]) is None


def test_reference_includes_price_in_force_when_window_opens():
    # Se consultó hace 60 días y no se volvió a mirar hasta la rebaja: seguía a 80.
    old = FakePoint(80, None, START)
    now = FakePoint(80, 100, START + timedelta(days=60))
    assert check_sale([old, now]).kind == "inflada"


def test_daily_prices_fill_gaps_and_ignore_extra_checks():
    points = [
        FakePoint(100, None, START),
        FakePoint(90, None, START + timedelta(hours=2)),
        FakePoint(70, None, START + timedelta(days=3)),
    ]
    today = (START + timedelta(days=4)).date()
    assert daily_prices(points, today) == [90, 90, 90, 70, 70]


def test_score_and_record():
    cheap = insight((50, 100), (1, 70))
    assert cheap.score >= 98 and cheap.is_record
    assert cheap.advice.kind == "compra"
    dear = insight((50, 100), (5, 130))
    assert dear.score <= 5 and not dear.is_record
    assert dear.advice.kind == "espera"


def test_flat_price_is_neither_good_nor_bad():
    flat = insight((60, 100))
    assert (flat.score, flat.trend, flat.is_record) == (50, 0, False)
    assert flat.advice.kind == "normal"


def test_fake_sale_beats_any_other_advice():
    assert insight((30, 80), (10, 100), (3, 80, 100)).advice.kind == "ojo"


def test_little_history_gives_no_advice():
    assert insight((3, 100)).advice.kind == "sin_datos"


def test_trend_is_percent_per_week():
    falling = [FakePoint(1000 - 10 * i, None, START + timedelta(days=i)) for i in range(30)]
    result = analyze(falling, falling[-1].checked_at.date())
    assert result.trend == pytest.approx(-9, abs=1)


def test_predicts_regular_drops_only():
    today = START.date()
    regular = ([100] * 25 + [70] * 5) * 4 + [100] * 10
    assert predict_next_drop(regular, today) == today + timedelta(days=16)
    irregular = [100] * 5 + [70] + [100] * 50 + [70] + [100] * 8 + [70] + [100] * 5
    assert predict_next_drop(irregular, today) is None


def test_a_sale_that_never_ends_is_the_normal_price():
    result = insight((40, 100), (61, 80, 100))
    assert (result.sale.kind, result.sale.days) == ("permanente", 60)
    assert result.advice.title == "Ya es su precio normal"
    assert insight((40, 100), (60, 80, 100)).sale.kind == "real"
    # Sin saber lo que costaba antes también se nota.
    assert insight((90, 80, 100)).sale.kind == "permanente"


def test_a_new_discount_restarts_the_count():
    assert insight((40, 100), (70, 80, 100), (3, 60, 100)).sale.days == 2
