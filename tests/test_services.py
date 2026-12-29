import pytest

from app import mailer, services
from app.models import Product, User
from app.stores import StoreError
from tests.conftest import URL


@pytest.fixture
def emails(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send_price_alert", lambda p: sent.append(p.current_cents))
    return sent


@pytest.fixture
def user(db):
    user = User(email="ana@example.com", password_hash="x")
    db.add(user)
    db.commit()
    return user


def test_alerts_once_per_drop(db, user, store, emails):
    product = services.add_product(db, user, URL, 4000)
    for store.cents in (4200, 3900, 3800, 4100, 3700):
        services.check_product(db, product)
    # Avisa en 3900, no repite en 3800, y vuelve a avisar en 3700 porque antes subió.
    assert emails == [3900, 3700]
    assert [p.cents for p in product.prices] == [4500, 4200, 3900, 3800, 4100, 3700]


def test_retries_alert_if_email_fails(db, user, store, monkeypatch, emails):
    product = services.add_product(db, user, URL, 4000)
    store.cents = 3900

    def broken(product):
        raise OSError("sin conexión")

    with monkeypatch.context() as patch:
        patch.setattr(mailer, "send_price_alert", broken)
        services.check_product(db, product)
    assert not product.alerted

    services.check_product(db, product)
    assert emails == [3900]


def test_store_error_keeps_last_price(db, user, store):
    product = services.add_product(db, user, URL, 4000)
    store.error = StoreError("caída")
    services.check_product(db, product)
    assert product.last_error == "caída"
    assert product.current_cents == 4500
    assert len(product.prices) == 1


def test_check_all_continues_after_unexpected_error(db, user, store, monkeypatch):
    services.add_product(db, user, URL, 4000)
    second = services.add_product(db, user, "https://demo.local/raton", 4000)
    original = services.check_product

    def fail_first(db, product):
        if product.id != second.id:
            raise RuntimeError("inesperado")
        original(db, product)

    monkeypatch.setattr(services, "check_product", fail_first)
    assert services.check_all(db) == 2
    assert len(second.prices) == 2


def test_product_limit(db, user, store, monkeypatch):
    monkeypatch.setattr(services.settings, "max_products_per_user", 1)
    services.add_product(db, user, URL, 4000)
    with pytest.raises(StoreError, match="límite"):
        services.add_product(db, user, "https://demo.local/raton", 4000)
    assert db.query(Product).count() == 1
