"""Tablas de la base de datos.

    User ──< Watch >── Listing ──< PricePoint
               │
               ├──< AlertRule
               └──< Alert ──< Delivery

Un Listing es la página de una tienda y se comparte: si cien personas vigilan la misma
URL, se consulta una sola vez. Lo personal (objetivo, reglas y avisos) cuelga de Watch.

Los precios se guardan en céntimos (enteros) porque los decimales en coma flotante
no son exactos: en Python, igual que en JavaScript, 0.1 + 0.2 != 0.3.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, false, true
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.db import Base


def now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """SQLite no guarda la zona horaria; aquí se la devolvemos al leer."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    email_alerts: Mapped[bool] = mapped_column(default=True)
    discord_webhook: Mapped[str | None] = mapped_column(String(300), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    watches: Mapped[list["Watch"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    tokens: Mapped[list["ApiToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Listing(Base):
    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)
    name: Mapped[str] = mapped_column(String(300))
    currency: Mapped[str] = mapped_column(String(3))
    current_cents: Mapped[int]
    # Precio "antes" que anuncia la tienda, tachado. None si no dice que esté rebajado.
    list_cents: Mapped[int | None] = mapped_column(default=None)
    last_checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    next_check_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, index=True)
    # server_default: así la migración puede rellenar las filas que ya existían.
    available: Mapped[bool] = mapped_column(default=True, server_default=true())
    image_url: Mapped[str | None] = mapped_column(String(500), default=None)
    gtin: Mapped[str | None] = mapped_column(String(13), default=None)
    failures: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(String(300), default=None)

    watches: Mapped[list["Watch"]] = relationship(back_populates="listing")
    prices: Mapped[list["PricePoint"]] = relationship(
        back_populates="listing",
        cascade="all, delete-orphan",
        order_by="PricePoint.checked_at, PricePoint.id",
    )


class PricePoint(Base):
    __tablename__ = "price_history"
    __table_args__ = (Index("ix_price_history_listing_date", "listing_id", "checked_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"))
    cents: Mapped[int]
    list_cents: Mapped[int | None] = mapped_column(default=None)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    # No lo vimos nosotros: la tienda dice que tenía este precio desde esa fecha.
    declared: Mapped[bool] = mapped_column(default=False, server_default=false())

    listing: Mapped[Listing] = relationship(back_populates="prices")


class Watch(Base):
    __tablename__ = "watches"
    __table_args__ = (UniqueConstraint("user_id", "listing_id", name="uq_watches_user_listing"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"), index=True)
    target_cents: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    user: Mapped[User] = relationship(back_populates="watches")
    listing: Mapped[Listing] = relationship(back_populates="watches")
    rules: Mapped[list["AlertRule"]] = relationship(
        back_populates="watch", cascade="all, delete-orphan", order_by="AlertRule.id"
    )
    alerts: Mapped[list["Alert"]] = relationship(
        back_populates="watch", cascade="all, delete-orphan"
    )


class AlertRule(Base):
    __tablename__ = "alert_rules"
    __table_args__ = (UniqueConstraint("watch_id", "kind", name="uq_alert_rules_watch_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    watch_id: Mapped[int] = mapped_column(ForeignKey("watches.id"))
    kind: Mapped[str] = mapped_column(String(20))
    # Una regla se "dispara" una vez y no vuelve a hacerlo hasta que deja de cumplirse.
    armed: Mapped[bool] = mapped_column(default=True)

    watch: Mapped[Watch] = relationship(back_populates="rules")


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    watch_id: Mapped[int] = mapped_column(ForeignKey("watches.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(String(300))
    cents: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)

    watch: Mapped[Watch] = relationship(back_populates="alerts")
    deliveries: Mapped[list["Delivery"]] = relationship(
        back_populates="alert", cascade="all, delete-orphan"
    )


class Delivery(Base):
    """Un envío pendiente de un aviso por un canal (patrón "transactional outbox")."""

    __tablename__ = "deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id"), index=True)
    channel: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending, sent, failed
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    alert: Mapped[Alert] = relationship(back_populates="deliveries")


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(60))
    # Solo guardamos el hash: si se filtrara la base de datos, los tokens no servirían.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)

    user: Mapped[User] = relationship(back_populates="tokens")
