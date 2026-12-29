"""Canales por los que sale un aviso: correo y Discord."""

import logging
import re
import smtplib
from collections.abc import Callable
from email.message import EmailMessage

import httpx

from app.config import settings
from app.models import Alert

log = logging.getLogger(__name__)

# Solo aceptamos webhooks de Discord: una URL libre permitiría usar el servidor para
# atacar direcciones internas (SSRF).
DISCORD_WEBHOOK = re.compile(r"https://discord(?:app)?\.com/api/webhooks/\d+/[\w-]+")


class DeliveryError(Exception):
    """El envío ha fallado y conviene reintentarlo."""


def send_email(alert: Alert) -> None:
    listing = alert.watch.listing
    message = EmailMessage()
    message["Subject"] = f"{listing.name}: {alert.message}"
    message["From"] = settings.mail_from
    message["To"] = alert.watch.user.email
    message.set_content(f"{listing.name}\n{alert.message}.\n\n{listing.url}\n")

    if not settings.smtp_host:
        log.info("Correo simulado (sin SMTP): %s", message["Subject"])
        return
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        # Solo el tipo: el texto del error puede llevar el correo del usuario.
        raise DeliveryError(type(error).__name__) from None


def send_discord(alert: Alert) -> None:
    webhook = alert.watch.user.discord_webhook
    if not webhook:  # lo quitó después de crearse el aviso
        return
    listing = alert.watch.listing
    body = {
        "embeds": [
            {
                "title": listing.name[:256],
                "url": listing.url,
                "description": alert.message,
                "color": 0xFF5A1F,
            }
        ],
        "allowed_mentions": {"parse": []},
    }
    try:
        response = httpx.post(webhook, json=body, timeout=10)
    except httpx.HTTPError as error:
        raise DeliveryError(type(error).__name__) from None
    if response.status_code >= 300:
        raise DeliveryError(f"Discord respondió {response.status_code}")


CHANNELS: dict[str, Callable[[Alert], None]] = {"email": send_email, "discord": send_discord}
