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
