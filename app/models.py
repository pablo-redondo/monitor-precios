"""Tablas de la base de datos.

Los precios se guardan en céntimos (enteros) porque los decimales en coma flotante
no son exactos: en Python, igual que en JavaScript, 0.1 + 0.2 != 0.3.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint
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
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    products: Mapped[list["Product"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("user_id", "url", name="uq_products_user_url"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    url: Mapped[str] = mapped_column(String(500))
    name: Mapped[str] = mapped_column(String(300))
    currency: Mapped[str] = mapped_column(String(3))
    current_cents: Mapped[int]
    target_cents: Mapped[int]
    # True cuando ya se avisó de esta bajada: evita mandar un correo en cada comprobación.
    alerted: Mapped[bool] = mapped_column(default=False)
    last_checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    last_error: Mapped[str | None] = mapped_column(String(300), default=None)

    user: Mapped[User] = relationship(back_populates="products")
    prices: Mapped[list["PricePoint"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="PricePoint.checked_at",
    )

    @property
    def on_target(self) -> bool:
        return self.current_cents <= self.target_cents


class PricePoint(Base):
    __tablename__ = "price_points"
    __table_args__ = (Index("ix_price_points_product_date", "product_id", "checked_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    cents: Mapped[int]
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    product: Mapped[Product] = relationship(back_populates="prices")
