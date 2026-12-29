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


def current_user(request: Request, db: DB) -> User:
    user_id = request.session.get("user_id")
    user = db.get(User, user_id) if user_id is not None else None
    if user is None:
        raise NotLoggedIn
    return user


CurrentUser = Annotated[User, Depends(current_user)]
