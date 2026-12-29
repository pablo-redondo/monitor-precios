"""Plantillas HTML y los filtros que usan."""

import json
from pathlib import Path

from fastapi.templating import Jinja2Templates
from starlette.responses import Response

from app.config import settings
from app.money import format_money, price_parts
from app.rules import RULES
from app.stores import store_name
from app.tape import TICKS, fade, position

BASE_DIR = Path(__file__).parent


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
    fade=fade,
    axis=[(position(days), label) for days, label in TICKS],
    store_name=store_name,
    RULES=RULES,
)
