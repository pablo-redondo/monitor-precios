"""Lógica del negocio. No sabe nada de HTTP: la usan tanto la web como el worker."""

import logging
import smtplib

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import mailer, stores
from app.config import settings
from app.models import PricePoint, Product, User, now
from app.stores import StoreError

log = logging.getLogger(__name__)


def add_product(db: Session, user: User, url: str, target_cents: int) -> Product:
    """Da de alta un producto. Lanza StoreError con un mensaje si no se puede."""
    url = stores.normalize_url(url)
    total = db.scalar(select(func.count()).where(Product.user_id == user.id)) or 0
    if total >= settings.max_products_per_user:
        raise StoreError(f"Has llegado al límite de {settings.max_products_per_user} productos")

    info = stores.fetch_product(url)
    product = Product(
        user=user,
        url=url,
        name=info.name,
        currency=info.currency,
        current_cents=info.cents,
        target_cents=target_cents,
        # Si ya está a buen precio lo ve en pantalla: no hace falta un correo.
        alerted=info.cents <= target_cents,
        prices=[PricePoint(cents=info.cents)],
    )
    db.add(product)
    try:
        db.commit()
    except IntegrityError:
        # Lo impide la restricción única de la base de datos, incluso con dos clics a la vez.
        db.rollback()
        raise StoreError("Ya estás vigilando ese producto") from None
    return product


def check_product(db: Session, product: Product) -> None:
    """Consulta el precio, lo guarda y avisa si acaba de llegar al objetivo."""
    product.last_checked_at = now()
    try:
        info = stores.fetch_product(product.url)
    except StoreError as error:
        product.last_error = str(error)[:300]
        db.commit()
        return

    product.last_error = None
    product.current_cents = info.cents
    product.prices.append(PricePoint(cents=info.cents))

    should_alert = product.on_target and not product.alerted
    if not product.on_target:
        product.alerted = False  # volvió a subir: la próxima bajada avisará de nuevo
    db.commit()

    if should_alert:
        try:
            mailer.send_price_alert(product)
        except (OSError, smtplib.SMTPException):
            # No marcamos el aviso como hecho, así se reintenta en la próxima comprobación.
            log.exception("No se pudo enviar la alerta del producto %s", product.id)
            return
        product.alerted = True
        db.commit()


def check_all(db: Session) -> int:
    """Comprueba todos los productos; el fallo de uno no detiene a los demás."""
    product_ids = db.scalars(select(Product.id).order_by(Product.id)).all()
    for product_id in product_ids:
        try:
            product = db.get(Product, product_id)
            if product is not None:  # pudo borrarse mientras tanto
                check_product(db, product)
        except Exception:
            db.rollback()
            log.exception("Error al comprobar el producto %s", product_id)
    return len(product_ids)
