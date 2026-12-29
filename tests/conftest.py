"""Piezas compartidas por los tests: base de datos en memoria y navegador simulado."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import stores
from app.db import Base, get_db
from app.main import app
from app.stores import ProductInfo

URL = "https://demo.local/teclado"


class FakeStore:
    """Sustituye a la tienda para decidir el precio en cada test."""

    def __init__(self):
        self.cents = 4500
        self.error = None

    def __call__(self, url):
        if self.error:
            raise self.error
        return ProductInfo("Teclado", self.cents, "EUR")


@pytest.fixture
def store(monkeypatch):
    fake = FakeStore()
    monkeypatch.setitem(stores.STORES, "demo.local", fake)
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
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


def register(client, email="ana@example.com"):
    return client.post("/registro", data={"email": email, "password": "secreta123"})
