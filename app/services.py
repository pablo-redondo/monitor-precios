"""Lógica del negocio. No sabe nada de HTTP: la usan tanto la web como el worker."""

import logging
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import limits, stores
from app.analytics import Insight, analyze
from app.channels import CHANNELS, DeliveryError
from app.config import DEMO_EMAIL, settings
from app.fetch import StoreError
from app.models import Alert, AlertRule, Delivery, Listing, PricePoint, User, Watch, now
from app.rules import RULES, Context
from app.stores import KNOWN_STORES, ProductInfo, store_name

log = logging.getLogger(__name__)

HISTORY_DAYS = 365
LEASE = timedelta(minutes=10)
MAX_ATTEMPTS = 5


# --- Consultar precios ---------------------------------------------------------------


def load_history(db: Session, listing_ids: list[int]) -> dict[int, list[PricePoint]]:
    """Histórico de varios productos con una sola consulta (evita el problema N+1)."""
    result: dict[int, list[PricePoint]] = {listing_id: [] for listing_id in listing_ids}
    query = (
        select(PricePoint)
        .where(
            PricePoint.listing_id.in_(listing_ids),
            PricePoint.checked_at >= now() - timedelta(days=HISTORY_DAYS),
        )
        .order_by(PricePoint.checked_at, PricePoint.id)
    )
    for point in db.scalars(query):
        result[point.listing_id].append(point)
    return result


def get_insight(db: Session, listing: Listing) -> Insight:
    points = load_history(db, [listing.id])[listing.id]
    # Si lleva más de un año sin consultarse, al menos tenemos su último precio.
    fallback = PricePoint(cents=listing.current_cents, checked_at=listing.last_checked_at)
    return analyze(points or [fallback], now().date())


def check_interval(volatility: float) -> timedelta:
    """Lo que se mueve mucho se mira a menudo; lo que no cambia, dos veces al día."""
    if volatility >= 8:
        return timedelta(hours=2)
    if volatility >= 2:
        return timedelta(hours=6)
    return timedelta(hours=12)


def record_price(db: Session, listing: Listing, info: ProductInfo) -> Insight:
    """Guarda un precio nuevo y decide cuándo volver a mirar."""
    if info.currency != listing.currency:
        # Mezclar euros y dólares estropearía el histórico para siempre.
        raise StoreError(f"La tienda ha respondido en {info.currency}, no en {listing.currency}")
    listing.name = info.name
    listing.available = info.available
    listing.image_url = info.image_url or listing.image_url
    listing.gtin = info.gtin or listing.gtin
    listing.current_cents = info.cents
    listing.list_cents = info.list_cents
    listing.last_checked_at = now()
    listing.last_error = None
    listing.failures = 0
    db.add(PricePoint(listing_id=listing.id, cents=info.cents, list_cents=info.list_cents))
    db.flush()
    insight = get_insight(db, listing)
    listing.next_check_at = now() + check_interval(insight.volatility)
    return insight


def check_listing(db: Session, listing: Listing) -> None:
    """Consulta el precio y crea los avisos que toquen, todo en la misma transacción."""
    try:
        info = stores.fetch_product(listing.url)
        insight = record_price(db, listing, info)
    except StoreError as error:
        listing.failures += 1
        listing.last_error = str(error)[:300]
        listing.last_checked_at = now()
        # Espera exponencial: 1 h, 2 h, 4 h... hasta 2 días, para no insistir a una web caída.
        listing.next_check_at = now() + timedelta(hours=min(2 ** (listing.failures - 1), 48))
        db.commit()
        return

    for watch in listing.watches:
        evaluate_rules(db, watch, insight)
    db.commit()


def claim_due(db: Session, limit: int) -> list[int]:
    """Reserva productos pendientes para que dos workers no hagan el mismo trabajo.

    SKIP LOCKED salta las filas que otro worker está reservando ahora mismo. La reserva
    caduca: si este proceso muere, otro los recogerá pasados unos minutos.
    """
    query = (
        select(Listing)
        .where(Listing.next_check_at <= now(), Listing.watches.any())
        .order_by(Listing.next_check_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    listings = db.scalars(query).all()
    for listing in listings:
        listing.next_check_at = now() + LEASE
    ids = [listing.id for listing in listings]
    db.commit()
    return ids


def check_due(db: Session, limit: int = 20) -> int:
    """Comprueba todo lo pendiente; el fallo de un producto no detiene a los demás."""
    total = 0
    while ids := claim_due(db, limit):
        for listing_id in ids:
            try:
                listing = db.get(Listing, listing_id)
                if listing is not None:
                    check_listing(db, listing)
            except Exception:
                db.rollback()
                log.exception("Error al comprobar el producto %s", listing_id)
        total += len(ids)
    return total


# --- Avisos --------------------------------------------------------------------------


def evaluate_rules(
    db: Session, watch: Watch, insight: Insight, deliver: bool = True
) -> Alert | None:
    """Crea como mucho un aviso, aunque se cumplan varias reglas a la vez. No hace commit."""
    context = Context(insight, watch.target_cents, watch.listing.currency)
    fired = []
    for rule in watch.rules:
        message = RULES[rule.kind].evaluate(context)
        if message and rule.armed:
            fired.append((rule.kind, message))
        rule.armed = message is None
    if not fired:
        return None

    text = ". ".join(message for _, message in fired)
    alert = Alert(watch=watch, kind=fired[0][0], message=text[:300], cents=insight.current)
    if deliver:
        alert.deliveries = [Delivery(channel=c) for c in user_channels(watch.user)]
    db.add(alert)
    return alert


def user_channels(user: User) -> list[str]:
    channels = ["email"] if user.email_alerts else []
    return [*channels, "discord"] if user.discord_webhook else channels


def deliver_pending(db: Session, limit: int = 50) -> int:
    """Envía lo que haya en la cola. Los fallos se reintentan cada vez más tarde."""
    query = (
        select(Delivery)
        .where(Delivery.status == "pending", Delivery.next_attempt_at <= now())
        .order_by(Delivery.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    deliveries = db.scalars(query).all()
    for delivery in deliveries:
        delivery.next_attempt_at = now() + LEASE
    db.commit()

    sent = 0
    for delivery in deliveries:
        delivery.attempts += 1
        try:
            CHANNELS[delivery.channel](delivery.alert)
        except DeliveryError as error:
            log.warning("Envío %s fallido (%s)", delivery.id, error)
            if delivery.attempts >= MAX_ATTEMPTS:
                delivery.status = "failed"
            else:
                delivery.next_attempt_at = now() + timedelta(minutes=5 * 3**delivery.attempts)
        else:
            delivery.status = "sent"
            sent += 1
        db.commit()
    return sent


def unread_alerts(db: Session, user: User) -> int:
    query = (
        select(func.count())
        .select_from(Alert)
        .join(Watch)
        .where(Watch.user_id == user.id, Alert.read_at.is_(None))
    )
    return db.scalar(query) or 0


# --- Lo que hace cada usuario --------------------------------------------------------


def add_watch(db: Session, user: User, url: str, target_cents: int | None) -> Watch:
    """Empieza a vigilar una URL. Sin objetivo, propone uno a partir del histórico."""
    url = stores.normalize_url(url)
    if user.email == DEMO_EMAIL and store_name(url) not in KNOWN_STORES.values():
        # La cuenta de prueba es pública: así nadie puede colgar en ella cualquier cosa.
        names = ", ".join(KNOWN_STORES.values())
        raise StoreError(f"En la cuenta de prueba solo valen: {names}. Crea la tuya para el resto")
    total = db.scalar(select(func.count()).where(Watch.user_id == user.id)) or 0
    if total >= settings.max_products_per_user:
        raise StoreError(f"Has llegado al límite de {settings.max_products_per_user} productos")

    try:
        listing = db.scalar(select(Listing).where(Listing.url == url))
        if listing is None:
            if not limits.allow(f"add:{user.id}", limit=30, seconds=600):
                raise StoreError("Demasiadas consultas seguidas. Prueba en unos minutos")
            info = stores.fetch_product(url)
            listing = Listing(
                url=url, name=info.name, currency=info.currency, current_cents=info.cents
            )
            db.add(listing)
            db.flush()
            if info.since:
                start = datetime.combine(info.since, time(), UTC)
                first = PricePoint(
                    cents=info.cents, list_cents=info.list_cents, checked_at=start, declared=True
                )
                first.listing_id = listing.id
                db.add(first)
            insight = record_price(db, listing, info)
        else:
            # Otra persona ya lo vigilaba: aprovechamos todo su histórico.
            insight = get_insight(db, listing)

        if target_cents is None:
            usual = insight.suggested_target
            target_cents = usual if usual < insight.current else insight.current * 9 // 10
        watch = Watch(
            user=user,
            listing=listing,
            target_cents=max(target_cents, 1),
            rules=[AlertRule(kind=kind) for kind in RULES],
        )
        db.add(watch)
        db.flush()
        # Lo que ya se cumple lo está viendo en pantalla: se desactiva sin crear aviso.
        sync_rules(db, watch, insight)
        db.commit()
    except IntegrityError:
        # Lo impide la base de datos, incluso con dos clics a la vez.
        db.rollback()
        raise StoreError("Ya estás vigilando ese producto") from None
    return watch


def sync_rules(db: Session, watch: Watch, insight: Insight | None = None) -> None:
    """Desarma las reglas que ya se cumplen, sin crear avisos. No hace commit."""
    insight = insight or get_insight(db, watch.listing)
    context = Context(insight, watch.target_cents, watch.listing.currency)
    for rule in watch.rules:
        rule.armed = RULES[rule.kind].evaluate(context) is None


def set_target(db: Session, watch: Watch, target_cents: int) -> Alert | None:
    """Cambia el objetivo. Si pasa a cumplirse, el aviso aparece al momento en la web."""
    watch.target_cents = target_cents
    alert = evaluate_rules(db, watch, get_insight(db, watch.listing), deliver=False)
    db.commit()
    return alert


def set_rules(db: Session, watch: Watch, kinds: set[str]) -> None:
    watch.rules = [rule for rule in watch.rules if rule.kind in kinds]
    active = {rule.kind for rule in watch.rules}
    context = Context(get_insight(db, watch.listing), watch.target_cents, watch.listing.currency)
    for kind in RULES:
        if kind in kinds and kind not in active:
            armed = RULES[kind].evaluate(context) is None
            watch.rules.append(AlertRule(kind=kind, armed=armed))
    db.commit()
