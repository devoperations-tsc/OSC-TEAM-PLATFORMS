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

  // Buscador y filtro por categoría del dashboard (en el navegador, sin recargar).
  Alpine.data("launcher", function () {
    return {
      q: "",
      cat: "",
      cards: [],
      // Módulo cuyo panel de webs está desplegado (null = ninguno).
      open: null,
      toggle: function (id) {
        this.open = this.open === id ? null : id;
      },
      isOpen: function (id) {
        return this.open === id && this.isShown(id);
      },
      init: function () {
        var el = document.getElementById("cards-data");
        this.cards = el ? JSON.parse(el.textContent) : [];
      },
      norm: function (text) {
        return text
          .toLowerCase()
          .normalize("NFD")
          .replace(/[̀-ͯ]/g, "");
      },
      get shown() {
        var q = this.norm(this.q.trim());
        var cat = this.cat;
        return this.cards
          .filter(function (c) {
            return (!q || c.search.indexOf(q) !== -1) && (!cat || c.category === cat);
          })
          .map(function (c) {
            return c.id;
          });
      },
      isShown: function (id) {
        return this.shown.indexOf(id) !== -1;
      },
      anyShown: function (ids) {
        var shown = this.shown;
        return ids.some(function (id) {
          return shown.indexOf(id) !== -1;
        });
      },
      clear: function () {
        this.q = "";
        this.cat = "";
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
