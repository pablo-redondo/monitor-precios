from datetime import timedelta

import pytest

from app import channels, services
from app.channels import DeliveryError
from app.fetch import StoreError
from app.models import Alert, Delivery, Listing, PricePoint, User, Watch, now
from tests.conftest import OTHER_URL, URL


def alerts(db):
    return [a.cents for a in db.query(Alert).order_by(Alert.id)]


def make_due(db):
    db.query(Listing).update({"next_check_at": now() - timedelta(minutes=1)})
    db.commit()


def add_history(db, listing, days, cents):
    for ago in range(days, 0, -1):
        when = now() - timedelta(days=ago)
        db.add(PricePoint(listing_id=listing.id, cents=cents, checked_at=when))
    db.commit()


def test_alerts_once_per_drop(db, user, store):
    watch = services.add_watch(db, user, URL, 4000)
    for store.cents in (4200, 3900, 3800, 4100, 3700):
        services.check_listing(db, watch.listing)
    # Avisa en 3900, no repite en 3800, y vuelve a avisar en 3700 porque antes subió.
    assert alerts(db) == [3900, 3700]


def test_several_rules_make_a_single_alert(db, user, store):
    watch = services.add_watch(db, user, URL, 4000)
    add_history(db, watch.listing, 40, 4500)
    store.cents, store.list_cents = 3000, 4500
    services.check_listing(db, watch.listing)
    (alert,) = db.query(Alert)
    for text in ("tu objetivo", "Mínimo histórico", "Ha caído un 33 %", "Rebaja real del 33 %"):
        assert text in alert.message


def test_listing_is_shared_and_fetched_once(db, user, store):
    luis = User(email="luis@example.com", password_hash="x")
    first = services.add_watch(db, user, URL, 4000)
    second = services.add_watch(db, luis, URL, 3000)
    assert first.listing_id == second.listing_id
    assert store.calls == 1

    store.cents = 3500
    make_due(db)
    assert services.check_due(db) == 1
    assert store.calls == 2
    assert [a.watch_id for a in db.query(Alert)] == [first.id]  # 3500 no llega a 3000


def test_unwatched_listings_are_not_checked(db, user, store):
    watch = services.add_watch(db, user, URL, 4000)
    db.delete(watch)
    db.commit()
    make_due(db)
    assert services.check_due(db) == 0
    assert db.query(PricePoint).count() == 1  # pero el histórico se conserva


def test_failed_checks_back_off_and_recover(db, user, store):
    watch = services.add_watch(db, user, URL, 4000)
    listing = watch.listing
    store.error = StoreError("caída")
    waits = []
    for _ in range(8):
        services.check_listing(db, listing)
        waits.append(round((listing.next_check_at - now()).total_seconds() / 3600))
    assert waits == [1, 2, 4, 8, 16, 32, 48, 48]
    assert (listing.last_error, listing.current_cents) == ("caída", 4500)

    store.error = None
    services.check_listing(db, listing)
    assert (listing.failures, listing.last_error) == (0, None)


def test_volatile_prices_are_checked_more_often():
    hours = [services.check_interval(v).total_seconds() / 3600 for v in (0, 5, 20)]
    assert hours == [12, 6, 2]


def test_check_due_continues_after_unexpected_error(db, user, store, monkeypatch):
    services.add_watch(db, user, URL, 4000)
    second = services.add_watch(db, user, OTHER_URL, 4000)
    make_due(db)
    original = services.check_listing

    def fail_first(db, listing):
        if listing.id != second.listing_id:
            raise RuntimeError("inesperado")
        original(db, listing)

    monkeypatch.setattr(services, "check_listing", fail_first)
    assert services.check_due(db) == 2
    assert db.query(PricePoint).filter_by(listing_id=second.listing_id).count() == 2


def test_delivery_retries_and_gives_up(db, user, store, monkeypatch):
    watch = services.add_watch(db, user, URL, 4000)
    store.cents = 3900
    services.check_listing(db, watch.listing)

    def broken(alert):
        raise DeliveryError("sin conexión")

    monkeypatch.setitem(channels.CHANNELS, "email", broken)
    delivery = db.query(Delivery).one()
    services.deliver_pending(db)
    assert (delivery.status, delivery.attempts) == ("pending", 1)
    assert services.deliver_pending(db) == 0 and delivery.attempts == 1  # aún no toca

    for _ in range(4):
        delivery.next_attempt_at = now()
        services.deliver_pending(db)
    assert (delivery.status, delivery.attempts) == ("failed", 5)


def test_delivery_is_sent_once(db, user, store, monkeypatch):
    sent = []
    monkeypatch.setitem(channels.CHANNELS, "email", lambda alert: sent.append(alert.cents))
    monkeypatch.setitem(channels.CHANNELS, "discord", lambda alert: sent.append("discord"))
    user.discord_webhook = "https://discord.com/api/webhooks/1/abc"
    watch = services.add_watch(db, user, URL, 4000)
    store.cents = 3900
    services.check_listing(db, watch.listing)
    assert services.deliver_pending(db) == 2
    assert services.deliver_pending(db) == 0
    assert sent == [3900, "discord"]


def test_set_target_alerts_only_when_it_starts_to_be_met(db, user, store):
    watch = services.add_watch(db, user, URL, 4000)
    assert services.set_target(db, watch, 4600)
    assert services.set_target(db, watch, 4700) is None
    assert services.set_target(db, watch, 4000) is None
    assert services.set_target(db, watch, 4600)
    assert db.query(Delivery).count() == 0  # está mirando la web: no hace falta un correo


def test_adding_something_already_cheap_does_not_alert(db, user, store):
    watch = services.add_watch(db, user, URL, 5000)
    services.check_listing(db, watch.listing)
    assert alerts(db) == []


def test_suggested_target(db, user, store):
    assert services.add_watch(db, user, URL, None).target_cents == 4050  # un 10 % menos


def test_limit_and_duplicates(db, user, store, monkeypatch):
    services.add_watch(db, user, URL, 4000)
    with pytest.raises(StoreError, match="Ya estás vigilando"):
        services.add_watch(db, user, URL, 4000)
    monkeypatch.setattr(services.settings, "max_products_per_user", 1)
    with pytest.raises(StoreError, match="límite"):
        services.add_watch(db, user, OTHER_URL, 4000)
    assert db.query(Watch).count() == 1


def test_store_declared_date_starts_the_history(db, user, store):
    store.since = now().date() - timedelta(days=100)
    store.list_cents = 6000
    watch = services.add_watch(db, user, URL, 4000)
    first, last = services.load_history(db, [watch.listing_id])[watch.listing_id]
    assert (first.declared, last.declared) == (True, False)
    assert services.get_insight(db, watch.listing).sale.kind == "permanente"


def test_never_mixes_currencies(db, user, store):
    watch = services.add_watch(db, user, URL, 4000)
    store.currency, store.cents = "USD", 100
    services.check_listing(db, watch.listing)
    assert "USD" in watch.listing.last_error
    assert watch.listing.current_cents == 4500 and alerts(db) == []


def test_too_many_new_products_in_a_row(db, user, store, monkeypatch):
    monkeypatch.setattr(services.limits, "allow", lambda *args, **kwargs: False)
    with pytest.raises(StoreError, match="Demasiadas"):
        services.add_watch(db, user, URL, 4000)
    assert store.calls == 0
