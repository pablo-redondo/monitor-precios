# Monitor de precios

**¿De verdad está rebajado?** Esta aplicación guarda lo que cuesta un producto día a día y te dice si la rebaja es real o si antes subieron el precio.

Hecha con **Python 3.13, FastAPI, SQLAlchemy, PostgreSQL, HTMX y Docker**.

**[Ver la demo en línea](https://precios.pablo-redondo.dev)**: pulsa «Probar sin registro». La primera visita puede tardar alrededor de un minuto, porque el hosting gratuito se apaga cuando no se usa.

![Portada con una gráfica en la que se arrastra una pegatina para elegir el precio objetivo](docs/portada.png)

![Panel con los productos como etiquetas de un estante de supermercado](docs/panel.png)

![Detalle de un producto cuya rebaja es falsa](docs/detalle.png)

## Qué hace

- **Detecta rebajas falsas.** Compara el precio con el más bajo de los 30 días anteriores a la rebaja, la referencia de la [Directiva Ómnibus](https://eur-lex.europa.eu/eli/dir/2019/2161/oj) europea, y la clasifica como real, exagerada o falsa.
- **Aconseja si comprar o esperar** según el histórico, la tendencia y, si el producto se rebaja con regularidad, la fecha probable de la próxima bajada.
- **Objetivo arrastrable.** Al mover la pegatina sobre la gráfica se ve cuántas veces habrías conseguido ese precio. También funciona con el teclado.
- **Cuatro reglas de aviso** por producto (objetivo, mínimo histórico, caída fuerte y rebaja real), con envío por la web, correo y Discord.
- **API REST** con tokens personales y documentación en `/docs`; exportación a CSV.

Tiendas compatibles: [books.toscrape.com](https://books.toscrape.com), una web pensada para practicar scraping, y `demo.local`, una tienda inventada para ver todos los casos en acción. Las capturas usan esos datos simulados.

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

### Usar la API

Crea un token en Ajustes y úsalo así:

```bash
curl -H "Authorization: Bearer mp_..." http://localhost:8000/api/v1/products
```

## Despliegue

La demo usa solo planes gratuitos: la web en Render ([`render.yaml`](render.yaml)), PostgreSQL en Neon y, como worker, una tarea programada de GitHub Actions ([`demo.yml`](.github/workflows/demo.yml)) que cada hora comprueba los productos a los que les toca y reinicia la cuenta de prueba cada día. Render despliega desde `main`.

## Cómo está organizado

```mermaid
flowchart LR
    N[Navegador] --> W[Web y API: FastAPI]
    W --> S[services.py]
    K[Uno o varios workers] --> S
    S --> T[stores.py: tiendas]
    S --> A[analytics.py y rules.py]
    S --> D[(PostgreSQL)]
    K --> C[channels.py: correo y Discord]
```

```mermaid
erDiagram
    User ||--o{ Watch : vigila
    User ||--o{ ApiToken : tiene
    Listing ||--o{ Watch : "es vigilado"
    Listing ||--o{ PricePoint : histórico
    Watch ||--o{ AlertRule : reglas
    Watch ||--o{ Alert : avisos
    Alert ||--o{ Delivery : envíos
```

| Archivo | Responsabilidad |
|---|---|
| `app/analytics.py` | Veredicto de la rebaja, tendencia y consejo. Funciones puras |
| `app/rules.py` | Registro de reglas de aviso |
| `app/services.py` | Casos de uso: comprobar, avisar y enviar. Sin nada de HTTP |
| `app/stores.py` | Obtiene nombre y precio de cada tienda |
| `app/channels.py` | Correo y Discord |
| `app/routers/` | Páginas, ajustes, autenticación y API |
| `app/worker.py` | Ejecuta las comprobaciones y los envíos pendientes |
| `app/static/chart.js` | Gráfica en SVG, sin librerías |

## Decisiones técnicas

- **Un producto se consulta una vez aunque lo vigilen muchas personas.** `Listing` guarda la URL y su histórico; `Watch`, lo que cada persona quiere de él.
- **PostgreSQL como cola, en vez de Celery y Redis.** Los workers reservan productos con `FOR UPDATE SKIP LOCKED`, así que se pueden lanzar varios sin que repitan trabajo. La reserva caduca por si uno muere a medias.
- **Frecuencia adaptable.** Cada producto se mira cada 2, 6 o 12 horas según lo que varíe. Si la tienda falla, la espera se duplica hasta un máximo de dos días.
- **Los envíos se guardan en la misma transacción que el aviso** (patrón *outbox*) y se reintentan hasta cinco veces. No se pierde ninguno por una caída; a cambio, en un caso raro podría llegar repetido.
- **Las reglas se arman y desarman.** Avisan al empezar a cumplirse y no repiten hasta que dejan de cumplirse. Varias a la vez forman un solo aviso.
- **HTML del servidor con HTMX en vez de una SPA.** No se duplica lógica ni hay que compilar el frontend. Los formularios funcionan también sin JavaScript.
- **Precios en céntimos enteros**, para no arrastrar errores de coma flotante.
- **Seguridad.** Lista cerrada de tiendas y sin redirecciones, contra SSRF; contraseñas con Argon2; de los tokens solo se guarda el hash; CSP sin scripts en línea; cookie `HttpOnly` y `SameSite=Lax`.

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

## Licencia

[MIT](LICENSE)
