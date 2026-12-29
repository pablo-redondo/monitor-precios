// Va delante de la web. El hosting gratuito se apaga a los 15 minutos sin visitas y tarda
// alrededor de un minuto en volver, así que este Worker enseña una copia de la portada
// mientras la aplicación despierta. Con la aplicación despierta solo deja pasar las peticiones.
import { waitingPage } from "./waiting.js";

const PATIENCE = 1200; // ms sin respuesta para dar la aplicación por dormida
const MAX_WAIT = 90_000;
const COPY_AGE = 60 * 60 * 1000;
const COPY = "/copia";
const DEMO_EMAIL = "demo@example.com";

// Se comparte entre visitas a propósito: solo dice cuándo contestó la aplicación por última vez.
let lastSeen = 0;
const seenRecently = () => Date.now() - lastSeen < 10 * 60 * 1000;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// El hosting contesta con páginas suyas mientras arranca. Las de la aplicación llevan X-App;
// un error 500 no la lleva, pero también es suyo y hay que enseñarlo.
const isOurs = (response) => response.headers.has("X-App") || response.status === 500;

async function forward(request, env) {
  const { pathname, search } = new URL(request.url);
  const target = new URL(env.ORIGIN);
  target.pathname = pathname;
  target.search = search;
  const response = await fetch(new Request(target, request), { redirect: "manual" });
  if (isOurs(response)) lastSeen = Date.now();

  const location = response.headers.get("Location");
  if (!location) return response;
  const next = new URL(location, target);
  if (next.host !== target.host) return response;
  const moved = new Response(response.body, response);
  moved.headers.set("Location", next.pathname + next.search + next.hash);
  return moved;
}

// Pregunta por un archivo y no por una página: así no despierta también la base de datos.
async function isAwake(env, patience = PATIENCE) {
  try {
    const response = await fetch(new URL("/static/icon.svg", env.ORIGIN), {
      method: "HEAD",
      signal: AbortSignal.timeout(patience),
    });
    if (!response.ok || !isOurs(response)) return false;
    lastSeen = Date.now();
    return true;
  } catch {
    return false;
  }
}

async function waitForApp(env) {
  const deadline = Date.now() + MAX_WAIT;
  while (Date.now() < deadline) {
    if (await isAwake(env, 5000)) return true;
    await sleep(3000);
  }
  return false;
}

async function readCopy(path, env) {
  const { value, metadata } = await env.COPIES.getWithMetadata(path, "stream");
  if (!value) return null;
  return new Response(value, {
    headers: {
      ...metadata.headers,
      "Cache-Control": path === "/" ? "no-store" : "public, max-age=300",
      "X-Copia": "1",
    },
  });
}

// Lo que cada archivo necesita para verse: rutas completas, imports de JavaScript y url() de CSS.
function references(text) {
  const found = [...text.matchAll(/\/static\/[\w.-]+/g)].map(([path]) => path);
  for (const [, name] of text.matchAll(/(?:from "\.\/|url\()([\w.-]+)/g)) {
    found.push(`/static/${name}`);
  }
  for (const [, id] of text.matchAll(/data-id="(\d+)"/g)) found.push(`/portada/${id}.json`);
  return found;
}

// Copia la portada y todo lo que usa. Si algo falla no guarda nada: vale más la copia anterior.
export async function refreshCopy(env) {
  const previous = (await env.COPIES.get("manifest", "json"))?.hashes ?? {};
  const paths = new Set(["/"]);
  const hashes = {};
  const changed = [];

  for (const path of paths) { // el Set crece mientras se recorre
    if (paths.size > 45) throw new Error("La portada usa demasiados archivos"); // el plan admite 50
    const response = await fetch(new URL(path, env.ORIGIN));
    if (!response.ok || !isOurs(response)) throw new Error(`No se puede copiar ${path}`);
    const type = response.headers.get("Content-Type") ?? "application/octet-stream";
    let body = await response.arrayBuffer();

    if (/^text\/|javascript|json|svg/.test(type)) {
      const text = new TextDecoder().decode(body);
      for (const reference of references(text)) paths.add(reference);
      // La copia pide sus propios archivos, que no esperan a la aplicación.
      if (path === "/") body = new TextEncoder().encode(text.replaceAll('"/static/', `"${COPY}/static/`));
    }

    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", body));
    hashes[path] = btoa(String.fromCharCode(...digest));
    if (hashes[path] === previous[path]) continue;
    const headers = { "Content-Type": type };
    for (const name of ["Content-Security-Policy", "Referrer-Policy", "X-Content-Type-Options"]) {
      if (response.headers.has(name)) headers[name] = response.headers.get(name);
    }
    changed.push([path, body, { metadata: { headers } }]);
  }

  await Promise.all(changed.map((entry) => env.COPIES.put(...entry)));
  await env.COPIES.put("manifest", JSON.stringify({ at: Date.now(), hashes }));
  console.log(JSON.stringify({ event: "copia", files: paths.size, changed: changed.length }));
}

async function refreshIfOld(env) {
  const manifest = await env.COPIES.get("manifest", "json");
  if (manifest && Date.now() - manifest.at < COPY_AGE) return;
  try {
    await refreshCopy(env);
  } catch (error) {
    console.error(JSON.stringify({ event: "copia", error: error.message }));
  }
}

async function read(request, env, ctx) {
  const url = new URL(request.url);
  const loggedIn = /(^|;\s*)session=/.test(request.headers.get("Cookie") ?? "");
  const isLanding = url.pathname === "/" && !url.searchParams.has("producto") && !loggedIn;

  // La petición sigue en marcha aunque se conteste con la copia: es la que despierta la aplicación.
  const answer = forward(request, env).catch(() => null);
  ctx.waitUntil(answer);
  const awake = seenRecently() || isAwake(env);
  const response = await Promise.race([
    answer,
    Promise.resolve(awake).then((yes) => (yes ? answer : null)),
  ]);
  if (response && isOurs(response)) {
    if (isLanding && response.ok) ctx.waitUntil(refreshIfOld(env));
    return response;
  }

  lastSeen = 0;
  console.log(JSON.stringify({ event: "dormida", path: url.pathname }));
  if (isLanding || /^\/(static|portada)\//.test(url.pathname)) {
    const copy = await readCopy(url.pathname, env);
    if (copy) return copy;
  }
  if (request.headers.get("Accept")?.includes("text/html")) return waitingPage();
  await waitForApp(env);
  return forward(request, env);
}

async function write(request, env) {
  if (seenRecently() || (await isAwake(env))) return forward(request, env);
  // El acceso de prueba es público, así que puede ir en la página de espera y enviarse después.
  // Los demás formularios llevan datos personales: se retienen aquí hasta que se puedan entregar.
  const type = request.headers.get("Content-Type") ?? "";
  if (new URL(request.url).pathname === "/entrar" && type.includes("form-urlencoded")) {
    const form = await request.clone().formData();
    if (form.get("email") === DEMO_EMAIL) return waitingPage([...form]);
  }
  await waitForApp(env);
  return forward(request, env);
}

// Cloudflare añade a las páginas un script suyo que nuestra CSP bloquea; con esto no lo pone.
function untouched(response) {
  if (!response.headers.get("Content-Type")?.startsWith("text/html")) return response;
  const page = new Response(response.body, response);
  page.headers.append("Cache-Control", "no-transform");
  return page;
}

async function answer(request, env, ctx) {
  const url = new URL(request.url);
  if (url.pathname === `${COPY}/despierta`) {
    const headers = { "Cache-Control": "no-store" };
    return Response.json({ awake: await isAwake(env, 5000) }, { headers });
  }
  if (url.pathname.startsWith(`${COPY}/static/`)) {
    url.pathname = url.pathname.slice(COPY.length);
    return (await readCopy(url.pathname, env)) ?? forward(new Request(url, request), env);
  }
  const reading = request.method === "GET" || request.method === "HEAD";
  return reading ? read(request, env, ctx) : write(request, env);
}

export default {
  async fetch(request, env, ctx) {
    return untouched(await answer(request, env, ctx));
  },

  // Dos veces al día, para que la copia no envejezca si no entra nadie.
  async scheduled(event, env) {
    if (await waitForApp(env)) await refreshCopy(env);
  },
};
