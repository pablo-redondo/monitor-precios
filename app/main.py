"""Punto de entrada: crea la aplicación y conecta las piezas."""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.routers import account, api, auth, products
from app.security import DB, NotLoggedIn
from app.web import BASE_DIR, templates

app = FastAPI(
    title="Monitor de precios",
    description="API para gestionar tus productos. Crea un token en Ajustes y envíalo como Bearer.",
    version="1.0.0",
    redoc_url=None,
)

# La sesión viaja en una cookie firmada. "lax" impide que otra web envíe formularios
# en nombre del usuario (CSRF); en producción solo se manda por HTTPS.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    same_site="lax",
    https_only=settings.is_production,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
# Las páginas HTML no aparecen en la documentación de la API.
app.include_router(auth.router, include_in_schema=False)
app.include_router(products.router, include_in_schema=False)
app.include_router(account.router, include_in_schema=False)
app.include_router(api.router)

CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


@app.middleware("http")
async def security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["X-App"] = "monitor-precios"  # edge/worker.js reconoce así las respuestas
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/static/"):
        # El navegador guarda el archivo, pero pregunta antes de usarlo si ha cambiado.
        response.headers["Cache-Control"] = "no-cache"
    if request.url.path != "/docs":  # Swagger UI se carga desde un CDN
        response.headers["Content-Security-Policy"] = CSP
    return response


@app.exception_handler(NotLoggedIn)
def ask_login(request: Request, error: NotLoggedIn) -> Response:
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Inicia sesión"}, status_code=401)
    if "HX-Request" in request.headers:
        return Response(headers={"HX-Redirect": "/entrar"})
    return RedirectResponse("/entrar", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def error_page(request: Request, error: StarletteHTTPException) -> Response:
    """Los errores de la web se ven como una página; los de la API siguen siendo JSON."""
    if request.url.path.startswith("/api/") or "HX-Request" in request.headers:
        return await http_exception_handler(request, error)
    title = "Aquí no hay nada" if error.status_code == 404 else "No se puede"
    detail = "Esa página no existe o ya no está." if error.status_code == 404 else error.detail
    context = {"title": title, "detail": detail, "status": error.status_code}
    return templates.TemplateResponse(request, "error.html", context, status_code=error.status_code)


@app.get("/salud", include_in_schema=False)
def health(db: DB) -> dict[str, str]:
    """La usa el hosting para saber si la aplicación y su base de datos funcionan."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
