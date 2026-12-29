# Monitor de precios

Aplicación web que vigila el precio de productos, guarda su histórico y avisa por correo cuando bajan al precio que tú decides.

Hecha con **Python 3.13, FastAPI, SQLAlchemy, PostgreSQL, HTMX y Docker**.

**[Ver la demo en línea](https://monitor-precios-uwbq.onrender.com)**: pulsa «Entrar con la cuenta de prueba». La primera visita puede tardar alrededor de un minuto, porque el hosting gratuito se apaga cuando no se usa.

![Lista de productos vigilados con su precio actual y su objetivo](docs/inicio.png)

![Detalle de un producto con la gráfica de su precio](docs/detalle.png)

## Qué hace

- Registro e inicio de sesión; cada persona ve solo sus productos.
- Alta de un producto a partir de su URL, con un precio objetivo.
- Comprobación periódica en un proceso aparte, con reintentos si la tienda falla.
- Un único aviso por bajada: si el precio sube y vuelve a bajar, avisa otra vez.
- Gráfica interactiva del histórico, también disponible como tabla y como API JSON.

Tiendas compatibles: [books.toscrape.com](https://books.toscrape.com), una web pensada para practicar scraping, y `demo.local`, una tienda inventada cuyos precios cambian en cada consulta para poder ver las alertas en acción. Las capturas usan datos simulados.

## Ponerlo en marcha

Con Docker (web, worker y PostgreSQL):

```bash
docker compose up --build --detach --wait
```

```bash
docker compose exec web python -m app.seed
```

Abre <http://localhost:8000> y entra con `demo@example.com` / `demo1234`.

<details>
<summary>Sin Docker (usa SQLite)</summary>

Necesitas Python 3.12 o posterior.

```bash
python -m venv .venv
source .venv/bin/activate   # en Windows: .venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload
```

En otra terminal, el proceso que comprueba los precios:

```bash
python -m app.worker
```

</details>

La configuración se hace con variables de entorno; están todas en [`.env.example`](.env.example). Sin servidor SMTP, los correos se escriben en el log.

## Despliegue

La demo usa solo planes gratuitos: la web en Render ([`render.yaml`](render.yaml)), PostgreSQL en Neon y, como worker, una tarea programada de GitHub Actions ([`demo.yml`](.github/workflows/demo.yml)) que comprueba los precios cada 6 horas y reinicia la cuenta de prueba cada día. Render despliega desde `main`.

## Cómo está organizado

```mermaid
flowchart LR
    N[Navegador] -->|HTML y JSON| W[Web: FastAPI]
    W --> S[services.py]
    K[Worker periódico] --> S
    S --> T[stores.py: tiendas]
    S --> M[mailer.py: correo]
    S --> D[(PostgreSQL)]
```

| Archivo | Responsabilidad |
|---|---|
| `app/routers/` | Rutas HTTP: autenticación, productos y API |
| `app/services.py` | Reglas del negocio, sin nada de HTTP |
| `app/stores.py` | Obtiene nombre y precio de cada tienda |
| `app/worker.py` | Comprueba los precios cada cierto tiempo |
| `app/models.py` | Tablas de la base de datos |
| `alembic/` | Migraciones |

## Decisiones técnicas

- **Worker propio en vez de Celery.** Solo hay una tarea periódica, así que un bucle sencillo evita mantener Redis. Con miles de productos, el siguiente paso sería una cola.
- **HTML del servidor con HTMX en vez de una SPA.** La interfaz es sencilla y así no hay que duplicar lógica ni compilar el frontend. Los formularios funcionan también sin JavaScript.
- **Precios en céntimos enteros**, para no arrastrar errores de coma flotante.
- **Lista cerrada de tiendas.** Impide que alguien use el servidor para visitar direcciones internas (SSRF). Por el mismo motivo no se siguen redirecciones.
- **La alerta se marca como enviada después de enviar el correo.** Si el envío falla, se reintenta; a cambio, en un caso muy raro podría llegar repetida.
- **Contraseñas con Argon2** y sesión en una cookie firmada, `HttpOnly` y `SameSite=Lax`.

## Tests y calidad

```bash
pytest
ruff check .
mypy
```

Los tests no usan la red. En cada push, GitHub Actions ejecuta los tests, el linter y el tipado, aplica las migraciones en PostgreSQL y levanta el entorno completo con Docker Compose.

## Mejoras pendientes

- Límite de intentos en el inicio de sesión.
- Recuperación de contraseña y verificación del correo.
- Editar el precio objetivo sin borrar el producto.

## Licencia

[MIT](LICENSE)
