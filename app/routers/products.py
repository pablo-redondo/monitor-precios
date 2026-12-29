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

from app import services
from app.analytics import Insight, analyze, discount
from app.catalog import CATALOG
from app.config import DEMO_EMAIL
from app.fetch import StoreError
from app.models import Alert, PricePoint, User, Watch, now
from app.money import to_cents
from app.security import DB, CurrentUser, is_logged_in
from app.stores import KNOWN_STORES, store_name
from app.tape import Tape, make_tape
from app.web import templates, toast

router = APIRouter()


@dataclass(frozen=True)
class Card:
    """Lo que necesita una etiqueta para pintarse."""

    watch: Watch
    insight: Insight
    tape: Tape
    moves: int  # precios distintos que ha tenido

    @property
    def on_target(self) -> bool:
        return self.insight.current <= self.watch.target_cents

    @property
    def store(self) -> str:
        return store_name(self.watch.listing.url)


def make_cards(db: Session, watches: list[Watch]) -> list[Card]:
    today = now().date()
    history = services.load_history(db, [w.listing_id for w in watches])
    cards = []
    for watch in watches:
        points = history[watch.listing_id]
        insight = analyze(points, today) if points else services.get_insight(db, watch.listing)
        listing = watch.listing
        latest = PricePoint(
            cents=listing.current_cents,
            list_cents=listing.list_cents,
            checked_at=listing.last_checked_at,
        )
        tape = make_tape(points or [latest], now())
        cards.append(Card(watch, insight, tape, len({p.cents for p in points})))
    return cards


FILTERS: dict[str, tuple[str, Callable[[Card], bool]]] = {
    "todo": ("Todo", lambda c: True),
    "objetivo": ("En objetivo", lambda c: c.on_target),
    "rebajas": ("Rebajados", lambda c: c.insight.sale is not None),
    "falsas": (
        "No tan rebajados",
        lambda c: (
            c.insight.sale is not None
            and c.insight.sale.kind in ("inflada", "exagerada", "permanente")
        ),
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
    query = (
        select(Watch)
        .join(User)
        .where(User.email == DEMO_EMAIL)
        .options(selectinload(Watch.listing))
        .order_by(Watch.id)
    )
    cards = make_cards(db, list(db.scalars(query)))
    context = {
        "examples": pick_examples(cards),
        "wall": pick_wall(cards),
        # En la gráfica grande, el producto cuyo precio más se ha movido.
        "featured": max(cards, key=lambda c: (c.moves, c.insight.days), default=None),
        "stores": KNOWN_STORES.values(),
    }
    return templates.TemplateResponse(request, "landing.html", context)


def pick_examples(cards: list[Card], total: int = 3) -> list[Card]:
    """Rebajas de ahora mismo, lo más variadas posible y con respuesta si la hay."""
    on_sale = [(c, c.insight.sale) for c in cards if c.insight.sale]
    known = [(c, sale) for c, sale in on_sale if sale.kind != "sin_datos"]
    chosen: dict[tuple[str, str, int], Card] = {}
    for card, sale in known:  # distintas en tienda y veredicto, o al menos en duración
        if len(chosen) < total - 1:
            chosen.setdefault((card.store, sale.kind, sale.days), card)
    for group in (on_sale, known):
        for card, _ in group:
            stores = {c.store for c in chosen.values()}
            new = card.store not in stores or group is known
            if len(chosen) < total and new and card not in chosen.values():
                chosen[card.store, "", card.watch.id] = card
    return list(chosen.values())


def pick_wall(cards: list[Card], total: int = 7) -> list[Card]:
    """Rebajas para la línea de tiempo de la portada, de la más antigua a la más reciente."""
    on_sale = [(c.insight.sale.days, c) for c in cards if c.insight.sale]
    return [card for _, card in sorted(on_sale, key=lambda item: -item[0])[:total]]


@router.get("/portada/{watch_id}.json")
def landing_history(watch_id: int, db: DB) -> dict[str, Any]:
    """Datos de la gráfica de la portada. Solo sirve lo que vigila la cuenta de prueba."""
    query = select(Watch).join(User).where(Watch.id == watch_id, User.email == DEMO_EMAIL)
    watch = db.scalar(query)
    if watch is None:
        raise HTTPException(404)
    points = services.load_history(db, [watch.listing_id])[watch.listing_id]
    return chart_data(watch.listing.name, watch.listing.currency, points)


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
        if FILTERS[ver][1](c)
        and all(w in f"{c.watch.listing.name} {c.store}".lower() for w in words)
    ]
    visible.sort(key=SORTS[orden][1])
    watched = {c.watch.listing.url for c in cards}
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
        "suggestions": [s for s in CATALOG if s.url not in watched],
        "stores": KNOWN_STORES.values(),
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
        "declared": next((p for p in points if p.declared), None),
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
    writer.writerow(["fecha_utc", "precio", "precio_anunciado_antes", "moneda", "origen"])
    for p in points:
        before = f"{p.list_cents / 100:.2f}" if p.list_cents else ""
        source = "declarado por la tienda" if p.declared else "consultado"
        price = f"{p.cents / 100:.2f}"
        row = [p.checked_at.isoformat(), price, before, watch.listing.currency, source]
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
