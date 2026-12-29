"""Plantillas HTML compartidas por las rutas."""

from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.config import settings
from app.money import format_money

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.filters["money"] = format_money
templates.env.globals["settings"] = settings
