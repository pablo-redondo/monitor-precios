// Se ejecuta con `node --test edge/*.test.js`, sin instalar nada.
import assert from "node:assert/strict";
import { after, beforeEach, test } from "node:test";

const ORIGIN = "https://app.test";
const SITE = "https://precios.test";
const signed = { "X-App": "monitor-precios" };

const files = {
  "/": ["text/html", '<link href="/static/style.css"><i data-id="7"></i><script src="/static/a.js">'],
  "/static/style.css": ["text/css", "src: url(letra.woff2)"],
  "/static/letra.woff2": ["font/woff2", "letra"],
  "/static/a.js": ["text/javascript", 'import { b } from "./b.js";'],
  "/static/b.js": ["text/javascript", "export const b = 1;"],
  "/static/icon.svg": ["image/svg+xml", "<svg/>"],
  "/portada/7.json": ["application/json", "[1]"],
};

let state, worker, env, received, count = 0;

class FakeKV extends Map {
  writes = 0;
  async get(key) {
    return this.has(key) ? JSON.parse(this.get2(key).body) : null;
  }
  get2(key) {
    return super.get(key);
  }
  async getWithMetadata(key) {
    const entry = this.get2(key);
    return { value: entry?.body ?? null, metadata: entry?.metadata ?? null };
  }
  async put(key, body, options) {
    this.writes += 1;
    this.set(key, { body, metadata: options?.metadata });
  }
}

async function app(input, init) {
  const request = new Request(input, init);
  const { pathname, search } = new URL(request.url);
  if (state === "dormida") {
    // Se queda esperando, como el hosting, pero respeta la cancelación.
    return new Promise((_, reject) => {
      request.signal.addEventListener("abort", () => reject(request.signal.reason));
    });
  }
  if (state === "arrancando") return new Response("Service waking up", { status: 200 });
  received.push(`${request.method} ${pathname}${search} ${await request.text()}`.trim());
  if (state === "rota") return new Response("Internal Server Error", { status: 500 });
  if (state === "a medias" && pathname === "/static/b.js") {
    return new Response(null, { status: 404, headers: signed });
  }
  if (pathname === "/entrar" && request.method === "POST") {
    const headers = { ...signed, Location: `${ORIGIN}/panel?url=x`, "Set-Cookie": "session=abc" };
    return new Response(null, { status: 303, headers });
  }
  const [type, body] = files[pathname] ?? ["text/html", `página ${pathname}`];
  return new Response(request.method === "HEAD" ? null : body, {
    headers: { ...signed, "Content-Type": type },
  });
}

async function visit(path, init = {}) {
  const pending = [];
  const ctx = { waitUntil: (promise) => pending.push(promise) };
  const headers = { Accept: "text/html", ...init.headers };
  const response = await worker.fetch(new Request(SITE + path, { ...init, headers }), env, ctx);
  if (state === "despierta") {
    await pending[0];
    await Promise.all(pending);
  }
  return response;
}

const post = (body) => ({
  method: "POST",
  body: new URLSearchParams(body),
  redirect: "manual",
});

// AbortSignal.timeout no mantiene vivo el proceso de Node; esto sí.
const alive = setInterval(() => {}, 1000);
after(() => clearInterval(alive));

beforeEach(async () => {
  globalThis.fetch = app;
  state = "despierta";
  received = [];
  env = { ORIGIN, COPIES: new FakeKV() };
  worker = (await import(`./worker.js?${(count += 1)}`)).default; // sin memoria de la prueba anterior
});

async function copyThenSleep() {
  await visit("/");
  const { default: fresh } = await import(`./worker.js?${(count += 1)}`);
  worker = fresh;
  state = "dormida";
}

test("con la aplicación despierta la respuesta es la suya", async () => {
  const response = await visit("/registro?url=https://tienda.es/a%20b");
  assert.equal(response.headers.get("X-Copia"), null);
  assert.equal(await response.text(), "página /registro");
  assert.equal(response.headers.get("Cache-Control"), "no-transform");
  assert.ok(received.includes("GET /registro?url=https://tienda.es/a%20b"));
});

test("la portada y todo lo que usa quedan copiados", async () => {
  await visit("/");
  assert.deepEqual([...env.COPIES.keys()].sort(), [
    "/",
    "/portada/7.json",
    "/static/a.js",
    "/static/b.js",
    "/static/letra.woff2",
    "/static/style.css",
    "manifest",
  ]);
  const { writes } = env.COPIES;
  await visit("/");
  assert.equal(env.COPIES.writes, writes, "no se copia otra vez hasta pasada una hora");
});

test("solo se vuelve a guardar lo que ha cambiado", async () => {
  await visit("/");
  const before = env.COPIES.writes;
  await worker.scheduled({}, env);
  assert.equal(env.COPIES.writes, before + 1); // el índice
});

test("con la aplicación dormida se ve la copia de la portada", async () => {
  await copyThenSleep();
  const response = await visit("/");
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("X-Copia"), "1");
  assert.match(await response.text(), /href="\/copia\/static\/style\.css"/);
  assert.equal(await (await visit("/copia/static/b.js")).text(), "export const b = 1;");
  assert.equal(await (await visit("/portada/7.json")).text(), "[1]");
});

test("la página de arranque del hosting no se confunde con la web", async () => {
  await copyThenSleep();
  state = "arrancando";
  assert.equal((await visit("/")).headers.get("X-Copia"), "1");
  assert.equal((await visit("/entrar")).status, 503);
  assert.deepEqual(await (await visit("/copia/despierta")).json(), { awake: false });
});

test("quien ha iniciado sesión no ve la portada de otro", async () => {
  await copyThenSleep();
  const response = await visit("/", { headers: { Cookie: "tema=1; session=abc" } });
  assert.equal(response.status, 503);
  assert.equal(response.headers.get("X-Copia"), null);
});

test("un error de la aplicación se enseña, no se espera", async () => {
  state = "rota";
  assert.equal((await visit("/panel")).status, 500);
});

test("la cuenta de prueba espera en una página y entra después", async () => {
  await copyThenSleep();
  const form = { email: "demo@example.com", password: "demo1234", url: '"><b>' };
  const response = await visit("/entrar", post(form));
  const html = await response.text();
  assert.equal(response.status, 503);
  assert.match(html, /name="email" value="demo@example\.com"/);
  assert.ok(!html.includes("<b>"));
});

test("un formulario con datos personales se retiene y se entrega entero", async () => {
  await copyThenSleep();
  state = "arrancando";
  setTimeout(() => (state = "despierta"), 500);
  const response = await visit("/entrar", post({ email: "ana@example.com", password: "secreta" }));
  assert.equal(response.status, 303);
  assert.equal(response.headers.get("Location"), "/panel?url=x");
  assert.equal(response.headers.get("Set-Cookie"), "session=abc");
  const sent = received.filter((line) => line.startsWith("POST"));
  assert.deepEqual(sent, ["POST /entrar email=ana%40example.com&password=secreta"]);
});

test("si la copia falla a medias se conserva la anterior", async () => {
  await visit("/");
  const before = env.COPIES.writes;
  state = "a medias";
  await assert.rejects(worker.scheduled({}, env), /No se puede copiar \/static\/b\.js/);
  assert.equal(env.COPIES.writes, before);
});
