"""Contraseñas y usuario de la sesión."""

from typing import Annotated

from fastapi import Depends, Request
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User

password_hash = PasswordHash.recommended()  # Argon2
# Se compara contra este hash si el correo no existe, para tardar lo mismo en ambos casos
# y no revelar qué correos están registrados.
DUMMY_HASH = password_hash.hash("no-existe")

DB = Annotated[Session, Depends(get_db)]


class NotLoggedIn(Exception):
    pass


def session_user(request: Request, db: Session) -> User | None:
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id is not None else None


def is_logged_in(request: Request, db: Session) -> bool:
    return session_user(request, db) is not None


def current_user(request: Request, db: DB) -> User:
    user = session_user(request, db)
    if user is None:
        raise NotLoggedIn
    return user


CurrentUser = Annotated[User, Depends(current_user)]
