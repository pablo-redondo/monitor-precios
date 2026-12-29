import httpx
import pytest

from app import stores
from app.stores import StoreError, normalize_url, parse_books

# Misma estructura que una página de producto de books.toscrape.com.
BOOK = """<article><div class="product_main"><h1>A Light in the Attic</h1>
<p class="price_color">£51.77</p></div></article>""".encode()


def test_parse_books():
    info = parse_books(BOOK)
    assert (info.name, info.cents, info.currency) == ("A Light in the Attic", 5177, "GBP")


def test_parse_books_without_price():
    with pytest.raises(StoreError):
        parse_books(b"<h1>Portada</h1>")


def test_normalize_url_removes_extras():
    assert normalize_url("http://demo.local/teclado?utm=x#a") == "https://demo.local/teclado"


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data",
        "https://demo.local.evil.com/teclado",
        "https://demo.local@evil.com/teclado",
        "https://demo.local:8080/teclado",
        "file:///etc/passwd",
        "http://[mal",
        "no es una url",
    ],
)
def test_normalize_url_blocks_other_hosts(url):
    with pytest.raises(StoreError):
        normalize_url(url)


def fake_responses(monkeypatch, *results):
    """Cada llamada a httpx.get devuelve (o lanza) el siguiente resultado."""
    pending = list(results)

    def get(url, **kwargs):
        result = pending.pop(0)
        if isinstance(result, Exception):
            raise result
        return httpx.Response(result, content=BOOK)

    monkeypatch.setattr(stores.httpx, "get", get)
    monkeypatch.setattr(stores.time, "sleep", lambda seconds: None)
    return pending


def test_download_retries_temporary_failures(monkeypatch):
    fake_responses(monkeypatch, httpx.ConnectError("caída"), 503, 200)
    assert stores.download("https://books.toscrape.com/x") == BOOK


def test_download_does_not_retry_404(monkeypatch):
    pending = fake_responses(monkeypatch, 404, 200)
    with pytest.raises(StoreError, match="404"):
        stores.download("https://books.toscrape.com/x")
    assert pending == [200]


def test_download_gives_up(monkeypatch):
    fake_responses(monkeypatch, 500, 500, 500)
    with pytest.raises(StoreError):
        stores.download("https://books.toscrape.com/x")
