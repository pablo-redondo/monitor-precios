// La portada habla siempre de un solo producto. Al elegir otro cambian a la vez la pegatina,
// su fila en el escaparate y su gráfica.
import { openChart } from "./chart.js";
import { calm, Sticker } from "./peel.js";

const cases = [...document.querySelectorAll(".case")];
const rows = [...document.querySelectorAll(".landing .row")];
const chart = document.querySelector(".chart");
const stickers = new Map(cases.map((item) => [item, new Sticker(item.querySelector(".peel"))]));
const seen = new Set();

function choose(id) {
  seen.add(id);
  for (const item of cases) {
    item.hidden = item.dataset.id !== id;
    if (!item.hidden) stickers.get(item).reset();
  }
  for (const row of rows) {
    if (row.dataset.id !== id) {
      row.removeAttribute("aria-current");
      continue;
    }
    row.setAttribute("aria-current", "true");
    document.querySelector(".stage-name").textContent = row.querySelector("h3").textContent;
    chart.dataset.url = `/portada/${id}.json`;
    chart.dataset.target = row.dataset.target;
    openChart(chart);
  }
}

// El siguiente es uno que no se haya visto, mejor si es de otra tienda.
document.querySelector(".next")?.addEventListener("click", () => {
  const current = cases.find((item) => !item.hidden);
  seen.add(current.dataset.id);
  if (seen.size === cases.length) seen.clear();
  const rest = cases.filter((item) => item !== current && !seen.has(item.dataset.id));
  const next = rest.find((item) => item.dataset.store !== current.dataset.store) ?? rest[0];
  if (document.startViewTransition && !calm.matches) {
    document.startViewTransition(() => choose(next.dataset.id));
  } else choose(next.dataset.id);
});

for (const row of rows) {
  row.querySelector("a").addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return; // abrir en otra pestaña
    event.preventDefault();
    choose(row.dataset.id);
    document.querySelector("#precio").scrollIntoView();
  });
}

// El menú marca la sección que se está leyendo.
const links = new Map([...document.querySelectorAll("a.section")].map((a) => [a.hash.slice(1), a]));
const watcher = new IntersectionObserver(
  (entries) => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting) links.get(target.id).setAttribute("aria-current", "true");
      else links.get(target.id).removeAttribute("aria-current");
    }
  },
  { rootMargin: "-40% 0px -59% 0px" },
);
for (const id of links.keys()) watcher.observe(document.getElementById(id));
