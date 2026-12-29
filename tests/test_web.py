import re

from app.models import Alert, ApiToken, Listing, User, Watch, now
from tests.conftest import OTHER_URL, URL, register

HTMX = {"HX-Request": "true"}


def add(client, url=URL, target="40"):
    return client.post("/productos", data={"url": url, "target": target})


def test_landing_without_demo_account(client):
    page = client.get("/").text
    assert "¿De verdad está rebajado?" in page
    assert 'property="og:image"' in page and client.get("/static/portada.png").status_code == 200
    assert client.get("/portada/1.json").status_code == 404


def test_requires_login(client):
    for path in ("/panel", "/avisos", "/ajustes", "/productos/1"):
        assert client.get(path, follow_redirects=False).headers["location"] == "/entrar"


def test_register_logout_and_login(client):
    assert "Tus productos" in register(client).text
    client.post("/salir")
    assert "¿De verdad" in client.get("/").text
    wrong = client.post("/entrar", data={"email": "ana@example.com", "password": "mala"})
    assert wrong.status_code == 401
    right = client.post("/entrar", data={"email": "ANA@example.com", "password": "secreta123"})
    assert "Tus productos" in right.text


def test_pasted_link_survives_registration(client, store):
    link = f"{OTHER_URL}?color=rojo&talla=m"
    form = client.get("/registro", params={"url": link}).text
    assert "color=rojo&amp;talla=m" in form and "/entrar?url=https%3A" in form.replace("%2F", "/")
    failed = client.post("/registro", data={"email": "mal", "password": "x", "url": link})
    assert failed.status_code == 422 and "color=rojo&amp;talla=m" in failed.text
    data = {"email": "ana@example.com", "password": "secreta123", "url": link}
    panel = client.post("/registro", data=data)
    assert panel.url.path == "/panel" and panel.url.params["url"] == link
    assert "color=rojo&amp;talla=m" in panel.text
    client.post("/salir")
    assert client.post("/entrar", data=data).url.params["url"] == link
    # Abrir el panel con un enlace solo rellena el formulario: no consulta la tienda.
    assert store.calls == 0


def test_register_validations(client):
    assert register(client, "no-es-correo").status_code == 422
    short = client.post("/registro", data={"email": "a@example.com", "password": "corta"})
    assert short.status_code == 422
    register(client)
    assert register(client).status_code == 409


def test_add_product_errors(client):
    register(client)
    assert "dirección completa" in add(client, "http://127.0.0.1/admin").text
    assert "precio válido" in add(client, target="barato").text
    assert "Teclado" in add(client).text
    assert "Ya estás vigilando" in add(client).text


def test_panel_search_and_filters(client, db):
    register(client)
    add(client)
    add(client, OTHER_URL, target="99")
    db.query(Listing).filter_by(url=OTHER_URL).update({"name": "Ratón"})
    db.commit()

    def names(query):
        page = client.get(f"/panel?{query}", headers=HTMX | {"HX-Target": "shelf"}).text
        assert "<html" not in page
        return re.findall(r'<h2><a href="[^"]+">([^<]+)', page)

    assert names("orden=nombre") == ["Ratón", "Teclado"]
    assert names("q=TECLA") == ["Teclado"]
    assert names("ver=objetivo") == ["Ratón"]
    assert names("ver=rebajas") == []
    assert len(names("ver=inventado&orden=inventado")) == 2


def test_check_updates_the_tag_at_most_once_a_minute(client, db, store):
    register(client)
    add(client)
    store.cents = 3500
    again = client.post("/productos/1/comprobar", headers=HTMX)
    assert store.calls == 1 and "sigue igual" in again.headers["HX-Trigger"]

    db.query(Listing).one().last_checked_at = now().replace(year=2025)
    db.commit()
    page = client.post("/productos/1/comprobar", headers=HTMX)
    assert "35,00 €" in page.text and "<html" not in page.text
    assert 'id="badge"' in page.text


def test_target_and_rules(client, db):
    register(client)
    add(client)
    response = client.post("/productos/1/objetivo", data={"target": "50"}, headers=HTMX)
    assert "Tienes un aviso" in response.headers["HX-Trigger"]
    bad = client.post("/productos/1/objetivo", data={"target": "x"}, headers=HTMX)
    assert bad.status_code == 422

    client.post("/productos/1/reglas", data={"kinds": ["record", "inventada"]}, headers=HTMX)
    assert [r.kind for r in db.query(Watch).one().rules] == ["record"]

    assert 'class="new"' in client.get("/avisos").text
    client.post("/avisos/leidos")
    assert 'class="new"' not in client.get("/avisos").text


def test_csv(client):
    register(client)
    add(client)
    lines = client.get("/productos/1/historico.csv").text.splitlines()
    assert lines[0].startswith("fecha_utc,precio")
    assert ",45.00,,EUR" in lines[1]


def test_users_cannot_touch_other_products(client):
    register(client)
    add(client)
    client.post("/salir")
    register(client, "luis@example.com")
    for path in ("", "/historico.json", "/historico.csv"):
        assert client.get(f"/productos/1{path}").status_code == 404
    for action in ("comprobar", "eliminar", "reglas"):
        assert client.post(f"/productos/1/{action}").status_code == 404
    assert client.post("/productos/1/objetivo", data={"target": "1"}).status_code == 404


def test_delete_account_removes_everything_personal(client, db):
    register(client)
    add(client)
    client.post("/productos/1/objetivo", data={"target": "50"})
    client.post("/ajustes/tokens", data={"name": "script"})
    client.post("/ajustes/cuenta/eliminar")
    for table in (User, Watch, Alert, ApiToken):
        assert db.query(table).count() == 0
    assert client.get("/panel", follow_redirects=False).status_code == 303


def test_discord_webhook_must_be_from_discord(client, db):
    register(client)
    for bad in ("http://localhost/", "https://discord.com.evil.com/api/webhooks/1/a"):
        assert client.post("/ajustes/canales", data={"discord": bad}).status_code == 422
    good = "https://discord.com/api/webhooks/123/abc-DEF_1"
    client.post("/ajustes/canales", data={"discord": good})
    user = db.query(User).one()
    assert (user.discord_webhook, user.email_alerts) == (good, False)


def test_every_answer_is_signed_for_the_edge_worker(client):
    for path in ("/", "/static/icon.svg", "/no-existe", "/api/v1/products"):
        assert client.get(path).headers["x-app"] == "monitor-precios"


def test_static_files_are_revalidated(client):
    first = client.get("/static/style.css")
    assert first.headers["cache-control"] == "no-cache"
    again = client.get("/static/style.css", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


def test_every_linked_icon_exists(client):
    paths = re.findall(r'href="(/static/[^"]+)"', client.get("/").text)
    manifest = client.get("/static/site.webmanifest").json()
    paths += [f"/static/{icon['src']}" for icon in manifest["icons"]]
    assert "/static/apple-touch-icon.png" in paths
    assert all(client.get(path).status_code == 200 for path in paths)


def test_security_headers(client):
    assert "default-src 'self'" in client.get("/").headers["content-security-policy"]
    assert client.get("/docs").status_code == 200


def test_not_found_page(client):
    assert "Aquí no hay nada" in client.get("/no-existe").text
    assert client.get("/api/v1/no-existe").json() == {"detail": "Not Found"}


def test_health(client):
    assert client.get("/salud").json() == {"status": "ok"}
