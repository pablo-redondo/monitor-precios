// Gráfica de precios en SVG, sin librerías. El objetivo se elige arrastrando una etiqueta,
// y al moverla se ve qué días lo habrías conseguido.
const HEIGHT_PAD = { top: 26, bottom: 34, left: 68 };
const DAY = 86400;

function svg(tag, attributes = {}, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.textContent = text;
  return node;
}

// Marcas redondas (1, 2 o 5 por una potencia de 10) para el eje vertical.
function niceTicks(min, max) {
  const rough = (max - min) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((n) => n * power).find((n) => n >= rough);
  const ticks = [];
  for (let i = Math.floor(min / step); i <= Math.ceil(max / step); i++) ticks.push(i * step);
  return ticks;
}

// ¿Qué habría pasado con este objetivo? Cuenta las veces que el precio llegó a él.
export function backtest(points, target) {
  let times = 0;
  let below = false;
  for (const [, cents] of points) {
    if (cents <= target && !below) times++;
    below = cents <= target;
  }
  return times;
}

class PriceChart {
  constructor(box, data) {
    this.box = box;
    this.stage = box.closest(".stage");
    this.form = this.stage.querySelector(".target-form");
    this.day = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short" });
    this.svg = svg("svg", { role: "img" });
    this.handle = document.createElement("div");
    this.handle.className = "handle";
    Object.assign(this.handle, { tabIndex: 0, role: "slider" });
    this.handle.setAttribute("aria-label", "Precio objetivo");
    this.handle.setAttribute("aria-orientation", "vertical");
    this.ring = document.createElement("div"); // la forma de la etiqueta recorta el foco
    this.ring.className = "handle-ring";
    this.tip = document.createElement("div");
    this.tip.className = "tip";
    this.tip.hidden = true;
    box.replaceChildren(this.svg, this.handle, this.ring, this.tip);
    this.show(data);
    this.listen();
  }

  show(data) {
    this.all = data.points;
    this.name = data.name;
    this.target = Number(this.box.dataset.target);
    this.money = new Intl.NumberFormat("es-ES", { style: "currency", currency: data.currency });
    this.round = new Intl.NumberFormat("es-ES", {
      style: "currency", currency: data.currency, maximumFractionDigits: 0,
    });
    this.setRange(this.form ? 90 : 365);
  }

  setRange(days) {
    const end = this.all.at(-1)[0];
    const start = end - days * DAY;
    this.points = this.all.filter(([time]) => time >= start);
    // El precio que ya estaba vigente al empezar el periodo también se dibuja.
    const previous = this.all.findLast(([time]) => time < start);
    if (previous) this.points.unshift([start, previous[1], previous[2]]);
    this.days = Math.max(1, Math.round((end - this.points[0][0]) / DAY));
    const prices = this.points.map((p) => p[1]);
    const low = Math.min(...prices);
    const high = Math.max(...prices, ...this.points.map((p) => p[2] ?? 0));
    this.fresh = this.points.length < 2 || end - this.points[0][0] < DAY;
    const pad = Math.max((high - low) * 0.18, high * 0.06);
    this.ticks = niceTicks(Math.max(0, low - pad), high + pad / 2);
    this.min = this.ticks[0];
    this.max = this.ticks.at(-1);
    this.draw();
  }

  draw() {
    const { clientWidth: width, clientHeight: height } = this.box;
    if (!width) return;
    this.height = height;
    this.bottom = height - HEIGHT_PAD.bottom;
    // Deja sitio a la etiqueta para que no tape el precio de hoy.
    this.handle.textContent = this.money.format(this.max / 100);
    this.right = width - this.handle.offsetWidth - 8;
    this.svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    this.svg.setAttribute("aria-label", `Precio de ${this.name} ${this.days === 1 ? "hoy" : `en los últimos ${this.days} días`}`);

    // Con menos de un día de datos, el último punto sigue quedando a la derecha.
    const span = Math.max(this.points.at(-1)[0] - this.points[0][0], DAY);
    const start = this.points.at(-1)[0] - span;
    this.x = (time) => HEIGHT_PAD.left + ((time - start) / span) * (this.right - HEIGHT_PAD.left);
    this.y = (cents) =>
      this.bottom - ((cents - this.min) / (this.max - this.min)) * (this.bottom - HEIGHT_PAD.top);

    const nodes = [];
    for (const tick of this.ticks) {
      nodes.push(svg("line", { class: "grid", x1: HEIGHT_PAD.left, x2: this.right, y1: this.y(tick), y2: this.y(tick) }));
      const label = (this.ticks[1] - this.ticks[0]) % 100 ? this.money : this.round;
      nodes.push(svg("text", { x: HEIGHT_PAD.left - 10, y: this.y(tick) + 5, "text-anchor": "end" }, label.format(tick / 100)));
    }
    if (!this.fresh) nodes.push(svg("text", { x: HEIGHT_PAD.left, y: height - 6 }, this.day.format(start * 1000)));
    nodes.push(svg("text", { x: this.right, y: height - 6, "text-anchor": "end" }, "Hoy"));
    // Cada pegatina tapa el hueco entre el precio de antes y el de verdad: eso es el descuento.
    for (const [i, [from, to, cents, list]] of this.sales().entries()) {
      nodes.push(this.paint(`sale-${i}`, (to - from) / DAY));
      nodes.push(svg("rect", { fill: `url(#sale-${i})`, x: this.x(from), width: Math.max(this.x(to) - this.x(from), 6), y: this.y(list), height: this.y(cents) - this.y(list) }));
    }
    // El precio "antes" que anuncia la tienda, tramo a tramo.
    this.points.forEach(([time, , list], i) => {
      const next = this.points[i + 1]?.[0] ?? time;
      if (list) nodes.push(svg("line", { class: "before", x1: this.x(time), x2: Math.max(this.x(next), this.x(time) + 4), y1: this.y(list), y2: this.y(list) }));
    });
    const listed = this.points.findLast((p) => p[2]);
    if (listed) {
      const text = `Antes: ${this.money.format(listed[2] / 100)}`;
      nodes.push(svg("text", { x: this.right, y: this.y(listed[2]) - 9, "text-anchor": "end" }, text));
    }
    this.hit = svg("path", { class: "hit" });
    this.aim = svg("line", { class: "aim", x1: HEIGHT_PAD.left, x2: width - 20 });
    this.cross = svg("line", { class: "cross", y1: HEIGHT_PAD.top, y2: this.bottom, visibility: "hidden" });
    this.dot = svg("circle", { class: "dot", r: 5 });
    nodes.push(this.hit, svg("path", { class: "line", d: this.steps((cents) => this.y(cents)) }), this.aim, this.cross, this.dot);
    this.svg.replaceChildren(...nodes);
    this.leave();
    this.update();
  }

  // La pegatina empieza roja y se decolora con los días, igual que en la lista (tape.py).
  paint(id, days) {
    const gradient = svg("linearGradient", { id });
    for (let i = 0; i <= 6; i++) {
      const faded = 100 * (1 - Math.exp((-days * i) / 6 / 40));
      const stop = svg("stop", { offset: i / 6 });
      stop.style.stopColor = `color-mix(in oklab, var(--fresh), var(--faded) ${faded.toFixed()}%)`;
      gradient.append(stop);
    }
    return gradient;
  }

  // Tramos en los que la tienda anunciaba un precio "antes". Otro precio es otra pegatina.
  sales() {
    const result = [];
    this.points.forEach(([time, cents, list], i) => {
      if (!list) return;
      const next = this.points[i + 1]?.[0] ?? time;
      if (i && this.points[i - 1][2] && this.points[i - 1][1] === this.points[i][1]) result.at(-1)[1] = next;
      else result.push([time, next, cents, list]);
    });
    return result;
  }

  // Línea escalonada: el precio se mantiene hasta que cambia.
  steps(y) {
    return this.points
      .map(([time, cents], i) => (i ? `H${this.x(time)}V${y(cents)}` : `M${this.x(time)} ${y(cents)}`))
      .join("");
  }

  update() {
    const shown = Math.min(Math.max(this.target, this.min), this.max);
    const y = this.y(shown);
    this.aim.setAttribute("y1", y);
    this.aim.setAttribute("y2", y);
    this.handle.style.top = this.ring.style.top = `${y}px`;
    this.handle.textContent = this.money.format(this.target / 100);
    this.ring.style.width = `${this.handle.offsetWidth + 10}px`;
    this.handle.setAttribute("aria-valuemin", this.min / 100);
    this.handle.setAttribute("aria-valuemax", this.max / 100);
    this.handle.setAttribute("aria-valuenow", this.target / 100);
    this.handle.setAttribute("aria-valuetext", this.money.format(this.target / 100));
    // Lo que queda entre el objetivo y el precio, cuando el precio está por debajo.
    const area = this.steps((cents) => Math.max(this.y(cents), y));
    this.hit.setAttribute("d", `${area}V${y}H${this.x(this.points[0][0])}Z`);
    this.explain();
  }

  explain() {
    const output = this.stage.querySelector(".backtest");
    const times = backtest(this.points, this.target);
    const price = this.money.format(this.target / 100);
    const prices = this.points.map((p) => p[1]).sort((a, b) => a - b);
    const saving = prices[Math.floor(prices.length / 2)] - this.target;
    let text;
    if (this.fresh) {
      text = "Lo vigilamos desde hoy. La gráfica irá creciendo con cada consulta.";
    } else if (!times) {
      text = `A ${price} no lo habrías conseguido ni una vez en ${this.days} días.`;
    } else if (this.points.every((p) => p[1] <= this.target)) {
      text = `A ${price} lo habrías comprado cualquier día. Puedes pedir más.`;
    } else {
      text = `A ${price} lo habrías conseguido ${times === 1 ? "una vez" : `${times} veces`} en ${this.days} días`;
      text += saving > 0 ? `, ahorrando al menos ${this.money.format(saving / 100)}.` : ".";
    }
    output.textContent = text;
  }

  setTarget(cents, save) {
    this.target = Math.round(Math.min(Math.max(cents, this.min, 1), this.max));
    this.update();
    if (!this.form) return;
    this.form.elements.target.value = (this.target / 100).toFixed(2).replace(".", ",");
    if (save) this.form.requestSubmit();
  }

  hover(event) {
    const x = event.clientX - this.box.getBoundingClientRect().left;
    if (x > this.right + 12) return this.leave();
    let point = this.points[0];
    for (const p of this.points) if (this.x(p[0]) <= x + 2) point = p;
    this.mark(point);
    this.cross.setAttribute("visibility", "visible");
    this.cross.setAttribute("x1", this.x(point[0]));
    this.cross.setAttribute("x2", this.x(point[0]));
    const price = document.createElement("b");
    price.textContent = this.money.format(point[1] / 100);
    const detail = [this.day.format(point[0] * 1000)];
    if (point[2]) detail.push(`dicen que antes ${this.money.format(point[2] / 100)}`);
    this.tip.replaceChildren(price, detail.join(", "));
    this.tip.hidden = false;
    const left = this.x(point[0]) + 14;
    const fits = left + this.tip.offsetWidth < this.right;
    this.tip.style.left = `${fits ? left : Math.max(0, left - 28 - this.tip.offsetWidth)}px`;
  }

  leave() {
    this.tip.hidden = true;
    this.cross.setAttribute("visibility", "hidden");
    this.mark(this.points.at(-1));
  }

  mark(point) {
    this.dot.setAttribute("cx", this.x(point[0]));
    this.dot.setAttribute("cy", this.y(point[1]));
  }

  listen() {
    const { handle } = this;
    let grab = null;
    handle.addEventListener("pointerdown", (event) => {
      handle.setPointerCapture(event.pointerId);
      grab = event.clientY - handle.getBoundingClientRect().top - handle.offsetHeight / 2;
    });
    handle.addEventListener("pointermove", (event) => {
      if (grab === null) return;
      const y = event.clientY - grab - this.box.getBoundingClientRect().top;
      const ratio = (this.bottom - y) / (this.bottom - HEIGHT_PAD.top);
      const cents = this.min + ratio * (this.max - this.min);
      const step = this.max - this.min > 2000 ? 50 : 5;
      this.setTarget(Math.round(cents / step) * step);
    });
    const drop = () => {
      if (grab === null) return;
      grab = null;
      this.setTarget(this.target, true);
    };
    handle.addEventListener("pointerup", drop);
    handle.addEventListener("pointercancel", drop);

    let saving;
    handle.addEventListener("keydown", (event) => {
      const small = Math.max(1, Math.round((this.max - this.min) / 100));
      const move = { ArrowUp: small, ArrowRight: small, ArrowDown: -small, ArrowLeft: -small, PageUp: small * 10, PageDown: -small * 10 }[event.key];
      if (!move) return;
      event.preventDefault();
      this.setTarget(this.target + move);
      clearTimeout(saving);
      saving = setTimeout(() => this.setTarget(this.target, true), 700);
    });

    this.svg.addEventListener("pointermove", (event) => this.hover(event));
    this.svg.addEventListener("pointerdown", (event) => this.hover(event));
    this.svg.addEventListener("pointerleave", () => this.leave());

    this.stage.addEventListener("click", ({ target }) => {
      if (target.dataset.days) {
        for (const b of this.stage.querySelectorAll("[data-days]")) b.setAttribute("aria-pressed", b === target);
        this.setRange(Number(target.dataset.days));
      }
      if (target.dataset.suggest) this.setTarget(Number(target.dataset.suggest), true);
    });
    this.form?.elements.target.addEventListener("change", ({ target }) => {
      const cents = Math.round(Number(target.value.replace(",", ".")) * 100);
      if (cents > 0) {
        this.target = cents;
        this.update();
      }
    });
    let width = this.box.clientWidth;
    new ResizeObserver(() => {
      if (this.box.clientWidth === width) return;
      width = this.box.clientWidth;
      this.draw();
    }).observe(this.box);
    document.fonts.ready.then(() => this.draw());
  }
}

const charts = new WeakMap();

// Pinta en la caja el producto que indica `data-url`, y sirve también para cambiarlo.
export async function openChart(box) {
  const { url } = box.dataset;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`Error ${response.status}`);
    const data = await response.json();
    if (box.dataset.url !== url) return; // mientras llegaba se eligió otro
    if (charts.has(box)) charts.get(box).show(data);
    else charts.set(box, new PriceChart(box, data));
  } catch (error) {
    console.error(error);
    if (!charts.has(box)) box.textContent = "No se pudo cargar la gráfica.";
  }
}

for (const box of document.querySelectorAll(".chart")) openChart(box);
