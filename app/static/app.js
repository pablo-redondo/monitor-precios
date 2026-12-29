// Pequeñas mejoras comunes a todas las páginas. Sin JavaScript, todo sigue funcionando.
document.documentElement.classList.add("js");

const toast = document.querySelector("#toast");
let timer;
document.body.addEventListener("toast", (event) => {
  toast.textContent = event.detail.value;
  toast.classList.add("on");
  clearTimeout(timer);
  timer = setTimeout(() => toast.classList.remove("on"), 3200);
});
document.body.addEventListener("htmx:sendError", () => {
  document.body.dispatchEvent(new CustomEvent("toast", { detail: { value: "Sin conexión con el servidor" } }));
});

document.addEventListener("submit", (event) => {
  const question = event.target.dataset.confirm;
  if (question && !confirm(question)) return event.preventDefault();
  // Consultar una tienda tarda unos segundos: que se note que está en ello.
  const button = event.target.querySelector("button[data-wait]");
  if (button) {
    button.textContent = button.dataset.wait;
    button.setAttribute("aria-busy", "true");
  }
});

document.addEventListener("click", (event) => {
  // Elegir un producto de la tienda de prueba rellena la dirección.
  const fill = event.target.closest("[data-fill]");
  if (fill) {
    const input = document.querySelector(".add-form [name=url]");
    input.value = fill.dataset.fill;
    input.form.requestSubmit();
  }
  // Portada: al levantar la pegatina aparece el veredicto.
  const peel = event.target.closest(".peel");
  if (peel) {
    peel.setAttribute("aria-expanded", "true");
    const tag = peel.closest(".tag");
    tag.classList.add("open");
    const answer = tag.querySelector(".answer");
    answer.tabIndex = -1;
    answer.focus({ preventScroll: true });
  }
});
