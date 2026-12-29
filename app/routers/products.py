"""Portada, panel, detalle de producto y avisos."""

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app import demo_store, services
from app.analytics import Insight, analyze, daily_prices, discount
from app.models import Alert, User, Watch, now
from app.money import to_cents
from app.security import DB, CurrentUser, is_logged_in
from app.stores import StoreError
from app.web import templates, toast

router = APIRouter()


@dataclass(frozen=True)
class Card:
    """Lo que necesita una etiqueta para pintarse."""

    watch: Watch
    insight: Insight
    spark: list[int]

    @property
    def on_target(self) -> bool:
        return self.insight.current <= self.watch.target_cents


def make_cards(db: Session, watches: list[Watch]) -> list[Card]:
    today = now().date()
    history = services.load_history(db, [w.listing_id for w in watches])
    cards = []
    for watch in watches:
        points = history[watch.listing_id]
        insight = analyze(points, today) if points else services.get_insight(db, watch.listing)
        spark = daily_prices(points, today)[-90:] or [insight.current]
        cards.append(Card(watch, insight, spark))
    return cards


FILTERS: dict[str, tuple[str, Callable[[Card], bool]]] = {
    "todo": ("Todo", lambda c: True),
    "objetivo": ("En objetivo", lambda c: c.on_target),
    "rebajas": ("Rebajados", lambda c: c.insight.sale is not None),
    "falsas": (
        "Rebajas dudosas",
        lambda c: c.insight.sale is not None and c.insight.sale.kind in ("inflada", "exagerada"),
    ),
}
SORTS: dict[str, tuple[str, Callable[[Card], Any]]] = {
    "oportunidad": ("Mejor momento", lambda c: -c.insight.score),
    "cerca": (
        "Más cerca del objetivo",
        lambda c: discount(c.insight.current, c.watch.target_cents),
    ),
    "nuevo": ("Añadidos hace menos", lambda c: -c.watch.id),
    "nombre": ("Nombre", lambda c: c.watch.listing.name.lower()),
}


def own_watch(watch_id: int, db: DB, user: CurrentUser) -> Watch:
    """Busca solo entre lo que vigila el usuario: lo de otra persona da 404."""
    query = select(Watch).where(Watch.id == watch_id, Watch.user_id == user.id)
    watch = db.scalar(query)
    if watch is None:
        raise HTTPException(404, "Producto no encontrado")
    return watch


OwnWatch = Annotated[Watch, Depends(own_watch)]


def page_context(db: Session, user: User) -> dict[str, Any]:
    return {"user": user, "unread": services.unread_alerts(db, user)}


# --- Portada -------------------------------------------------------------------------


@router.get("/", response_model=None)
def landing(request: Request, db: DB) -> HTMLResponse | RedirectResponse:
    if is_logged_in(request, db):
        return RedirectResponse("/panel", status_code=303)
    today = now().date()
    examples = []
    for key in ("cafetera", "teclado", "auriculares"):
        # Cada ejemplo se enseña en su última rebaja, para que siempre haya algo que mirar.
        day = demo_store.last_sale_day(key, today)
        points = demo_store.history(key, day, 120)
        examples.append(
            {
                "key": key,
                "product": demo_store.DEMO_PRODUCTS[key],
                "insight": analyze(points, day),
                "before": points[-1].list_cents,
                "spark": [p.cents for p in points[-60:]],
            }
        )
    return templates.TemplateResponse(request, "landing.html", {"examples": examples})


@router.get("/demo/{key}.json")
def demo_history(key: str) -> dict[str, Any]:
    """Datos de la gráfica de la portada (tienda simulada)."""
    if key not in demo_store.DEMO_PRODUCTS:
        raise HTTPException(404)
    points = demo_store.history(key, now().date(), 120)
    return chart_data(demo_store.DEMO_PRODUCTS[key].name, "EUR", points)


def chart_data(name: str, currency: str, points: Any) -> dict[str, Any]:
    return {
        "name": name,
        "currency": currency,
        "points": [[int(p.checked_at.timestamp()), p.cents, p.list_cents] for p in points],
    }


# --- Panel ---------------------------------------------------------------------------


def show_panel(
    request: Request,
    db: Session,
    user: User,
    q: str = "",
    ver: str = "todo",
    orden: str = "oportunidad",
    error: str = "",
    url: str = "",
    target: str = "",
) -> HTMLResponse:
    query = (
        select(Watch)
        .where(Watch.user_id == user.id)
        .options(selectinload(Watch.listing))
        .order_by(Watch.id)
    )
    cards = make_cards(db, list(db.scalars(query)))
    ver = ver if ver in FILTERS else "todo"
    orden = orden if orden in SORTS else "oportunidad"
    words = q.lower().split()
    visible = [
        c
        for c in cards
        if FILTERS[ver][1](c) and all(w in c.watch.listing.name.lower() for w in words)
    ]
    visible.sort(key=SORTS[orden][1])
    context = page_context(db, user) | {
        "cards": visible,
        "total": len(cards),
        "counts": {key: sum(test(c) for c in cards) for key, (_, test) in FILTERS.items()},
        "best": min(cards, key=lambda c: -c.insight.score, default=None),
        "filters": FILTERS,
        "sorts": SORTS,
        "q": q,
        "ver": ver,
        "orden": orden,
        "demo_products": demo_store.DEMO_PRODUCTS,
        "watched_urls": {c.watch.listing.url for c in cards},
        "error": error,
        "url": url,
        "target": target,
    }
    # Al filtrar con HTMX solo hace falta el estante, no la página entera.
    partial = request.headers.get("HX-Target") == "shelf"
    template = "_shelf.html" if partial else "panel.html"
    return templates.TemplateResponse(
        request, template, context, status_code=422 if error else 200, headers={"Vary": "HX-Target"}
    )


@router.get("/panel")
def panel(
    request: Request,
    db: DB,
    user: CurrentUser,
    q: Annotated[str, Query(max_length=100)] = "",
    ver: str = "todo",
    orden: str = "oportunidad",
) -> HTMLResponse:
    return show_panel(request, db, user, q, ver, orden)


@router.post("/productos", response_model=None)
def create(
    request: Request,
    db: DB,
    user: CurrentUser,
    url: Annotated[str, Form(max_length=1000)],
    target: Annotated[str, Form(max_length=20)] = "",
) -> HTMLResponse | RedirectResponse:
    try:
        cents = to_cents(target) if target.strip() else None
        watch = services.add_watch(db, user, url, cents)
    except (StoreError, ValueError) as error:
        return show_panel(request, db, user, error=str(error), url=url, target=target)
    return RedirectResponse(f"/productos/{watch.id}", status_code=303)


# --- Detalle -------------------------------------------------------------------------


@router.get("/productos/{watch_id}")
def detail(request: Request, db: DB, user: CurrentUser, watch: OwnWatch) -> HTMLResponse:
    points = services.load_history(db, [watch.listing_id])[watch.listing_id]
    alerts = db.scalars(
        select(Alert).where(Alert.watch_id == watch.id).order_by(Alert.created_at.desc()).limit(5)
    )
    context = page_context(db, user) | {
        "watch": watch,
        "listing": watch.listing,
        "insight": services.get_insight(db, watch.listing),
        "points": points,
        "alerts": alerts.all(),
        "active_rules": {rule.kind for rule in watch.rules},
        "simulated": watch.listing.url.startswith(f"https://{demo_store.HOST}/"),
    }
    return templates.TemplateResponse(request, "product.html", context)


@router.get("/productos/{watch_id}/historico.json")
def history(db: DB, watch: OwnWatch) -> dict[str, Any]:
    points = services.load_history(db, [watch.listing_id])[watch.listing_id]
    return chart_data(watch.listing.name, watch.listing.currency, points)


@router.get("/productos/{watch_id}/historico.csv")
def history_csv(db: DB, watch: OwnWatch) -> Response:
    points = services.load_history(db, [watch.listing_id])[watch.listing_id]
    file = io.StringIO()
    writer = csv.writer(file)
    writer.writerow(["fecha_utc", "precio", "precio_anunciado_antes", "moneda"])
    for p in points:
        before = f"{p.list_cents / 100:.2f}" if p.list_cents else ""
        row = [p.checked_at.isoformat(), f"{p.cents / 100:.2f}", before, watch.listing.currency]
        writer.writerow(row)
    headers = {"Content-Disposition": f'attachment; filename="historico-{watch.id}.csv"'}
    return Response(file.getvalue(), media_type="text/csv", headers=headers)


@router.post("/productos/{watch_id}/comprobar")
def check(request: Request, db: DB, watch: OwnWatch) -> Response:
    listing = watch.listing
    before = listing.current_cents
    # Una consulta por minuto como mucho, aunque se pulse el botón sin parar.
    if now() - listing.last_checked_at > timedelta(minutes=1) or listing.last_error:
        services.check_listing(db, listing)
    if "HX-Request" not in request.headers:
        return RedirectResponse(f"/productos/{watch.id}", status_code=303)
    if listing.last_error:
        message = listing.last_error
    elif listing.current_cents == before:
        message = "Comprobado: el precio sigue igual"
    else:
        message = "¡Precio nuevo!"
    card = make_cards(db, [watch])[0]
    context = {"card": card, "unread": services.unread_alerts(db, watch.user), "oob": True}
    return toast(templates.TemplateResponse(request, "_tag.html", context), message)


@router.post("/productos/{watch_id}/objetivo")
def change_target(
    request: Request, db: DB, watch: OwnWatch, target: Annotated[str, Form(max_length=20)]
) -> Response:
    try:
        cents = to_cents(target)
    except ValueError as error:
        return toast(Response(status_code=422), str(error))
    alert = services.set_target(db, watch, cents)
    if "HX-Request" not in request.headers:
        return RedirectResponse(f"/productos/{watch.id}", status_code=303)
    context = {"unread": services.unread_alerts(db, watch.user), "oob": True}
    response = templates.TemplateResponse(request, "_badge.html", context)
    return toast(
        response, "¡Ya está a ese precio! Tienes un aviso" if alert else "Objetivo guardado"
    )


@router.post("/productos/{watch_id}/reglas")
def change_rules(
    request: Request, db: DB, watch: OwnWatch, kinds: Annotated[list[str] | None, Form()] = None
) -> Response:
    services.set_rules(db, watch, set(kinds or []))
    if "HX-Request" not in request.headers:
        return RedirectResponse(f"/productos/{watch.id}", status_code=303)
    return toast(Response(status_code=204), "Avisos guardados")


@router.post("/productos/{watch_id}/eliminar")
def delete(request: Request, db: DB, watch: OwnWatch) -> Response:
    # El histórico se conserva: es de la tienda, no de quien lo vigila.
    db.delete(watch)
    db.commit()
    if request.headers.get("HX-Request"):
        return toast(Response(), "Producto retirado")
    return RedirectResponse("/panel", status_code=303)


# --- Avisos --------------------------------------------------------------------------


@router.get("/avisos")
def alerts(request: Request, db: DB, user: CurrentUser) -> HTMLResponse:
    query = (
        select(Alert)
        .join(Watch)
        .where(Watch.user_id == user.id)
        .options(selectinload(Alert.watch).selectinload(Watch.listing))
        .order_by(Alert.created_at.desc(), Alert.id.desc())
        .limit(60)
    )
    context = page_context(db, user) | {"alerts": db.scalars(query).all()}
    return templates.TemplateResponse(request, "alerts.html", context)


@router.post("/avisos/leidos")
def mark_read(db: DB, user: CurrentUser) -> RedirectResponse:
    own = select(Watch.id).where(Watch.user_id == user.id)
    db.execute(
        update(Alert)
        .where(Alert.watch_id.in_(own), Alert.read_at.is_(None))
        .values(read_at=now())
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return RedirectResponse("/avisos", status_code=303)
