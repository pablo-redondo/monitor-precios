from app.models import PricePoint, Product
from tests.conftest import URL, register


def add(client, url=URL, target="40"):
    return client.post("/productos", data={"url": url, "target": target})


def test_requires_login(client):
    response = client.get("/", follow_redirects=False)
    assert response.headers["location"] == "/entrar"
    assert client.get("/api/productos/1/historico").status_code == 401


def test_register_logout_and_login(client):
    assert "Tus productos" in register(client).text
    client.post("/salir")
    assert "Entrar" in client.get("/").text
    wrong = client.post("/entrar", data={"email": "ana@example.com", "password": "mala"})
    assert wrong.status_code == 401
    right = client.post("/entrar", data={"email": "ANA@example.com", "password": "secreta123"})
    assert "Tus productos" in right.text


def test_register_validations(client):
    assert register(client, "no-es-correo").status_code == 422
    short = client.post("/registro", data={"email": "a@example.com", "password": "corta"})
    assert short.status_code == 422
    register(client)
    assert register(client).status_code == 409


def test_add_product_and_history(client):
    register(client)
    assert "45,00 €" in add(client).text
    history = client.get("/api/productos/1/historico").json()
    assert history["target_cents"] == 4000
    assert [p["cents"] for p in history["prices"]] == [4500]
    assert client.get("/productos/1").status_code == 200


def test_add_product_errors(client):
    register(client)
    assert "Tienda no compatible" in add(client, "https://example.com/x").text
    assert "precio válido" in add(client, target="barato").text
    add(client)
    assert "Ya estás vigilando" in add(client).text


def test_check_returns_only_the_card_with_htmx(client, store):
    register(client)
    add(client)
    store.cents = 3500
    response = client.post("/productos/1/comprobar", headers={"HX-Request": "true"})
    assert "35,00 €" in response.text and "A buen precio" in response.text
    assert "<html" not in response.text


def test_users_cannot_touch_other_products(client):
    register(client)
    add(client)
    client.post("/salir")
    register(client, "luis@example.com")
    assert client.get("/productos/1").status_code == 404
    assert client.get("/api/productos/1/historico").status_code == 404
    assert client.post("/productos/1/comprobar").status_code == 404
    assert client.post("/productos/1/eliminar").status_code == 404


def test_delete_removes_history(client, db):
    register(client)
    add(client)
    client.post("/productos/1/eliminar")
    assert db.query(Product).count() == 0
    assert db.query(PricePoint).count() == 0


def test_health(client):
    assert client.get("/salud").json() == {"status": "ok"}
