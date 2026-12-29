// Lo que se ve si alguien entra más allá de la portada antes de que la aplicación despierte.
// Pregunta cada dos segundos y continúa sola, sin que haya que volver a pulsar nada.
const escape = (text) => text.replace(/[&<>"]/g, (char) => `&#${char.charCodeAt(0)};`);

const STYLE = `
@font-face { font-family: Anybody; src: url(/copia/static/anybody.woff2); font-weight: 100 900; font-stretch: 50% 150%; }
@font-face { font-family: Familjen; src: url(/copia/static/familjen.woff2); font-weight: 400 700; }
@view-transition { navigation: auto; }
* { box-sizing: border-box; margin: 0; }
body { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr); align-items: center; gap: clamp(2rem, 6vw, 7rem); min-height: 100vh; min-height: 100svh; padding: clamp(1.25rem, 5vw, 5rem); background: #dfe8f8; color: #17148c; font: 450 1.125rem/1.5 Familjen, system-ui, sans-serif; }
h1 { font: 850 clamp(3rem, 7.4vw, 7rem)/.9 Anybody, Impact, sans-serif; font-stretch: 54%; text-wrap: balance; }
p { max-width: 36ch; margin-top: 1.4rem; font-size: clamp(1.15rem, 1.5vw, 1.35rem); line-height: 1.4; text-wrap: pretty; }
a { color: inherit; text-underline-offset: 4px; }
button { min-height: 3.25rem; margin-top: 1.4rem; padding: .5rem 1.5rem; border: 0; background: #17148c; color: #fff; font: 700 1.125rem Familjen, sans-serif; }
:focus-visible { outline: 3px solid #17148c; outline-offset: 3px; }
.shop { position: relative; width: 100%; max-width: 40rem; aspect-ratio: 1.12; justify-self: end; overflow: clip; border: solid #17148c; border-width: 0 10px 10px; background: #fff; }
.awning { position: absolute; inset: 0 -1px auto; z-index: 2; height: 20%; background: repeating-linear-gradient(90deg, #ff4152 0 12.5%, #fff 12.5% 25%); -webkit-mask: radial-gradient(50% 100% at 50% 0, #000 97%, #0000) 0 100% / 12.5% 30% repeat-x, linear-gradient(#000 0 0) 0 0 / 100% 71% no-repeat; mask: radial-gradient(50% 100% at 50% 0, #000 97%, #0000) 0 100% / 12.5% 30% repeat-x, linear-gradient(#000 0 0) 0 0 / 100% 71% no-repeat; }
.disc { position: absolute; left: 50%; bottom: 9%; display: grid; place-content: center; width: 54%; aspect-ratio: 1; translate: -50% 0; border-radius: 50%; background: #ffe500; font: 850 clamp(4rem, 13vw, 12rem)/.8 Anybody, Impact, sans-serif; font-stretch: 50%; }
.shutter { position: absolute; inset: 10% 0 0; background: repeating-linear-gradient(#b5cdec 0 calc(9% - 3px), #17148c calc(9% - 3px) 9%); border-bottom: 12px solid #17148c; translate: 0 -8%; }
@media (prefers-reduced-motion: no-preference) {
  .shutter { animation: lift 55s cubic-bezier(.2, .5, .4, 1) both; }
}
@keyframes lift { from { translate: 0 0; } to { translate: 0 -82%; } }
@media (max-width: 760px) {
  body { grid-template-columns: minmax(0, 1fr); align-content: center; }
  .shop { order: -1; justify-self: start; max-width: 22rem; }
  .disc { font-size: 32vw; font-size: min(32vw, 8rem); }
}`;

const SCRIPT = `
const form = document.querySelector("form");
const late = Date.now() + 90000;
async function check() {
  try {
    const response = await fetch("/copia/despierta", { cache: "no-store" });
    if ((await response.json()).awake) return form ? form.submit() : location.reload();
  } catch {}
  if (Date.now() > late) document.querySelector(".late").hidden = false;
  setTimeout(check, 2000);
}
check();`;

export function waitingPage(fields) {
  const nonce = crypto.randomUUID();
  const inputs = fields
    ?.map(([name, value]) => `<input type="hidden" name="${escape(name)}" value="${escape(value)}">`)
    .join("");
  const form = fields
    ? `<form action="/entrar" method="post">${inputs}<noscript><button>Entrar</button></noscript></form>`
    : "";
  const refresh = fields ? "" : '<noscript><meta http-equiv="refresh" content="10"></noscript>';
  const html = `<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Abriendo · Monitor de precios</title>
<link rel="icon" href="/copia/static/icon.svg" type="image/svg+xml">
${refresh}
<style nonce="${nonce}">${STYLE}</style>
</head>
<body>
<main>
<h1>Estamos subiendo la persiana</h1>
<p role="status">La web se apaga cuando no hay visitas y tarda alrededor de un minuto en abrir. En cuanto esté, sigues donde ibas.</p>
<p class="late" role="status" hidden>Está tardando más de lo normal. Puedes seguir esperando o <a href="/">volver a la portada</a>.</p>
${form}
</main>
<div class="shop" aria-hidden="true"><span class="disc">%</span><span class="shutter"></span><span class="awning"></span></div>
<script nonce="${nonce}">${SCRIPT}</script>
</body>
</html>`;
  return new Response(html, {
    status: 503,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "Retry-After": "10",
      "Referrer-Policy": "same-origin",
      "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy":
        `default-src 'self'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}'; ` +
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    },
  });
}
