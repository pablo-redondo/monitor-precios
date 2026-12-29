"""El lector de tiendas, con recortes que imitan lo que publica cada tipo de web."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from app import fetch, stores
from app.fetch import Page, StoreError
from app.stores import normalize_url, parse_product, to_minor_units

URL = "https://tienda.example/p/1"


def page(*blocks, head=""):
    scripts = "".join(
        f'<script type="application/ld+json">{b if isinstance(b, str) else json.dumps(b)}</script>'
        for b in blocks
    )
    return f"<html><head><title>Título</title>{head}{scripts}</head></html>".encode()


def product(**extra):
    offer = {"@type": "Offer", "price": "19.99", "priceCurrency": "EUR"}
    return {"@type": "Product", "name": "Mesa &amp; silla", "offers": offer} | extra


def test_simple_product():
    data = product(image=["/a.jpg"], gtin13="8436579117450")
    info = parse_product(page(data), URL)
    assert (info.name, info.cents, info.currency) == ("Mesa & silla", 1999, "EUR")
    assert info.image_url == "https://tienda.example/a.jpg"
    assert info.gtin == "8436579117450" and info.available


def test_struck_price_and_start_date():
    """Así lo publica IKEA: el precio va dentro de priceSpecification."""
    since = datetime.now(UTC).date() - timedelta(days=90)
    specs = [
        {"price": "184", "priceCurrency": "EUR", "validFrom": f"{since}Z"},
        {"price": "204", "priceType": "https://schema.org/StrikethroughPrice"},
    ]
    info = parse_product(page(product(offers={"@type": "Offer", "priceSpecification": specs})), URL)
    assert (info.cents, info.list_cents, info.since) == (18400, 20400, since)


def test_member_prices_do_not_count():
    offer = {
        "price": "69.99",
        "priceCurrency": "EUR",
        "priceSpecification": {"price": "54.99", "validForMemberTier": {"name": "Family"}},
    }
    assert parse_product(page(product(offers=offer)), URL).cents == 6999


def test_name_in_another_block_with_the_same_id():
    """Así lo publica Casa del Libro, con "Price" en mayúscula."""
    book = {"@type": "Book", "@id": "x", "name": "Un libro", "image": {"contentUrl": "/l.jpg"}}
    offers = [{"@type": "Offer", "Price": "28.40", "priceCurrency": "EUR"}]
    sale = {"@type": ["Product", "Book"], "@id": "x", "offers": offers}
    info = parse_product(page([book, sale]), URL)
    assert (info.name, info.cents) == ("Un libro", 2840)
    assert info.image_url == "https://tienda.example/l.jpg"


def test_variant_from_the_address():
    def variant(number, price):
        offer = {"price": price, "priceCurrency": "EUR", "url": f"{URL}?variant={number}"}
        return {"@type": "Product", "name": f"Talla {number}", "offers": offer}

    group = {"@type": "ProductGroup", "hasVariant": [variant(1, 10), variant(2, 12.5)]}
    assert parse_product(page(group), URL).cents == 1000
    assert parse_product(page(group), f"{URL}?variant=2").cents == 1250


def test_meta_tags_when_there_is_no_structured_data():
    head = """<meta property="og:title" content="Lámpara | Tienda">
    <meta property="product:price:amount" content="1.299,00">
    <meta property="product:price:currency" content="EUR">"""
    info = parse_product(page("{json roto", head=head), URL)
    assert (info.name, info.cents) == ("Lámpara", 129900)


def test_out_of_stock_and_pages_without_price():
    offer = {"price": 5, "priceCurrency": "EUR", "availability": "https://schema.org/OutOfStock"}
    assert not parse_product(page(product(offers=offer)), URL).available
    with pytest.raises(StoreError, match="No encuentro el precio"):
        parse_product(page({"@type": "WebSite", "name": "Portada"}), URL)


@pytest.mark.parametrize(
    ("value", "cents"),
    [
        (19.9, 1990),
        (184, 18400),
        ("28.40", 2840),
        ("1.299,00 €", 129900),
        ("1,299.00", 129900),
        ("1.299", 129900),
        (19.989999, 1999),
        ("223.0", 22300),
        ("gratis", None),
        (0, None),
        (None, None),
    ],
)
def test_to_minor_units(value, cents):
    assert to_minor_units(value) == cents


def fake_web(monkeypatch, pages):
    def download(url):
        body = pages[url]
        return Page(url, 200, body if isinstance(body, bytes) else json.dumps(body).encode())

    monkeypatch.setattr(fetch, "download", download)


def test_shopify_adds_the_price_before(monkeypatch):
    url = "https://moda.example/products/jersey"
    data = {
        "title": "Jersey",
        "variants": [
            {"id": 1, "price": 14300, "compare_at_price": 17900, "available": False},
            {"id": 2, "price": 15000, "compare_at_price": None, "available": True},
        ],
    }
    html = page(product()) + b"cdn.shopify.com"
    fake_web(monkeypatch, {url: html, f"{url}?variant=2": html, f"{url}.js": data})
    info = stores.fetch_product(url)
    assert (info.cents, info.list_cents, info.available) == (14300, 17900, True)
    info = stores.fetch_product(f"{url}?variant=2")
    assert (info.cents, info.list_cents) == (15000, None)


def test_steam(monkeypatch):
    api = "https://store.steampowered.com/api/appdetails?appids={}&cc=es&l=spanish"
    price = {"currency": "EUR", "initial": 5999, "final": 3899}
    pages = {
        api.format(1): {"1": {"data": {"name": "Juego", "price_overview": price}}},
        api.format(2): {"2": {"data": {"name": "Gratis"}}},
        api.format(3): {"3": {"success": False}},
        api.format(4): {"otra": "cosa"},
    }
    fake_web(monkeypatch, pages)
    game = "https://store.steampowered.com/app/{}/"
    info = stores.fetch_product(game.format(1))
    assert (info.cents, info.list_cents) == (3899, 5999)
    for number, message in ((2, "gratis"), (3, "no encuentra"), (4, "No entiendo")):
        with pytest.raises(StoreError, match=message):
            stores.fetch_product(game.format(number))


def test_normalize_url():
    assert (
        normalize_url("http://a.example/p?utm_source=x&talla=m#b") == "https://a.example/p?talla=m"
    )
    assert normalize_url("a.example/p") == "https://a.example/p"
    steam = "https://store.steampowered.com/app/1245620"
    assert normalize_url(f"{steam}/ELDEN_RING/?l=spanish") == f"{steam}/"
    with pytest.raises(StoreError, match="Steam"):
        normalize_url("https://store.steampowered.com/bundle/1")
