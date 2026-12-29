"""Registro, entrada y salida."""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import User
from app.security import DB, DUMMY_HASH, password_hash
from app.web import templates

router = APIRouter()
email_adapter: TypeAdapter[str] = TypeAdapter(EmailStr)

EmailField = Annotated[str, Form(max_length=254)]
PasswordField = Annotated[str, Form(max_length=128)]


def show_form(
    request: Request, mode: str, error: str = "", email: str = "", status: int = 200
) -> HTMLResponse:
    context = {"mode": mode, "error": error, "email": email}
    return templates.TemplateResponse(request, "auth.html", context, status_code=status)


def log_in(request: Request, user: User) -> RedirectResponse:
    request.session.clear()
    request.session["user_id"] = user.id
    # 303: el navegador pide la página siguiente con GET y recargar no reenvía el formulario.
    return RedirectResponse("/", status_code=303)


@router.get("/registro")
def register_form(request: Request) -> HTMLResponse:
    return show_form(request, "registro")


@router.post("/registro", response_model=None)
def register(
    request: Request, db: DB, email: EmailField, password: PasswordField
) -> HTMLResponse | RedirectResponse:
    try:
        email = email_adapter.validate_python(email.strip()).lower()
    except ValidationError:
        return show_form(request, "registro", "El correo no es válido", email, 422)
    if len(password) < 8:
        message = "La contraseña necesita al menos 8 caracteres"
        return show_form(request, "registro", message, email, 422)

    user = User(email=email, password_hash=password_hash.hash(password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return show_form(request, "registro", "Ya existe una cuenta con ese correo", email, 409)
    return log_in(request, user)


@router.get("/entrar")
def login_form(request: Request) -> HTMLResponse:
    return show_form(request, "entrar")


@router.post("/entrar", response_model=None)
def login(
    request: Request, db: DB, email: EmailField, password: PasswordField
) -> HTMLResponse | RedirectResponse:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    valid = password_hash.verify(password, user.password_hash if user else DUMMY_HASH)
    if user is None or not valid:
        return show_form(request, "entrar", "Correo o contraseña incorrectos", email, 401)
    return log_in(request, user)


@router.post("/salir")
def logout(request: Request) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse("/entrar", status_code=303)
