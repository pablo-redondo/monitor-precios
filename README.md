<img src="docs/icono/icono.svg" alt="" width="88">

# Monitor de precios

**¿De verdad está rebajado?** Esta aplicación guarda lo que cuesta un producto día a día y te dice si la rebaja es real o si antes subieron el precio.

Hecha con **Python 3.13, FastAPI, SQLAlchemy, PostgreSQL, HTMX y Docker**.

**[Ver la demo en línea](https://precios.pablo-redondo.dev)**: pulsa «Probar sin registro». Si el hosting gratuito estaba apagado, la portada carga igual y entrar en la cuenta puede tardar alrededor de un minuto.

![Portada, bajo un toldo rojo y blanco: una pegatina roja de −10 % a medio despegar junto a una cama de IKEA de 184 €; debajo está la respuesta](docs/portada.png)

![Panel: cada producto tiene una tira de tiempo con sus rebajas, rojas si son recientes y azules si llevan meses](docs/panel.png)

![Ficha de una cama de IKEA que lleva más de medio año al mismo precio rebajado, con su pegatina descolorida](docs/detalle.png)

## El diseño

Las pegatinas de oferta que se quedan meses en un escaparate se decoloran con el sol. Aquí el color cuenta lo mismo: una rebaja recién puesta es roja y, cuantos más días lleva, más azul se pinta. Hasta el toldo de la cabecera se destiñe según se baja por la portada.

La portada sigue a un solo producto de principio a fin:

1. **La pegatina** se despega de verdad, arrastrándola o con Intro, y debajo está la respuesta.
2. **El escaparate** ordena las rebajas por antigüedad y resalta ese mismo producto. Al pulsar otro, cambian a la vez la pegatina, su fila y la gráfica.
3. **La gráfica** muestra su precio día a día y deja probar a cuánto lo comprarías.
4. **El formulario final** acepta el enlace de cualquier producto. Si aún no hay sesión, el enlace se conserva durante el alta y aparece ya escrito en el panel.

Todas las secciones usan las mismas tres columnas, y el amarillo se reserva para lo que es de quien la usa: su precio, sus avisos y su cuenta.

Está hecho con CSS y JavaScript sin librerías. El toldo que se destiñe, las transiciones entre páginas y los desplegables propios son mejoras: donde el navegador no los admite, todo funciona igual. Sin JavaScript también se puede elegir producto y leer la respuesta, y con «reducir movimiento» activado no hay animaciones.

## Qué hace

- **Vigila productos reales** a partir de su enlace: precio, precio tachado, foto, existencias y código de barras.
- **Juzga cada rebaja.** La compara con el precio más bajo de los 30 días anteriores, la referencia de la [Directiva Ómnibus](https://eur-lex.europa.eu/eli/dir/2019/2161/oj) europea, y avisa si un descuento lleva tanto tiempo puesto que ya es el precio normal.
- **Aconseja si comprar o esperar** según el histórico, la tendencia y, si el producto se rebaja con regularidad, la fecha probable de la próxima bajada.
- **Objetivo arrastrable.** Al mover la etiqueta amarilla sobre la gráfica se ve cuántas veces habrías conseguido ese precio. También funciona con el teclado.
- **Cuatro reglas de aviso** por producto, con envío por la web, correo y Discord.
- **API REST** con tokens personales y documentación en `/docs`; exportación a CSV.

### Tiendas

Probado con IKEA, Steam, Casa del Libro, Hawkers, Pompeii y Nude Project. Debería funcionar con cualquier tienda que publique sus productos con [schema.org](https://schema.org/Product) o use Shopify.

Algunas, como PcComponentes, Decathlon o MediaMarkt, rechazan las consultas automáticas. La aplicación no intenta esquivarlo.

El histórico empieza el día en que alguien añade el producto, así que los primeros días no hay veredicto. La excepción son las tiendas que indican desde cuándo tienen ese precio, como IKEA; ese dato se guarda marcado como declarado por la tienda.

Es un proyecto personal sin relación con ninguna de ellas. Los nombres y las fotos son de sus dueños.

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

La demo usa solo planes gratuitos: la web en Render ([`render.yaml`](render.yaml)), PostgreSQL en Neon y, como worker, una tarea programada de GitHub Actions ([`demo.yml`](.github/workflows/demo.yml)) que cada hora comprueba los productos a los que les toca y deshace los cambios de las visitas en la cuenta de prueba cada día. Render despliega desde `main`.

Render apaga la web a los 15 minutos sin visitas. Delante hay un Worker de Cloudflare ([`edge/`](edge/worker.js)) que mientras tanto enseña una copia de la portada y, en las demás páginas, una espera que continúa sola. Se publica a mano con `npx wrangler deploy` desde `edge/`.

## Cómo está organizado

```mermaid
flowchart LR
    N[Navegador] --> E[Worker de Cloudflare]
    E --> W[Web y API: FastAPI]
    E --> C2[(Copia de la portada)]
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
| `app/tape.py` | Tira de tiempo de cada producto y color de sus rebajas |
| `app/rules.py` | Registro de reglas de aviso |
| `app/services.py` | Casos de uso: comprobar, avisar y enviar. Sin nada de HTTP |
| `app/stores.py` | Lector de schema.org y casos especiales de Steam y Shopify |
| `app/fetch.py` | Descargas seguras: SSRF, `robots.txt`, pausas y límites |
| `app/catalog.py` | Productos de la cuenta de prueba |
| `app/channels.py` | Correo y Discord |
| `app/routers/` | Páginas, ajustes, autenticación y API |
| `app/worker.py` | Ejecuta las comprobaciones y los envíos pendientes |
| `app/static/landing.js` | Une la pegatina, el escaparate y la gráfica de la portada |
| `app/static/chart.js` | Gráfica en SVG, sin librerías |
| `app/static/peel.js` | La pegatina que se despega |
| `edge/worker.js` | Copia de la portada y espera mientras el hosting despierta |

## Decisiones técnicas

- **Un lector general en vez de un scraper por tienda.** Lee los datos estructurados que las tiendas publican para Google, que cambian mucho menos que el diseño de la página.
- **Abierto a cualquier web, pero sin SSRF.** Solo acepta HTTPS y dominios públicos. Resuelve el DNS una vez, comprueba la IP y se conecta a esa misma, para que un segundo DNS no pueda cambiarla. Cada redirección vuelve a pasar los controles.
- **Educado con las tiendas.** Se identifica, respeta `robots.txt`, espera entre peticiones y no insiste ante un 403.
- **Nunca mezcla monedas.** Muchas tiendas eligen país según la IP y el worker está en otro continente: se pide el precio de España y se descarta cualquier respuesta en otra moneda.
- **Un producto se consulta una vez aunque lo vigilen muchas personas.** `Listing` guarda la URL y su histórico; `Watch`, lo que cada persona quiere de él.
- **PostgreSQL como cola, en vez de Celery y Redis.** Los workers reservan productos con `FOR UPDATE SKIP LOCKED`, así que se pueden lanzar varios sin que repitan trabajo. La reserva caduca por si uno muere a medias.
- **Frecuencia adaptable.** Cada producto se mira cada 2, 6 o 12 horas según lo que varíe. Si la tienda falla, la espera se duplica hasta un máximo de dos días.
- **Los envíos se guardan en la misma transacción que el aviso** (patrón *outbox*) y se reintentan hasta cinco veces. No se pierde ninguno por una caída; a cambio, en un caso raro podría llegar repetido.
- **Las reglas se arman y desarman.** Avisan al empezar a cumplirse y no repiten hasta que dejan de cumplirse. Varias a la vez forman un solo aviso.
- **HTML del servidor con HTMX en vez de una SPA.** No se duplica lógica ni hay que compilar el frontend. Los formularios funcionan también sin JavaScript.
- **Una copia de la portada en vez de mantener la web siempre encendida.** Las horas gratuitas del hosting se comparten con otros proyectos, y visitarla cada pocos minutos las gastaría casi todas. Los formularios que llegan con la web apagada se retienen hasta que se pueden entregar.
- **Precios en céntimos enteros**, para no arrastrar errores de coma flotante.
- **Seguridad.** Contraseñas con Argon2; de los tokens solo se guarda el hash; CSP sin scripts en línea; cookie `HttpOnly` y `SameSite=Lax`.

## Tests y calidad

```bash
pytest
ruff check .
mypy
node --test edge/*.test.js
```

Los tests no usan la red. En cada push, GitHub Actions ejecuta los tests, el linter y el tipado, aplica las migraciones en PostgreSQL y levanta el entorno completo con Docker Compose.

## Cómo lo hice

Dirigiendo a una IA, Claude, que por eso figura como coautor en los commits.

- **Lo que decidí yo.** Que la aplicación respondiera a una pregunta concreta, si una rebaja es real, y que lo hiciera con productos de tiendas de verdad.
- **Lo que hizo la IA.** Proponer soluciones y escribir la mayor parte del código.
- **Cómo lo comprobé.** Con los [tests](#tests-y-calidad), que corren en cada push junto con el linter, el tipado, las migraciones en PostgreSQL y el arranque completo con Docker Compose.

## Mejoras pendientes

- Límite de intentos en el inicio de sesión.
- Recuperación de contraseña y verificación del correo.

## Licencia

[MIT](LICENSE)
