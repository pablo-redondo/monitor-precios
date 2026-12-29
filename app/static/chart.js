// Gráfica de precios en SVG, sin librerías. Los datos llegan de la API JSON.
const box = document.querySelector("#chart");
const HEIGHT = 280;
const MARGIN = { top: 24, right: 16, bottom: 28, left: 64 };

function svg(tag, attributes = {}, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.textContent = text;
  return node;
}

// Elige marcas "redondas" (1, 2 o 5 por una potencia de 10) para el eje vertical.
function niceTicks(min, max) {
  const rough = (max - min) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((n) => n * power).find((n) => n >= rough);
  const ticks = [];
  for (let i = Math.floor(min / step); i <= Math.ceil(max / step); i++) ticks.push(i * step);
  return ticks;
}

function draw(data) {
  const money = new Intl.NumberFormat("es-ES", { style: "currency", currency: data.currency });
  const day = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short" });
  const full = new Intl.DateTimeFormat("es-ES", { dateStyle: "medium", timeStyle: "short" });
  const points = data.prices.map((p) => ({ date: new Date(p.checked_at), value: p.cents / 100 }));
  const target = data.target_cents / 100;

  const width = box.clientWidth;
  const right = width - MARGIN.right;
  const bottom = HEIGHT - MARGIN.bottom;
  const values = [...points.map((p) => p.value), target];
  const low = Math.min(...values);
  const high = Math.max(...values);
  const pad = Math.max((high - low) * 0.1, high * 0.02);
  const ticks = niceTicks(Math.max(0, low - pad), high + pad);
  const [bottomValue, topValue] = [ticks[0], ticks.at(-1)];

  const start = points[0].date.getTime();
  const span = points.at(-1).date.getTime() - start;
  const x = (p) =>
    span ? MARGIN.left + ((p.date - start) / span) * (right - MARGIN.left) : (MARGIN.left + right) / 2;
  const y = (value) =>
    bottom - ((value - bottomValue) / (topValue - bottomValue)) * (bottom - MARGIN.top);

  const root = svg("svg", {
    height: HEIGHT,
    viewBox: `0 0 ${width} ${HEIGHT}`,
    role: "img",
    tabindex: 0,
    "aria-label": `Precio de ${data.name}. Usa las flechas para recorrer los datos.`,
  });
  for (const tick of ticks) {
    root.append(svg("line", { class: "grid", x1: MARGIN.left, x2: right, y1: y(tick), y2: y(tick) }));
    root.append(svg("text", { x: MARGIN.left - 8, y: y(tick) + 4, "text-anchor": "end" }, money.format(tick)));
  }
  const first = day.format(points[0].date);
  const last = day.format(points.at(-1).date);
  if (first === last) {
    root.append(svg("text", { x: (MARGIN.left + right) / 2, y: HEIGHT - 6, "text-anchor": "middle" }, last));
  } else {
    root.append(svg("text", { x: MARGIN.left, y: HEIGHT - 6 }, first));
    root.append(svg("text", { x: right, y: HEIGHT - 6, "text-anchor": "end" }, last));
  }

  root.append(svg("line", { class: "target", x1: MARGIN.left, x2: right, y1: y(target), y2: y(target) }));
  root.append(svg("polyline", { class: "line", points: points.map((p) => `${x(p)},${y(p.value)}`).join(" ") }));
  // Halo del color del fondo para que el texto se lea aunque la línea pase por detrás.
  root.append(
    svg(
      "text",
      { x: MARGIN.left + 4, y: y(target) - 6, style: "paint-order:stroke;stroke:var(--surface);stroke-width:4px" },
      `Objetivo: ${money.format(target)}`,
    ),
  );
  const cross = svg("line", { class: "cross", y1: MARGIN.top, y2: bottom, visibility: "hidden" });
  const dot = svg("circle", { class: "dot", r: 5 });
  root.append(cross, dot);

  const tooltip = document.createElement("div");
  tooltip.className = "tooltip";
  tooltip.hidden = true;
  let selected = points.length - 1;

  function moveDot(point) {
    dot.setAttribute("cx", x(point));
    dot.setAttribute("cy", y(point.value));
  }
  function show(index) {
    selected = Math.min(Math.max(index, 0), points.length - 1);
    const point = points[selected];
    moveDot(point);
    cross.setAttribute("x1", x(point));
    cross.setAttribute("x2", x(point));
    cross.setAttribute("visibility", "visible");
    const value = document.createElement("strong");
    value.textContent = money.format(point.value);
    const lines = [full.format(point.date), `Objetivo: ${money.format(target)}`].map((text) => {
      const line = document.createElement("span");
      line.textContent = text;
      return line;
    });
    tooltip.replaceChildren(value, ...lines);
    tooltip.hidden = false;
    const left = x(point) + 12;
    const fits = left + tooltip.offsetWidth <= width;
    tooltip.style.left = `${fits ? left : Math.max(0, x(point) - 12 - tooltip.offsetWidth)}px`;
  }
  function hide() {
    tooltip.hidden = true;
    cross.setAttribute("visibility", "hidden");
    selected = points.length - 1;
    moveDot(points[selected]);
  }

  root.addEventListener("pointermove", (event) => {
    const mouse = event.clientX - root.getBoundingClientRect().left;
    let nearest = 0;
    points.forEach((p, i) => {
      if (Math.abs(x(p) - mouse) < Math.abs(x(points[nearest]) - mouse)) nearest = i;
    });
    show(nearest);
  });
  root.addEventListener("pointerleave", hide);
  root.addEventListener("focus", () => show(selected));
  root.addEventListener("blur", hide);
  root.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    show(selected + step);
  });

  moveDot(points[selected]);
  box.replaceChildren(root, tooltip);
}

try {
  const response = await fetch(box.dataset.url);
  if (!response.ok) throw new Error(`Error ${response.status}`);
  const data = await response.json();
  let lastWidth = 0;
  new ResizeObserver(() => {
    if (box.clientWidth === lastWidth) return;
    lastWidth = box.clientWidth;
    draw(data);
  }).observe(box);
} catch {
  box.textContent = "No se pudo cargar la gráfica. Los datos están en la tabla de abajo.";
}
