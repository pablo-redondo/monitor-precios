"""Piezas compartidas por los tests: base de datos en memoria y navegador simulado."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import limits, stores
from app.db import Base, get_db
from app.main import app
from app.models import User
from app.stores import ProductInfo

URL = "https://tienda.example/teclado"
OTHER_URL = "https://tienda.example/raton"


class FakeStore:
    """Sustituye a la tienda para decidir el precio en cada test."""

    def __init__(self):
        self.cents = 4500
        self.list_cents = None
        self.since = None
        self.currency = "EUR"
        self.error = None
        self.calls = 0

    def __call__(self, url):
        self.calls += 1
        if self.error:
            raise self.error
        return ProductInfo("Teclado", self.cents, self.currency, self.list_cents, since=self.since)


@pytest.fixture
def store(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(stores, "fetch_product", fake)
    limits._events.clear()
    return fake


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(db, store):
    def new_session():
        # Como en producción: cada petición abre su propia sesión.
        with Session(db.get_bind(), expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = new_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(db):
    user = User(email="ana@example.com", password_hash="x")
    db.add(user)
    db.commit()
    return user


@dataclass(frozen=True)
class FakePoint:
    cents: int
    list_cents: int | None
    checked_at: datetime


def register(client, email="ana@example.com"):
    return client.post("/registro", data={"email": email, "password": "secreta123"})


START = datetime(2026, 1, 1, 8, tzinfo=UTC)


def series(*blocks):
    """series((40, 100), (5, 80, 100)) -> 40 días a 100 y 5 días a 80 con "antes 100"."""
    points = []
    for days, cents, *before in blocks:
        for _ in range(days):
            when = START + timedelta(days=len(points))
            points.append(FakePoint(cents, before[0] if before else None, when))
    return points
