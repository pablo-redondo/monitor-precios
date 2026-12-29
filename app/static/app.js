// Pequeñas mejoras comunes a todas las páginas. Sin JavaScript, todo sigue funcionando.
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

// Si la página aún está entrando, el cambio se hace sin animar: solo cabe una transición a la vez.
document.addEventListener("htmx:beforeTransition", (event) => {
  if (document.activeViewTransition) event.preventDefault();
});

// Lo que no se puede deshacer se pregunta antes.
const dialog = document.querySelector("#confirm");
let asking = null;
dialog.addEventListener("close", () => {
  if (dialog.returnValue === "yes") {
    asking.dataset.confirmed = "";
    asking.requestSubmit();
  }
  dialog.returnValue = "";
});

document.addEventListener("submit", (event) => {
  const { confirm, detail, confirmed } = event.target.dataset;
  if (confirm && confirmed === undefined) {
    event.preventDefault();
    asking = event.target;
    dialog.querySelector("h1").textContent = confirm;
    dialog.querySelector("p").textContent = detail;
    dialog.querySelector(".danger").textContent = asking.querySelector("button").textContent;
    dialog.showModal();
    return;
  }
  // Consultar una tienda tarda unos segundos: que se note que está en ello.
  const button = event.target.querySelector("button[data-wait]");
  if (button) {
    button.textContent = button.dataset.wait;
    button.setAttribute("aria-busy", "true");
  }
});

// Elegir una sugerencia rellena la dirección y la envía.
document.addEventListener("click", (event) => {
  const fill = event.target.closest("[data-fill]");
  if (!fill) return;
  const input = document.querySelector(".add-form [name=url]");
  input.value = fill.dataset.fill;
  input.form.requestSubmit();
});
