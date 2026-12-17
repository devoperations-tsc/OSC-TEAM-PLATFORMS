// Componentes Alpine del portal.
document.addEventListener("alpine:init", function () {
  // Tema claro/oscuro, recordado por navegador.
  Alpine.data("theme", function () {
    return {
      dark: document.documentElement.classList.contains("dark"),
      toggle: function () {
        this.dark = !this.dark;
        document.documentElement.classList.toggle("dark", this.dark);
        try {
          localStorage.setItem("theme", this.dark ? "dark" : "light");
        } catch (e) {}
      },
    };
  });

  // Buscador de webs del Inicio (en el navegador, sin recargar).
  Alpine.data("launcher", function () {
    return {
      q: "",
      items: [],
      init: function () {
        var el = document.getElementById("search-data");
        this.items = el ? JSON.parse(el.textContent) : [];
      },
      norm: function (text) {
        return text
          .toLowerCase()
          .normalize("NFD")
          .replace(/[\u0300-\u036f]/g, "");
      },
      get searching() {
        return this.q.trim() !== "";
      },
      // Todas las palabras deben aparecer (en cualquier orden): "noc 20.46".
      get shown() {
        var words = this.norm(this.q.trim()).split(/\s+/).filter(Boolean);
        if (!words.length) return [];
        return this.items
          .filter(function (item) {
            return words.every(function (w) {
              return item.search.indexOf(w) !== -1;
            });
          })
          .map(function (item) {
            return item.id;
          });
      },
      isShown: function (id) {
        return this.shown.indexOf(id) !== -1;
      },
      clear: function () {
        this.q = "";
      },
      // Enter en el buscador: abre la primera web que se puede abrir.
      openFirst: function () {
        var links = this.$refs.results ? this.$refs.results.querySelectorAll("a[data-open]") : [];
        for (var i = 0; i < links.length; i++) {
          if (links[i].offsetParent !== null) {
            links[i].click();
            return;
          }
        }
      },
      // Atajo "/": enfoca el buscador, salvo que ya se esté escribiendo en un campo.
      focusSearch: function (event) {
        if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
        var t = event.target;
        var tag = t && t.tagName ? t.tagName.toLowerCase() : "";
        if (tag === "input" || tag === "textarea" || tag === "select" || (t && t.isContentEditable)) return;
        event.preventDefault();
        this.$refs.search.focus();
        this.$refs.search.select();
      },
    };
  });
});

// Favoritos: al marcar o desmarcar una estrella, todas las estrellas de esa misma web
// en la página quedan iguales (la que se pulsó ya la reemplazó HTMX).
document.addEventListener("favoritos-cambiados", function (event) {
  var detail = event.detail || {};
  if (detail.id === undefined) return;
  var forms = document.querySelectorAll('form[data-fav="' + detail.id + '"]');
  forms.forEach(function (form) {
    var button = form.querySelector("button");
    var svg = button && button.querySelector("svg");
    if (!button || !svg) return;
    var name = form.getAttribute("data-name") || "";
    var fav = !!detail.favorite;
    var wanted = form.querySelector('input[name="favorite"]');
    if (wanted) wanted.value = fav ? "0" : "1";
    button.setAttribute("aria-pressed", fav ? "true" : "false");
    button.setAttribute("aria-label", (fav ? "Quitar " : "Agregar ") + name + (fav ? " de favoritos" : " a favoritos"));
    button.setAttribute("title", fav ? "Quitar de favoritos" : "Agregar a favoritos");
    button.classList.toggle("text-primary-text", fav);
    button.classList.toggle("text-ink-3", !fav);
    button.classList.toggle("hover:text-ink-2", !fav);
    svg.classList.toggle("fill-current", fav);
  });
});

// Al volver con «Atrás» el navegador puede mostrar una copia vieja de la página:
// se recarga para que las estrellas reflejen los favoritos reales.
window.addEventListener("pageshow", function (event) {
  if (event.persisted && document.querySelector("form[data-fav]")) window.location.reload();
});
