from app import seed
from app.config import settings
from app.models import Product, User
from tests.conftest import register


def test_reset_restores_demo_account_only(client, db):
    register(client)
    client.post("/productos", data={"url": "https://demo.local/teclado", "target": "40"})
    seed.seed(db)
    demo = db.query(User).filter_by(email=seed.EMAIL).one()
    demo_id = demo.id
    db.delete(demo.products[0])
    db.commit()
    db.refresh(demo)

    seed.seed(db)
    assert len(demo.products) == 3  # sin --reset no toca nada
    seed.seed(db, reset=True)
    assert demo.id == demo_id  # quien esté dentro no pierde la sesión
    assert len(demo.products) == 4
    assert db.query(Product).count() == 5  # el de la otra persona sigue ahí


def test_demo_login_button(client, db, monkeypatch):
    assert "cuenta de prueba" not in client.get("/entrar").text
    monkeypatch.setattr(settings, "demo_mode", True)
    assert "Entrar con la cuenta de prueba" in client.get("/entrar").text
    seed.seed(db)
    response = client.post("/entrar", data={"email": seed.EMAIL, "password": seed.PASSWORD})
    assert "Monitor de 24 pulgadas" in response.text
