"""De la dirección de un producto a su nombre, precio, foto y precio "antes".

La mayoría de tiendas describen sus productos con el vocabulario de schema.org para salir
en Google. Leyendo esos datos sirve cualquiera de ellas, sin escribir código para cada una
y sin depender de su diseño. Solo hay casos especiales donde ganamos algo:

- Steam: tiene una API que da el precio y el descuento.
- Shopify: su JSON incluye el precio "antes", que la página no siempre publica.
"""

import html
import json
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from app import fetch
from app.fetch import StoreError

log = logging.getLogger(__name__)

STEAM = "store.steampowered.com"
# Tiendas probadas a mano. Otras también pueden funcionar.
KNOWN_STORES = {
    "www.ikea.com": "IKEA",
    STEAM: "Steam",
    "www.casadellibro.com": "Casa del Libro",
    "www.hawkersco.com": "Hawkers",
    "pompeiibrand.com": "Pompeii",
    "nude-project.com": "Nude Project",
}
TRACKING = re.compile(r"utm_|gclid|gad_|fbclid|msclkid|srsltid|mc_|_gl$|ref$|_pos$|_sid$|_ss$")
OLD_PRICE = re.compile(r"(Strikethrough|List|SRP|MSRP|Regular)(Price)?$")


@dataclass(frozen=True)
class ProductInfo:
    name: str
    cents: int
    currency: str
    list_cents: int | None = None  # precio "antes" que anuncia la tienda
    image_url: str | None = None
    gtin: str | None = None  # código de barras (EAN)
    available: bool = True
    since: date | None = None  # desde cuándo dice la tienda que tiene este precio


def normalize_url(url: str) -> str:
    """Quita lo que sobra, para que un mismo producto tenga siempre la misma dirección."""
    url = url.strip()
    if url.startswith("http://"):
        url = "https://" + url.removeprefix("http://")
    elif "://" not in url:
        url = "https://" + url
    host = fetch.check_url(url)
    parts = urlsplit(url)
    path = parts.path or "/"
    if host == STEAM:
        match = re.match(r"/app/(\d+)", path)
        if match is None:
            raise StoreError("De Steam solo puedo seguir juegos: usa una dirección /app/…")
        return f"https://{STEAM}/app/{match[1]}/"
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not TRACKING.match(k)])
    clean = f"https://{host}{path}" + (f"?{query}" if query else "")
    if len(clean) > 500:
        raise StoreError("La dirección es demasiado larga")
    return clean


def store_name(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return KNOWN_STORES.get(host, host.removeprefix("www."))


def fetch_product(url: str) -> ProductInfo:
    try:
        return read_product(normalize_url(url))
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        # Cada web es un mundo: un formato inesperado no debe tirar la aplicación.
        log.warning("Respuesta inesperada de %s: %r", url, error)
        raise StoreError("No entiendo la respuesta de esa tienda") from None


def read_product(url: str) -> ProductInfo:
    if urlsplit(url).hostname == STEAM:
        return steam_product(url)
    page = fetch.download(url)
    info = parse_product(page.body, page.url)
    if b"cdn.shopify" in page.body and "/products/" in page.url:
        return add_shopify_data(info, page.url)
    return info


# --- Lector general: schema.org ------------------------------------------------------


def to_minor_units(value: Any) -> int | None:
    """Convierte en céntimos lo que publique la tienda: 19.9, "1.299,00", "1,299.00"..."""
    text = re.sub(r"[^\d.,]", "", str(value)).strip(".,")
    if not text:
        return None
    match = re.search(r"[.,](\d{1,2})$", text) or (
        # Un número (no un texto) con más de dos decimales: 19.9900 o 19.989999
        re.search(r"\.(\d{3,})$", text) if isinstance(value, float) or "0000" in text else None
    )
    whole = re.sub(r"\D", "", text[: match.start()] if match else text)
    decimals = f"0.{match[1]}" if match else "0"
    cents = int(whole or 0) * 100 + round(float(decimals) * 100)
    return cents if 0 < cents <= 100_000_000 else None


def walk(node: Any) -> Iterator[dict[str, Any]]:
    """Recorre todos los objetos de un JSON, estén donde estén."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [] if value is None else [value]


def structured_data(soup: BeautifulSoup) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            nodes += walk(json.loads(script.string or "", strict=False))
        except ValueError:
            continue  # hay tiendas que publican JSON roto; quizá otro bloque sirva
    return nodes


def parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


@dataclass(frozen=True)
class Offer:
    cents: int
    currency: str
    list_cents: int | None
    available: bool
    since: date | None


def read_offer(offer: dict[str, Any]) -> Offer | None:
    """Lee una oferta. Ignora los precios que exigen ser socio."""
    amount = offer.get("price", offer.get("Price", offer.get("lowPrice")))
    cents, currency = to_minor_units(amount), offer.get("priceCurrency")
    before, since = None, None
    for spec in as_list(offer.get("priceSpecification")):
        if not isinstance(spec, dict) or "validForMemberTier" in spec:
            continue
        value = to_minor_units(spec.get("price"))
        if OLD_PRICE.search(str(spec.get("priceType", ""))):
            before = value
        elif cents is None or cents == value:
            cents, currency = value, spec.get("priceCurrency", currency)
            since = parse_date(spec.get("validFrom"))
    if cents is None or not re.fullmatch(r"[A-Z]{3}", str(currency)):
        return None
    status = str(offer.get("availability", ""))
    return Offer(
        cents=cents,
        currency=str(currency),
        list_cents=before if before and before > cents else None,
        available=not re.search(r"OutOfStock|SoldOut|Discontinued", status),
        since=since,
    )


def pick_product(nodes: list[dict[str, Any]], url: str) -> tuple[dict[str, Any], Offer] | None:
    """El primer producto con precio, o la variante que diga la dirección (?variant=...)."""
    found = []
    for node in nodes:
        types = as_list(node.get("@type"))
        if not {"Product", "Book", "IndividualProduct", "ProductModel"} & {str(t) for t in types}:
            continue
        for offer in walk(node.get("offers")):
            if parsed := read_offer(offer):
                found.append((node, parsed))
                break
    variant = parse_qs(urlsplit(url).query).get("variant", [""])[0]
    if variant:
        for item in found:
            if variant in json.dumps(item[0]):
                return item
    return found[0] if found else None


def find_image(value: Any) -> str | None:
    for item in as_list(value):
        if isinstance(item, dict):
            item = item.get("contentUrl") or item.get("url")
        if isinstance(item, str) and item:
            return item
    return None


def clean_name(text: str) -> str:
    return " ".join(html.unescape(text).split())[:300]


def parse_product(body: bytes, url: str) -> ProductInfo:
    soup = BeautifulSoup(body, "html.parser")

    def meta(*names: str) -> str:
        for name in names:
            tag = soup.select_one(f'meta[property="{name}"], meta[itemprop="{name}"]')
            if tag and tag.get("content"):
                return str(tag["content"])
        return ""

    nodes = structured_data(soup)
    product: dict[str, Any] = {}
    if picked := pick_product(nodes, url):
        product, offer = picked
        # Algunas tiendas reparten los datos de un producto en varios bloques con el mismo @id.
        same = [n for n in nodes if product.get("@id") and n.get("@id") == product["@id"]]
        groups = [n for n in nodes if product in as_list(n.get("hasVariant"))]
        for other in [*same, *groups]:
            product = other | product
    else:
        cents = to_minor_units(meta("product:price:amount", "og:price:amount", "price"))
        currency = meta("product:price:currency", "og:price:currency", "priceCurrency")
        if cents is None or not re.fullmatch(r"[A-Z]{3}", currency):
            raise StoreError("No encuentro el precio en esa página. ¿Es la de un producto?")
        offer = Offer(cents, currency, None, True, None)

    title = soup.title.get_text() if soup.title else ""
    name = clean_name(str(product.get("name") or meta("og:title").split(" | ")[0] or title))
    if not name:
        raise StoreError("No encuentro el nombre del producto en esa página")
    source = find_image(product.get("image")) or meta("og:image")
    image = urljoin(url, source).replace("http://", "https://", 1) if source else ""
    codes = [str(product.get(k, "")) for k in ("gtin13", "gtin", "ean", "isbn")]
    today = datetime.now(UTC).date()
    recent = offer.since and today - timedelta(days=730) <= offer.since < today
    return ProductInfo(
        name=name,
        cents=offer.cents,
        currency=offer.currency,
        list_cents=offer.list_cents,
        image_url=image if len(image) <= 500 and image.startswith("https://") else None,
        gtin=next((c for c in codes if re.fullmatch(r"\d{13}", c)), None),
        available=offer.available,
        since=offer.since if recent else None,
    )


# --- Casos especiales ----------------------------------------------------------------


def add_shopify_data(info: ProductInfo, url: str) -> ProductInfo:
    parts = urlsplit(url)
    data = json.loads(fetch.download(f"https://{parts.hostname}{parts.path.rstrip('/')}.js").body)
    wanted = parse_qs(parts.query).get("variant", [""])[0]
    variants = data["variants"]
    variant = next((v for v in variants if str(v["id"]) == wanted), variants[0])
    before = variant.get("compare_at_price")
    return replace(
        info,
        name=clean_name(data["title"]),
        cents=variant["price"],
        list_cents=before if before and before > variant["price"] else None,
        # Sin elegir talla, hay existencias si queda alguna.
        available=variant["available"] if wanted else any(v["available"] for v in variants),
    )


def steam_product(url: str) -> ProductInfo:
    app_id = url.rstrip("/").rpartition("/")[2]
    api = f"https://{STEAM}/api/appdetails?appids={app_id}&cc=es&l=spanish"
    reply = json.loads(fetch.download(api).body)
    data = reply and reply[app_id].get("data")
    if not data:
        raise StoreError("Steam no encuentra ese juego")
    price = data.get("price_overview")
    if not price:
        raise StoreError("Ese juego es gratis o todavía no está a la venta")
    return ProductInfo(
        name=clean_name(data["name"]),
        cents=price["final"],
        currency=price["currency"],
        list_cents=price["initial"] if price["initial"] > price["final"] else None,
        image_url=data.get("header_image"),
    )
