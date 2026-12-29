"""Páginas de productos y la API JSON que alimenta la gráfica."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel
from sqlalchemy import select

from app import services
from app.models import PricePoint, Product
from app.money import to_cents
from app.security import DB, CurrentUser
from app.stores import DEMO_PRODUCTS, StoreError
from app.web import templates

router = APIRouter()
HISTORY_LIMIT = 500


def own_product(product_id: int, db: DB, user: CurrentUser) -> Product:
    """Busca el producto solo entre los del usuario: el de otra persona da 404."""
    query = select(Product).where(Product.id == product_id, Product.user_id == user.id)
    product = db.scalar(query)
    if product is None:
        raise HTTPException(404, "Producto no encontrado")
    return product


OwnProduct = Annotated[Product, Depends(own_product)]


def last_prices(db: DB, product: Product) -> list[PricePoint]:
    query = (
        select(PricePoint)
        .where(PricePoint.product_id == product.id)
        .order_by(PricePoint.checked_at.desc(), PricePoint.id.desc())
        .limit(HISTORY_LIMIT)
    )
    return list(db.scalars(query))[::-1]  # de más antiguo a más reciente


def show_home(
    request: Request, db: DB, user: CurrentUser, error: str = "", url: str = "", target: str = ""
) -> HTMLResponse:
    query = select(Product).where(Product.user_id == user.id).order_by(Product.id.desc())
    context = {
        "user": user,
        "products": db.scalars(query).all(),
        "demo_products": DEMO_PRODUCTS,
        "error": error,
        "url": url,
        "target": target,
    }
    return templates.TemplateResponse(
        request, "home.html", context, status_code=422 if error else 200
    )


@router.get("/")
def home(request: Request, db: DB, user: CurrentUser) -> HTMLResponse:
    return show_home(request, db, user)


@router.post("/productos", response_model=None)
def create(
    request: Request,
    db: DB,
    user: CurrentUser,
    url: Annotated[str, Form(max_length=1000)],
    target: Annotated[str, Form(max_length=20)],
) -> HTMLResponse | RedirectResponse:
    try:
        services.add_product(db, user, url, to_cents(target))
    except (StoreError, ValueError) as error:
        return show_home(request, db, user, str(error), url, target)
    return RedirectResponse("/", status_code=303)


@router.get("/productos/{product_id}")
def detail(request: Request, db: DB, user: CurrentUser, product: OwnProduct) -> HTMLResponse:
    context = {"user": user, "product": product, "prices": last_prices(db, product)}
    return templates.TemplateResponse(request, "product.html", context)


@router.post("/productos/{product_id}/comprobar", response_model=None)
def check(request: Request, db: DB, product: OwnProduct) -> HTMLResponse | RedirectResponse:
    services.check_product(db, product)
    if "HX-Request" in request.headers:
        # HTMX sustituye solo la tarjeta, sin recargar la página.
        return templates.TemplateResponse(request, "_card.html", {"product": product})
    return RedirectResponse(f"/productos/{product.id}", status_code=303)


@router.post("/productos/{product_id}/eliminar")
def delete(request: Request, db: DB, product: OwnProduct) -> Response:
    db.delete(product)
    db.commit()
    if "HX-Request" in request.headers:
        return Response()
    return RedirectResponse("/", status_code=303)


class PriceOut(BaseModel):
    checked_at: datetime
    cents: int


class HistoryOut(BaseModel):
    name: str
    currency: str
    target_cents: int
    prices: list[PriceOut]


@router.get("/api/productos/{product_id}/historico")
def history(db: DB, product: OwnProduct) -> HistoryOut:
    return HistoryOut(
        name=product.name,
        currency=product.currency,
        target_cents=product.target_cents,
        prices=[PriceOut(checked_at=p.checked_at, cents=p.cents) for p in last_prices(db, product)],
    )
