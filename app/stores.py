"""Tiendas compatibles: de una URL sacamos nombre, precio y moneda.

Para añadir una tienda: escribe una función que reciba la URL y devuelva un
ProductInfo, y regístrala en STORES. El resto de la aplicación no cambia.
"""

import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from app.money import to_cents

ATTEMPTS = 3


class StoreError(Exception):
    """Fallo esperable (URL no compatible, web caída...) con un mensaje para el usuario."""


@dataclass(frozen=True)
class ProductInfo:
    name: str
    cents: int
    currency: str


def download(url: str) -> bytes:
    """Descarga una página, reintentando solo los fallos que pueden ser temporales."""
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(2 ** (attempt - 1))  # espera 1 s y luego 2 s
        try:
            # No seguimos redirecciones: podrían llevarnos fuera de las tiendas permitidas.
            response = httpx.get(url, timeout=10, headers={"User-Agent": "monitor-precios/0.1"})
        except httpx.TransportError:
            continue
        if response.status_code == 200:
            return response.content
        if response.status_code < 500:
            raise StoreError(f"La tienda respondió con un error {response.status_code}")
    raise StoreError("La tienda no responde ahora mismo")


def parse_books(html: bytes) -> ProductInfo:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one(".product_main h1")
    price = soup.select_one(".product_main .price_color")
    match = re.search(r"\d+\.\d{2}", price.get_text()) if price else None
    if title is None or match is None:
        raise StoreError("No encontré el precio: ¿es la página de un producto?")
    return ProductInfo(title.get_text(strip=True)[:300], to_cents(match.group()), "GBP")


def books_store(url: str) -> ProductInfo:
    return parse_books(download(url))


DEMO_PRODUCTS = {
    "teclado": ("Teclado mecánico (demo)", 4500),
    "raton": ("Ratón inalámbrico (demo)", 1850),
    "monitor": ("Monitor de 24 pulgadas (demo)", 16000),
    "auriculares": ("Auriculares (demo)", 6000),
}


def demo_store(url: str) -> ProductInfo:
    """Tienda inventada: no usa la red y su precio cambia en cada consulta."""
    key = urlsplit(url).path.strip("/")
    if key not in DEMO_PRODUCTS:
        raise StoreError(f"La tienda demo solo tiene: {', '.join(DEMO_PRODUCTS)}")
    name, base = DEMO_PRODUCTS[key]
    return ProductInfo(name, round(base * random.uniform(0.7, 1.1)), "EUR")


STORES: dict[str, Callable[[str], ProductInfo]] = {
    "books.toscrape.com": books_store,
    "demo.local": demo_store,
}


def normalize_url(url: str) -> str:
    """Valida la URL y quita lo que sobra.

    La lista de tiendas permitidas es también una medida de seguridad: sin ella, un
    usuario podría hacer que el servidor visitara direcciones internas (ataque SSRF).
    """
    try:
        parts = urlsplit(url.strip())
        host, port = parts.hostname, parts.port
    except ValueError:
        raise StoreError("La URL no es válida") from None
    if parts.scheme not in ("http", "https") or host not in STORES or port is not None:
        raise StoreError(f"Tienda no compatible. Puedes usar: {', '.join(STORES)}")
    clean = f"https://{host}{parts.path}"
    if len(clean) > 500:
        raise StoreError("La URL es demasiado larga")
    return clean


def fetch_product(url: str) -> ProductInfo:
    url = normalize_url(url)
    return STORES[urlsplit(url).hostname or ""](url)
