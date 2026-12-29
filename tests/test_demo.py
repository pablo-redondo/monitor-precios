from datetime import date, timedelta

from app import demo_store, seed
from app.analytics import check_sale
from app.config import settings
from app.models import Alert, User, Watch
from tests.conftest import register


def test_demo_prices_only_depend_on_the_day():
    day = date(2026, 12, 29)
    assert demo_store.price_on("silla", day) == demo_store.price_on("silla", day)
    assert demo_store.history("silla", day, 5)[-1].cents == demo_store.price_on("silla", day)[0]


def test_demo_characters_hold_all_year():
    """Cada producto cumple su papel en cualquier fecha, no solo hoy."""
    expected = {"teclado": "real", "auriculares": "inflada", "cafetera": "exagerada"}
    for offset in range(0, 365, 7):
        today = date(2026, 12, 29) + timedelta(days=offset)
        for key, kind in expected.items():
            day = demo_store.last_sale_day(key, today)
            assert check_sale(demo_store.history(key, day, 120)).kind == kind, (key, day)


def test_reset_restores_demo_account_only(client, db):
    register(client)
    client.post("/productos", data={"url": "https://demo.local/teclado", "target": "40"})
    seed.seed(db)
    demo = db.query(User).filter_by(email=seed.EMAIL).one()
    demo_id = demo.id
    assert db.query(Alert).count() > 0
    db.delete(demo.watches[0])
    db.commit()
    db.refresh(demo)

    seed.seed(db)
    assert len(demo.watches) == 7  # sin --reset no toca nada
    seed.seed(db, reset=True)
    assert demo.id == demo_id  # quien esté dentro no pierde la sesión
    assert len(demo.watches) == 8
    assert db.query(Watch).count() == 9  # el de la otra persona sigue ahí


def test_demo_login_and_locked_settings(client, db, monkeypatch):
    assert "cuenta de prueba" not in client.get("/entrar").text
    monkeypatch.setattr(settings, "demo_mode", True)
    assert "Entrar con la cuenta de prueba" in client.get("/entrar").text
    seed.seed(db)
    response = client.post("/entrar", data={"email": seed.EMAIL, "password": seed.PASSWORD})
    assert "Monitor 27 pulgadas" in response.text
    for path in ("canales", "tokens", "cuenta/eliminar"):
        blocked = client.post(f"/ajustes/{path}", data={"name": "x"})
        assert blocked.status_code == 403
