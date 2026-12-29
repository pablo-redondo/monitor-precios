"""Descargas de internet, con cuidado: ni peligrosas para nosotros ni molestas para la tienda.

Los usuarios nos dan direcciones de cualquier web, así que hay que evitar que usen el
servidor para llegar a sitios internos (SSRF). Además nos identificamos, respetamos el
robots.txt de cada web y dejamos pasar un rato entre dos peticiones a la misma.
"""

import socket
import threading
import time
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urljoin, urlsplit
from urllib.request import getproxies

import httpx
from protego import Protego

AGENT = "monitor-precios"
HEADERS = {
    "User-Agent": f"{AGENT}/1.0 (+https://github.com/pablo-redondo/monitor-precios)",
    "Accept-Language": "es-ES,es;q=0.9",
    # Muchas tiendas eligen país por la IP. Las de Shopify aceptan esta cookie, y así el
    # precio es el de España aunque el worker esté en otro continente.
    "Cookie": "localization=ES",
}
ATTEMPTS = 2
MAX_REDIRECTS = 4
MAX_BYTES = 6_000_000
MAX_SECONDS = 25
PAUSE = 1.5  # segundos entre peticiones a una misma web
ROBOTS_TTL = 6 * 3600


class StoreError(Exception):
    """Fallo esperable (URL no compatible, web caída...) con un mensaje para el usuario."""


@dataclass(frozen=True)
class Page:
    url: str
    status: int
    body: bytes


_lock = threading.Lock()
_next_turn: dict[str, float] = {}
_robots: dict[str, tuple[float, Protego]] = {}


def check_url(url: str) -> str:
    """Comprueba que la dirección tiene buena pinta y devuelve su dominio."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        raise StoreError("La dirección no es válida") from None
    last = host.rpartition(".")[2]
    # Sin puertos, sin usuario:clave@ y sin direcciones IP escritas a mano.
    odd = port is not None or "@" in parts.netloc or not host.isascii()
    if parts.scheme != "https" or odd or "." not in host or not last.isalpha():
        raise StoreError("Pega la dirección completa de un producto, con https://")
    return host


def public_address(host: str) -> str:
    """Resuelve el dominio y se niega si apunta a una red interna."""
    try:
        found = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        raise StoreError("Esa web no existe o no responde") from None
    addresses = [str(item[4][0]) for item in found]
    if not addresses or not all(ip_address(a).is_global for a in addresses):
        raise StoreError("Esa dirección no es una tienda pública")
    return addresses[0]


def _wait_turn(host: str) -> None:
    with _lock:
        turn = max(time.monotonic(), _next_turn.get(host, 0))
        _next_turn[host] = turn + PAUSE
    time.sleep(max(0, turn - time.monotonic()))


def _request(url: str) -> tuple[Page, str | None]:
    """Una petición, sin seguir redirecciones. Devuelve la página y a dónde redirige."""
    host = check_url(url)
    headers, target, extensions = dict(HEADERS), url, {}
    if "https" not in getproxies():
        # Conectamos a la IP que acabamos de comprobar. Si dejáramos que httpx resolviera
        # el dominio otra vez, podría responder con una IP distinta (DNS rebinding).
        target = url.replace(f"//{host}", f"//{public_address(host)}", 1)
        headers["Host"] = host
        extensions = {"sni_hostname": host}  # el certificado se valida contra el dominio
    _wait_turn(host)

    deadline = time.monotonic() + MAX_SECONDS
    body = bytearray()
    with (
        httpx.Client(timeout=10, headers=headers) as client,
        client.stream("GET", target, extensions=extensions) as reply,
    ):
        for chunk in reply.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES or time.monotonic() > deadline:
                raise StoreError("Esa página es demasiado grande o demasiado lenta")
    return Page(url, reply.status_code, bytes(body)), reply.headers.get("location")


def _follow(url: str, obey_robots: bool) -> Page:
    for _ in range(MAX_REDIRECTS + 1):
        if obey_robots and not _allowed(url):
            raise StoreError("Esta tienda pide que los programas no consulten esa página")
        page, location = _request(url)
        if page.status not in (301, 302, 303, 307, 308) or not location:
            return page
        # Cada salto vuelve a pasar todas las comprobaciones.
        url = urljoin(url, location)
    raise StoreError("Esa dirección redirige demasiadas veces")


def _allowed(url: str) -> bool:
    origin = f"https://{check_url(url)}"
    expires, rules = _robots.get(origin, (0.0, None))
    if rules is None or expires < time.monotonic():
        page = _follow(f"{origin}/robots.txt", obey_robots=False)
        if page.status >= 500:
            raise StoreError("La tienda no responde ahora mismo")
        # Si no hay robots.txt, no hay restricciones (RFC 9309).
        text = page.body.decode("utf-8", "replace") if page.status == 200 else ""
        rules = Protego.parse(text)
        _robots[origin] = (time.monotonic() + ROBOTS_TTL, rules)
    return rules.can_fetch(url, AGENT)


def download(url: str) -> Page:
    """Descarga una página, reintentando solo los fallos que pueden ser temporales."""
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(2)
        try:
            page = _follow(url, obey_robots=True)
        except (httpx.TransportError, httpx.DecodingError):
            continue
        if page.status == 200:
            return page
        if page.status in (401, 403, 429):
            # No lo esquivamos: si una tienda no quiere robots, es su decisión.
            raise StoreError("Esta tienda no permite consultas automáticas")
        if page.status in (404, 410):
            raise StoreError("Esa página no existe en la tienda")
        if page.status < 500:
            raise StoreError(f"La tienda respondió con un error {page.status}")
    raise StoreError("La tienda no responde ahora mismo")
