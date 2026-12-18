"""Marca YOFC: solo tokens de marca, Montserrat autoalojada y logo oficial opcional."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse

from portal.templatetags import portal_ui

BASE: Path = settings.BASE_DIR
# Paleta por defecto de Tailwind: no debe usarse en ninguna plantilla.
TAILWIND_DEFAULT_COLORS = (
    "slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|"
    "blue|indigo|violet|purple|fuchsia|pink|rose"
)
# Paleta del estándar de diseño (marca YOFC) y estados de marca vigentes.
BRAND_HEX = {"#ce0f69", "#a50c54", "#009cde", "#a5c84b", "#ffb932", "#f5f6f9", "#111111", "#14151a"}


def test_templates_use_only_brand_color_tokens() -> None:
    pattern = re.compile(rf"\b(?:bg|text|border|divide|ring|fill|stroke|outline)-(?:{TAILWIND_DEFAULT_COLORS})-\d+")
    offenders = {
        f"{path.relative_to(BASE)}: {match}"
        for path in (BASE / "templates").rglob("*.html")
        for match in pattern.findall(path.read_text(encoding="utf-8"))
    }
    assert not offenders, offenders


def test_theme_defines_brand_palette_and_drops_defaults() -> None:
    css = (BASE / "assets" / "tailwind.css").read_text(encoding="utf-8").lower()
    assert "--color-*: initial" in css
    for value in BRAND_HEX:
        assert value in css, value


def test_montserrat_is_self_hosted() -> None:
    compiled = (BASE / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert "Montserrat" in compiled
    assert "../fonts/montserrat-latin-wght-normal.woff2" in compiled
    assert "fonts.googleapis" not in compiled and "http" not in compiled.split("@font-face")[1][:300]
    assert (BASE / "static" / "fonts" / "montserrat-latin-wght-normal.woff2").stat().st_size > 10_000
    assert (BASE / "static" / "fonts" / "OFL.txt").exists()


def test_no_good_text_colors_on_white() -> None:
    """Verde y amarillo nunca como color de texto en tema claro (contraste insuficiente)."""
    pattern = re.compile(r'(?<![:\w-])text-(?:success|warning|maintenance)(?:-\d+)?\b')
    for path in (BASE / "templates").rglob("*.html"):
        assert not pattern.findall(path.read_text(encoding="utf-8")), path


@pytest.mark.usefixtures("seeded")
def test_logo_is_not_recreated_and_appears_only_with_official_files(act_as, monkeypatch) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    # Sin los SVG oficiales (independiente de lo que haya en static/brand/): solo el nombre.
    monkeypatch.setattr(portal_ui.finders, "find", lambda path: None)
    assert portal_ui.brand_logo() is None
    content = client.get(reverse("portal:dashboard")).content.decode()
    assert "yofc-logo" not in content
    assert "OSC Team Platforms" in content

    monkeypatch.setattr(portal_ui.finders, "find", lambda path: f"/fake/{path}")
    content = client.get(reverse("portal:dashboard")).content.decode()
    assert "brand/yofc-logo-color.svg" in content
    assert "brand/yofc-logo-white.svg" in content
    assert 'alt="YOFC"' in content


def test_official_logo_files_are_served() -> None:
    """El repositorio ya trae los SVG oficiales: el portal los muestra."""
    assert portal_ui.brand_logo() == {
        "color": "/static/brand/yofc-logo-color.svg",
        "white": "/static/brand/yofc-logo-white.svg",
    }


def test_own_assets_are_cache_busted(client, settings, db) -> None:  # noqa: ANN001
    """app.js y app.css llevan ?v=... para que el navegador no use una copia vieja."""
    settings.DEBUG = True
    content = client.get("/dev/simular/").content.decode()
    assert "css/app.css?v=" in content
