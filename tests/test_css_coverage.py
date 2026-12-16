"""Cada clase de utilidad usada en las plantillas debe existir en el CSS compilado.

Detecta clases mal escritas y un `static/css/app.css` desactualizado (por ejemplo,
tras un reemplazo masivo que corrompa un nombre de clase).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from django.conf import settings

BASE: Path = settings.BASE_DIR
CSS = (BASE / "static" / "css" / "app.css").read_text(encoding="utf-8")

# Marcadores que Tailwind no genera como regla propia.
NON_UTILITY = {"group", "dark"}

_CLASS_ATTR = re.compile(r'(?<![\w:-])(?::)?class="([^"]*)"')
_TEMPLATE_TAGS = re.compile(r"\{%.*?%\}|\{\{.*?\}\}", re.DOTALL)
_QUOTED = re.compile(r"'([^']*)'")


def _tokens(html: str) -> set[str]:
    found: set[str] = set()
    for match in re.finditer(r'(:?)class="([^"]*)"', html):
        is_alpine_binding, value = match.groups()
        if is_alpine_binding:  # :class="cond ? 'a b' : ''" -> solo lo que va entre comillas simples
            chunks = _QUOTED.findall(value)
        else:
            chunks = [_TEMPLATE_TAGS.sub(" ", value)]
        for chunk in chunks:
            found.update(token for token in chunk.split() if token)
    return found


def _selector(token: str) -> str:
    return "." + re.sub(r"([^a-zA-Z0-9_-])", r"\\\1", token)


def _all_template_tokens() -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for path in sorted((BASE / "templates").rglob("*.html")):
        if "admin" in path.relative_to(BASE / "templates").parts:
            continue  # plantillas del admin de Django: usan su propio CSS
        result[str(path.relative_to(BASE))] = _tokens(path.read_text(encoding="utf-8"))
    return result


@pytest.mark.parametrize("template", sorted(_all_template_tokens()))
def test_classes_exist_in_compiled_css(template: str) -> None:
    missing = sorted(
        token
        for token in _all_template_tokens()[template]
        if token not in NON_UTILITY and _selector(token) not in CSS
    )
    assert not missing, f"{template}: clases sin regla en static/css/app.css: {missing}"


def test_mobile_drawer_classes_are_intact() -> None:
    """Regresión: el menú lateral debe ocultarse fuera de pantalla en móvil."""
    base = (BASE / "templates" / "base.html").read_text(encoding="utf-8")
    assert "-translate-x-full" in base and "lg:translate-x-0" in base
    assert "tranink" not in base
    assert ".-translate-x-full" in CSS
