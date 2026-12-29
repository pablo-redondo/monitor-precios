import re

import pytest

from app.models import ApiToken
from tests.conftest import OTHER_URL, URL, register


@pytest.fixture
def token(client):
    register(client)
    page = client.post("/ajustes/tokens", data={"name": "script"}).text
    value = re.search(r"mp_[\w-]+", page).group()
    client.cookies.clear()  # la API no debe depender de la sesión
    return {"Authorization": f"Bearer {value}"}


def test_requires_valid_token(client, token):
    assert client.get("/api/v1/products").status_code == 401
    bad = {"Authorization": "Bearer mp_falso"}
    assert client.get("/api/v1/products", headers=bad).status_code == 401
    assert client.get("/api/v1/products", headers=token).json() == []


def test_only_the_hash_is_stored(client, db, token):
    value = token["Authorization"].removeprefix("Bearer ")
    assert value not in db.query(ApiToken).one().token_hash


def test_product_lifecycle(client, token):
    created = client.post("/api/v1/products", json={"url": URL}, headers=token)
    assert created.status_code == 201
    product = created.json()
    assert (product["current_cents"], product["target_cents"]) == (4500, 4050)
    assert product["advice"] == "sin_datos"

    path = f"/api/v1/products/{product['id']}"
    assert client.get(path, headers=token).json()["url"] == URL
    assert client.get(f"{path}/prices", headers=token).json()[0]["cents"] == 4500
    assert client.delete(path, headers=token).status_code == 204
    assert client.get(path, headers=token).status_code == 404


def test_validation(client, token):
    bad_store = client.post("/api/v1/products", json={"url": "https://localhost/x"}, headers=token)
    assert bad_store.status_code == 422
    bad_target = {"url": OTHER_URL, "target_cents": -1}
    assert client.post("/api/v1/products", json=bad_target, headers=token).status_code == 422


def test_other_users_products_are_hidden(client, token):
    register(client, "luis@example.com")
    client.post("/productos", data={"url": URL, "target": "40"})
    assert client.get("/api/v1/products/1", headers=token).status_code == 404
