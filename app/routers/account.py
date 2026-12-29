"""Ajustes: canales de aviso, tokens de la API y borrado de la cuenta."""

import hashlib
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from app.channels import DISCORD_WEBHOOK
from app.models import ApiToken, User
from app.routers.products import page_context
from app.security import DB, CurrentUser
from app.seed import EMAIL as DEMO_EMAIL
from app.web import templates

router = APIRouter(prefix="/ajustes")
MAX_TOKENS = 5


def not_demo(user: CurrentUser) -> User:
    """La cuenta de prueba la comparte todo el mundo: sus ajustes no se tocan."""
    if user.email == DEMO_EMAIL:
        raise HTTPException(403, "La cuenta de prueba no puede cambiar los ajustes")
    return user


Owner = Annotated[User, Depends(not_demo)]


def show(
    request: Request, db: DB, user: User, error: str = "", new_token: str = ""
) -> HTMLResponse:
    context = page_context(db, user) | {
        "is_demo": user.email == DEMO_EMAIL,
        "tokens": db.scalars(select(ApiToken).where(ApiToken.user_id == user.id)).all(),
        "error": error,
        "new_token": new_token,
    }
    return templates.TemplateResponse(
        request, "settings.html", context, status_code=422 if error else 200
    )


@router.get("")
def settings_page(request: Request, db: DB, user: CurrentUser) -> HTMLResponse:
    return show(request, db, user)


@router.post("/canales", response_model=None)
def channels(
    request: Request,
    db: DB,
    user: Owner,
    discord: Annotated[str, Form(max_length=300)] = "",
    email: Annotated[bool, Form()] = False,
) -> HTMLResponse | RedirectResponse:
    discord = discord.strip()
    if discord and not DISCORD_WEBHOOK.fullmatch(discord):
        message = "Eso no parece un webhook de Discord (https://discord.com/api/webhooks/…)"
        return show(request, db, user, message)
    user.discord_webhook = discord or None
    user.email_alerts = email
    db.commit()
    return RedirectResponse("/ajustes", status_code=303)


@router.post("/tokens")
def create_token(
    request: Request, db: DB, user: Owner, name: Annotated[str, Form(max_length=60)]
) -> HTMLResponse:
    if len(user.tokens) >= MAX_TOKENS:
        return show(request, db, user, f"Puedes tener {MAX_TOKENS} tokens como máximo")
    token = "mp_" + secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    db.add(ApiToken(user_id=user.id, name=name.strip() or "Sin nombre", token_hash=digest))
    db.commit()
    # Es la única vez que se puede ver: en la base de datos solo queda el hash.
    return show(request, db, user, new_token=token)


@router.post("/tokens/{token_id}/eliminar")
def delete_token(token_id: int, db: DB, user: Owner) -> RedirectResponse:
    token = db.scalar(select(ApiToken).where(ApiToken.id == token_id, ApiToken.user_id == user.id))
    if token is None:
        raise HTTPException(404, "Token no encontrado")
    db.delete(token)
    db.commit()
    return RedirectResponse("/ajustes", status_code=303)


@router.post("/cuenta/eliminar")
def delete_account(request: Request, db: DB, user: Owner) -> RedirectResponse:
    db.delete(user)
    db.commit()
    request.session.clear()
    return RedirectResponse("/", status_code=303)
