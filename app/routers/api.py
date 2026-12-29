"""API REST. La documentación interactiva está en /docs."""

import hashlib
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import services
from app.analytics import AdviceKind, SaleKind
from app.fetch import StoreError
from app.models import ApiToken, User, Watch, now
from app.security import DB

router = APIRouter(prefix="/api/v1", tags=["Productos"])
bearer = HTTPBearer(auto_error=False, description="Token creado en Ajustes")


def token_user(
    db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> User:
    if credentials is not None:
        digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
        token = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest))
        if token is not None:
            token.last_used_at = now()
            db.commit()
            return token.user
    raise HTTPException(401, "Token no válido", headers={"WWW-Authenticate": "Bearer"})


ApiUser = Annotated[User, Depends(token_user)]


class SaleOut(BaseModel):
    verdict: SaleKind
    claimed_percent: float = Field(description="Descuento que anuncia la tienda")
    real_percent: float = Field(description="Descuento frente al mínimo de los 30 días previos")
    reference_cents: int
    days: int = Field(description="Días que lleva con este mismo precio rebajado")


class WatchOut(BaseModel):
    id: int
    name: str
    url: str
    currency: str
    current_cents: int
    list_cents: int | None = Field(description="Precio tachado que anuncia la tienda")
    available: bool
    image_url: str | None
    gtin: str | None = Field(description="Código de barras (EAN), si la tienda lo publica")
    target_cents: int
    typical_cents: int
    lowest_cents: int
    score: int = Field(description="Porcentaje de días en los que estuvo más caro que ahora")
    advice: AdviceKind
    sale: SaleOut | None
    expected_drop: date | None
    last_checked_at: datetime


class WatchIn(BaseModel):
    url: str = Field(max_length=1000, examples=["https://store.steampowered.com/app/1245620/"])
    target_cents: int | None = Field(
        None, gt=0, le=100_000_000, description="Si falta, se propone uno a partir del histórico"
    )


class PriceOut(BaseModel):
    checked_at: datetime
    cents: int
    list_cents: int | None
    declared: bool = Field(description="Dato que da la tienda, no una consulta nuestra")


def to_out(db: DB, watch: Watch) -> WatchOut:
    listing, insight = watch.listing, services.get_insight(db, watch.listing)
    sale = insight.sale
    return WatchOut(
        id=watch.id,
        name=listing.name,
        url=listing.url,
        currency=listing.currency,
        current_cents=listing.current_cents,
        list_cents=listing.list_cents,
        available=listing.available,
        image_url=listing.image_url,
        gtin=listing.gtin,
        target_cents=watch.target_cents,
        typical_cents=insight.typical,
        lowest_cents=insight.low,
        score=insight.score,
        advice=insight.advice.kind,
        sale=SaleOut(
            verdict=sale.kind,
            claimed_percent=round(sale.claimed, 1),
            real_percent=round(sale.real, 1),
            reference_cents=sale.reference_cents,
            days=sale.days,
        )
        if sale
        else None,
        expected_drop=insight.next_drop,
        last_checked_at=listing.last_checked_at,
    )


def own_watch(watch_id: int, db: DB, user: ApiUser) -> Watch:
    watch = db.scalar(select(Watch).where(Watch.id == watch_id, Watch.user_id == user.id))
    if watch is None:
        raise HTTPException(404, "Producto no encontrado")
    return watch


ApiWatch = Annotated[Watch, Depends(own_watch)]


@router.get("/products", summary="Lista tus productos")
def list_products(db: DB, user: ApiUser) -> list[WatchOut]:
    query = select(Watch).where(Watch.user_id == user.id).order_by(Watch.id)
    return [to_out(db, watch) for watch in db.scalars(query)]


@router.post("/products", status_code=201, summary="Empieza a vigilar un producto")
def create_product(db: DB, user: ApiUser, data: WatchIn) -> WatchOut:
    try:
        return to_out(db, services.add_watch(db, user, data.url, data.target_cents))
    except StoreError as error:
        raise HTTPException(422, str(error)) from None


@router.get("/products/{watch_id}", summary="Un producto con su análisis")
def get_product(db: DB, watch: ApiWatch) -> WatchOut:
    return to_out(db, watch)


@router.get("/products/{watch_id}/prices", summary="Histórico del último año")
def get_prices(db: DB, watch: ApiWatch) -> list[PriceOut]:
    points = services.load_history(db, [watch.listing_id])[watch.listing_id]
    return [PriceOut.model_validate(p, from_attributes=True) for p in points]


@router.delete("/products/{watch_id}", status_code=204, summary="Deja de vigilarlo")
def delete_product(db: DB, watch: ApiWatch) -> None:
    db.delete(watch)
    db.commit()
