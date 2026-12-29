"""Plantillas HTML y los dibujos que se generan en el servidor."""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from starlette.responses import Response

from app.config import settings
from app.money import format_money, price_parts
from app.rules import RULES
from app.stores import store_name

BASE_DIR = Path(__file__).parent


def sparkline(prices: Sequence[int], width: int = 240, height: int = 44) -> Markup:
    """Línea escalonada: un precio se mantiene hasta que cambia, no sube poco a poco."""
    if len(prices) < 2:
        return Markup('<p class="spark fine">Vigilado desde hoy</p>')
    low, high = min(prices), max(prices)
    step = width / max(len(prices) - 1, 1)
    span = (high - low) or 1
    y = [height / 2 if low == high else 3 + (high - p) / span * (height - 6) for p in prices]
    path = f"M0 {y[0]:.1f}" + "".join(f"H{i * step:.1f}V{v:.1f}" for i, v in enumerate(y) if i)
    return Markup(
        f'<svg class="spark" viewBox="0 0 {width} {height}" preserveAspectRatio="none" '
        f'aria-hidden="true"><path d="{path}"/></svg>'
    )


# Codificación EAN-13: patrón de cada cifra y qué variante usa cada posición.
_L = "0001101 0011001 0010011 0111101 0100011 0110001 0101111 0111011 0110111 0001011".split()
_R = ["".join("10"[int(bit)] for bit in code) for code in _L]
_G = [code[::-1] for code in _R]
_PARITY = "LLLLLL LLGLGG LLGGLG LLGGGL LGLLGG LGGLLG LGGGLL LGLGLG LGLGGL LGGLGL".split()


def ean13(text: str) -> str:
    """Convierte cualquier texto en un EAN-13 válido.

    Empieza por 2, el prefijo reservado para códigos internos de cada tienda, así que no
    coincide con el de ningún producto real.
    """
    number = int.from_bytes(hashlib.sha256(text.encode()).digest()[:8])
    digits = "2" + str(number)[-11:].zfill(11)
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(digits))
    return digits + str(-total % 10)


def barcode(code: str) -> Markup:
    """Dibuja las barras de un EAN-13 (13 cifras)."""
    parity = _PARITY[int(code[0])]
    left = "".join((_L if p == "L" else _G)[int(d)] for p, d in zip(parity, code[1:7], strict=True))
    bits = "101" + left + "01010" + "".join(_R[int(d)] for d in code[7:]) + "101"
    path = "".join(f"M{i} 0h1v24h-1z" for i, bit in enumerate(bits) if bit == "1")
    return Markup(
        f'<svg class="barcode" viewBox="0 0 95 24" preserveAspectRatio="none" '
        f'aria-hidden="true"><path d="{path}"/></svg>'
    )


def percent(value: float, decimals: int = 0) -> str:
    return f"{value:.{decimals}f}".replace(".", ",") + " %"


def toast(response: Response, message: str) -> Response:
    """HTMX lanza este evento en el navegador y app.js enseña el mensaje."""
    response.headers["HX-Trigger"] = json.dumps({"toast": message})
    return response


templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.filters["money"] = format_money
templates.env.filters["price_parts"] = price_parts
templates.env.filters["percent"] = percent
templates.env.globals.update(
    settings=settings,
    sparkline=sparkline,
    barcode=barcode,
    ean13=ean13,
    store_name=store_name,
    RULES=RULES,
)
