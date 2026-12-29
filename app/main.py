"""Punto de entrada: crea la aplicación y conecta las piezas."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.routers import auth, products
from app.security import DB, NotLoggedIn
from app.web import BASE_DIR

app = FastAPI(title="Monitor de precios")

# La sesión viaja en una cookie firmada. "lax" impide que otra web envíe formularios
# en nombre del usuario (CSRF); en producción solo se manda por HTTPS.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    same_site="lax",
    https_only=settings.is_production,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(auth.router)
app.include_router(products.router)


@app.exception_handler(NotLoggedIn)
def ask_login(request: Request, error: NotLoggedIn) -> Response:
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Inicia sesión"}, status_code=401)
    if "HX-Request" in request.headers:
        return Response(headers={"HX-Redirect": "/entrar"})
    return RedirectResponse("/entrar", status_code=303)


@app.get("/salud")
def health(db: DB) -> dict[str, str]:
    """La usa el hosting para saber si la aplicación y su base de datos funcionan."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
