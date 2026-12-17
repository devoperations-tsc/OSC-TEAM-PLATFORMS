// Aplica el tema antes de pintar la página (evita el parpadeo claro/oscuro).
(function () {
  var theme = null;
  try {
    theme = localStorage.getItem("theme");
  } catch (e) {}
  var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  if (theme === "dark" || (!theme && prefersDark)) {
    document.documentElement.classList.add("dark");
  }
})();

// Menú lateral plegado (solo íconos) en escritorio: se recuerda entre páginas.
(function () {
  try {
    if (localStorage.getItem("menuPlegado") === "1") document.documentElement.classList.add("menu-mini");
  } catch (e) {}
})();
