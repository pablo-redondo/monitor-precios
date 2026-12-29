// Una pegatina que se despega como el papel. El pliegue es la mediatriz entre el punto
// que se levanta (A) y el sitio adonde lo has llevado (P): lo que queda a un lado sigue
// pegado y lo del otro se ve reflejado, por detrás.
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const REACH = 1.5; // cuánto avanza el pliegue por cada píxel que mueves el dedo
const LIFT = { x: -0.224, y: -0.168 }; // la esquina ya viene un poco levantada, en radios
const REST = Math.hypot(LIFT.x, LIFT.y) * REACH;

class Sticker {
  constructor(box) {
    this.box = box;
    this.front = box.querySelector(".front");
    this.back = box.querySelector(".back");
    this.under = box.querySelector(".under");
    this.reset();
    this.listen();
    new ResizeObserver(() => this.measure()).observe(box);
  }

  measure() {
    this.radius = this.box.clientWidth / 2;
    if (this.radius && !this.gone) this.draw();
  }

  // `pull` es la distancia de A a P en radios; con 4 la pegatina ha dado la vuelta entera.
  reset() {
    cancelAnimationFrame(this.frame);
    this.gone = false;
    this.direction = { x: -0.8, y: -0.6 };
    this.pull = REST;
    this.box.classList.remove("gone");
    this.measure();
  }

  draw() {
    const { radius: r, direction: n, pull } = this;
    // A está en el borde, justo al lado contrario de hacia donde tiras.
    const fold = { x: r - n.x * r + (n.x * pull * r) / 2, y: r - n.y * r + (n.y * pull * r) / 2 };
    const far = r * 6;
    const half = (side) => {
      const corner = (along, away) =>
        `${fold.x - n.y * along * far + n.x * away * far}px ${fold.y + n.x * along * far + n.y * away * far}px`;
      return `polygon(${corner(1, 0)}, ${corner(-1, 0)}, ${corner(-1, side)}, ${corner(1, side)})`;
    };
    this.front.style.clipPath = half(1);
    this.back.style.clipPath = half(-1);
    const dot = 2 * (fold.x * n.x + fold.y * n.y);
    this.back.style.transform = `matrix(${1 - 2 * n.x * n.x}, ${-2 * n.x * n.y}, ${-2 * n.x * n.y}, ${1 - 2 * n.y * n.y}, ${dot * n.x}, ${dot * n.y})`;
    // Luz sobre la curva del papel, medida desde el pliegue.
    const length = 2 * r * (Math.abs(n.x) + Math.abs(n.y));
    const at = length / 2 + (fold.x - r) * n.x + (fold.y - r) * n.y;
    this.back.style.setProperty("--angle", `${Math.atan2(n.x, -n.y)}rad`);
    this.back.style.setProperty("--at", `${at}px`);
    this.box.style.setProperty("--p", Math.min(1, Math.max(0, (pull - REST) / 1.6)).toFixed(3));
  }

  animate(target, duration, done) {
    cancelAnimationFrame(this.frame);
    if (calm.matches) duration = 0;
    const from = this.pull;
    const started = performance.now();
    const step = (time) => {
      const t = duration ? Math.min(1, Math.max(0, time - started) / duration) : 1;
      this.pull = from + (target - from) * (1 - (1 - t) ** 3);
      this.draw();
      if (t < 1) this.frame = requestAnimationFrame(step);
      else done?.();
    };
    this.frame = requestAnimationFrame(step);
  }

  peel() {
    if (this.gone) return;
    this.gone = true;
    this.animate(4.2, 900, () => {
      this.box.classList.add("gone");
      this.under.focus({ preventScroll: true });
    });
  }

  // Se escucha en toda la caja y no solo en la pegatina: la esquina levantada es por donde
  // apetece tirar, y ahí la pegatina ya no está.
  listen() {
    let start = null;
    let dragging = false;
    this.box.addEventListener("pointerdown", (event) => {
      if (this.gone || event.button) return;
      start = { x: event.clientX, y: event.clientY };
      dragging = false;
    });
    this.box.addEventListener("pointermove", (event) => {
      if (!event.buttons) start = null; // se soltó fuera de la caja
      if (!start) return;
      const x = event.clientX - start.x;
      const y = event.clientY - start.y;
      if (!dragging) {
        if (Math.hypot(x, y) < 6) return;
        dragging = true;
        this.box.setPointerCapture(event.pointerId);
        cancelAnimationFrame(this.frame);
      }
      // Se suma lo que ya estaba levantado para que el papel no dé un salto al cogerlo.
      const to = { x: x / this.radius + LIFT.x, y: y / this.radius + LIFT.y };
      const distance = Math.hypot(to.x, to.y) || 0.01;
      this.direction = { x: to.x / distance, y: to.y / distance };
      this.pull = distance * REACH;
      this.draw();
    });
    const drop = (event) => {
      if (!start) return;
      start = null;
      if (!dragging) return;
      if (event.type === "pointerup" && this.pull > 1) this.peel();
      else this.animate(REST, 350);
    };
    this.box.addEventListener("pointerup", drop);
    this.box.addEventListener("pointercancel", drop);
    // Sin arrastrar (un toque, o Intro con el teclado) se despega sola.
    this.box.addEventListener("click", () => {
      if (dragging) dragging = false;
      else this.peel();
    });
  }
}

const cases = [...document.querySelectorAll(".case")];
const stickers = cases.map((item) => new Sticker(item.querySelector(".peel")));
let shown = 0;
document.querySelector(".next")?.addEventListener("click", () => {
  const change = () => {
    cases[shown].hidden = true;
    shown = (shown + 1) % cases.length;
    cases[shown].hidden = false;
    stickers[shown].reset();
  };
  if (document.startViewTransition && !calm.matches) document.startViewTransition(change);
  else change();
});
