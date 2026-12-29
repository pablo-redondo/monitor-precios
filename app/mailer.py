"""Envío de correos. Sin servidor SMTP configurado, el correo se escribe en el log."""

import logging
import smtplib
from email.message import EmailMessage

from app.config import settings
from app.models import Product
from app.money import format_money

log = logging.getLogger(__name__)


def send_price_alert(product: Product) -> None:
    price = format_money(product.current_cents, product.currency)
    target = format_money(product.target_cents, product.currency)

    message = EmailMessage()
    message["Subject"] = f"Ha bajado: {product.name}"
    message["From"] = settings.mail_from
    message["To"] = product.user.email
    message.set_content(
        f"{product.name} cuesta ahora {price}.\nTu precio objetivo era {target}.\n\n{product.url}\n"
    )

    if not settings.smtp_host:
        log.info("Correo simulado (sin SMTP):\n%s", message.get_content())
        return
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)
