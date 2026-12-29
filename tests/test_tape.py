from datetime import timedelta

from app.tape import SPAN_DAYS, fade, make_tape, position
from tests.conftest import START, series


def tape(*blocks):
    points = series(*blocks)
    return make_tape(points, START + timedelta(days=len(points)))


def test_position_runs_from_a_year_ago_to_today():
    assert (position(SPAN_DAYS), position(0)) == (0, 100)
    assert position(5000) == 0
    # Escala logarítmica: la última semana ocupa más que el mes que va de 150 a 180 días.
    assert position(0) - position(7) > position(150) - position(180)


def test_stickers_fade_with_time():
    assert fade(0) == 0
    assert fade(1) < fade(30) < fade(200) <= 100


def test_no_sale_leaves_only_the_line():
    result = tape((10, 100))
    assert result.bands == [] and result.path.startswith("M")


def test_open_sale_reaches_today():
    (band,) = tape((40, 100), (5, 80, 100)).bands
    assert band.left == position(5)
    assert round(band.left + band.width) == 100


def test_finished_sale_ends_where_the_price_came_back():
    (band,) = tape((10, 100), (5, 80, 100), (20, 100)).bands
    assert band.left == position(25)
    assert round(band.left + band.width) == round(position(20))


def test_new_price_is_a_new_sticker():
    old, new = tape((50, 80, 100), (2, 70, 100)).bands
    # La primera acaba descolorida y la segunda vuelve a empezar en rojo.
    assert f"{fade(50)}%" in old.gradient
    assert "var(--faded) 0%) 0%" in new.gradient


def test_list_price_below_the_current_one_is_not_a_sale():
    assert tape((5, 80, 80)).bands == []
