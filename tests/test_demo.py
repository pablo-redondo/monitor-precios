import re
from datetime import timedelta

import pytest

from app import limits, seed
from app.catalog import CATALOG
from app.config import DEMO_EMAIL, DEMO_PASSWORD, settings
from app.fetch import StoreError
from app.models import Alert, User, Watch, now
from app.stores import KNOWN_STORES, normalize_url, store_name
from tests.conftest import URL, register

WATCHED = [s for s in CATALOG if s.target_cents]


def demo_user(db):
    return db.query(User).filter_by(email=DEMO_EMAIL).one()


def test_catalog_uses_known_stores_and_clean_urls():
    for item in CATALOG:
        assert store_name(item.url) in KNOWN_STORES.values()
        assert normalize_url(item.url) == item.url


def test_reset_undoes_visits_but_keeps_real_history(client, db, store):
    register(client)
    client.post("/productos", data={"url": URL, "target": "40"})
    seed.seed(db)
    demo = demo_user(db)
    assert len(demo.watches) == len(WATCHED)
    calls = store.calls

    kept, changed, removed = demo.watches[:3]
    db.add(Alert(watch=kept, kind="target", message="real", cents=1))
    changed.target_cents = 1
    changed.rules = []
    db.delete(removed)
    db.commit()
    db.expire_all()
    seed.seed(db)
    assert len(demo.watches) == len(WATCHED) - 1  # sin --reset no toca nada

    seed.seed(db, reset=True)
    db.expire_all()
    assert len(demo.watches) == len(WATCHED)
    assert changed.target_cents > 1 and len(changed.rules) == 4
    assert db.query(Alert).filter_by(message="real").count() == 1
    assert db.query(Watch).count() == len(WATCHED) + 1  # el de la otra persona sigue ahí
    assert store.calls == calls  # no vuelve a consultar las tiendas


def test_a_broken_store_does_not_stop_the_demo(db, store):
    store.error = StoreError("caída")
    seed.seed(db)
    assert demo_user(db).watches == []


def test_demo_login_and_restrictions(client, db, store, monkeypatch):
    assert "cuenta de prueba" not in client.get("/entrar").text
    monkeypatch.setattr(settings, "demo_mode", True)
    seed.seed(db)
    client.post("/entrar", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    for path in ("canales", "tokens", "cuenta/eliminar"):
        blocked = client.post(f"/ajustes/{path}", data={"name": "x"})
        assert blocked.status_code == 403
    assert "En la cuenta de prueba" in client.post("/productos", data={"url": URL}).text


@pytest.mark.parametrize(
    ("list_cents", "days", "text"),
    [(6000, 100, "anunciando como rebaja"), (6000, None, "Aún no se sabe")],
)
def test_landing_shows_real_sales(client, db, store, list_cents, days, text):
    store.list_cents = list_cents
    store.since = now().date() - timedelta(days=days) if days else None
    seed.seed(db)
    page = client.get("/").text
    assert text in page and "Las rebajas también se decoloran" in page
    # Cada producto del escaparate tiene su pegatina y su gráfica.
    rows = re.findall(r'class="row" data-id="(\d+)"', page)
    assert rows and rows == re.findall(r'class="case thirds" data-id="(\d+)"', page)
    for watch_id in rows:
        assert client.get(f"/portada/{watch_id}.json").json()["points"]


def test_landing_follows_the_chosen_product(client, db, store):
    store.list_cents = 6000
    seed.seed(db)
    chosen = demo_user(db).watches[2].id
    page = client.get(f"/?producto={chosen}").text
    assert f'data-url="/portada/{chosen}.json"' in page
    assert re.findall(r'data-id="(\d+)"[^>]* aria-current="true"', page) == [str(chosen)]
    visible = [
        tag for tag in re.findall(r'<article class="case[^>]*>', page) if "hidden" not in tag
    ]
    assert len(visible) == 1 and f'data-id="{chosen}"' in visible[0]
    # Un número que no está en el escaparate no rompe nada.
    assert client.get("/?producto=999999").text.count('aria-current="true"') == 1


def test_landing_chart_only_serves_demo_products(client, db):
    register(client)
    client.post("/productos", data={"url": URL, "target": "40"})
    assert client.get("/portada/1.json").status_code == 404


def test_limits():
    assert [limits.allow("prueba", 2, 60) for _ in range(3)] == [True, True, False]
    assert limits.allow("otra", 2, 60)
