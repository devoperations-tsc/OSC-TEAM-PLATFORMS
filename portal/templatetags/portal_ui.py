"""Etiquetas de plantilla de la interfaz del portal."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import SafeString, mark_safe

register = template.Library()

# Sprite de Lucide (licencia ISC) incluido en el repositorio: sin CDN ni peticiones extra.
SPRITE_FILE = Path(__file__).resolve().parent.parent / "icons" / "lucide-sprite.svg"
FALLBACK_ICON = "box"
# Nombres del catálogo que no existen tal cual en Lucide.
ICON_ALIASES: dict[str, str] = {"file-chart": "file-chart-column"}

_SYMBOL_RE = re.compile(r'<symbol id="([a-z0-9-]+)">(.*?)</symbol>', re.DOTALL)
_SPACES_RE = re.compile(r"\s+")


@lru_cache(maxsize=1)
def _symbols() -> dict[str, str]:
    """Contenido SVG de cada ícono del sprite local (vacío si no se puede leer)."""
    try:
        text = SPRITE_FILE.read_text(encoding="utf-8")
    except OSError:
        return {}
    return {name: _SPACES_RE.sub(" ", body).strip() for name, body in _SYMBOL_RE.findall(text)}


def resolve_icon(name: str) -> str:
    """Nombre de ícono válido: aplica alias y cae en uno genérico si no existe."""
    name = ICON_ALIASES.get(name, name)
    return name if name in _symbols() else FALLBACK_ICON


@register.simple_tag
def asset(path: str) -> str:
    """URL de un estático propio con ?v=<fecha de modificación>.

    Evita que el navegador siga usando una copia vieja de app.js / app.css tras
    una actualización (el archivo cambia, la URL también).
    """
    found = finders.find(path)
    url = static(path)
    if not found:
        return url
    try:
        return f"{url}?v={int(Path(found).stat().st_mtime)}"
    except OSError:
        return url


@register.simple_tag
def icon(name: str, css: str = "h-5 w-5") -> SafeString:
    """Ícono Lucide en línea (hereda el color del texto)."""
    # El contenido viene del sprite versionado en el repo, nunca de datos de usuario.
    paths = mark_safe(_symbols().get(resolve_icon(name), ""))  # noqa: S308
    return format_html(
        '<svg class="{}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
        'aria-hidden="true" focusable="false">{}</svg>',
        css,
        paths,
    )


# Logo oficial de YOFC. No se versiona un logo recreado: el portal muestra el SVG
# oficial solo si el área de marca lo entrega y se copia en static/brand/.
BRAND_LOGO_COLOR = "brand/yofc-logo-color.svg"  # a color con slogan, para fondo claro
BRAND_LOGO_WHITE = "brand/yofc-logo-white.svg"  # blanco, para fondo oscuro


@register.simple_tag
def brand_logo() -> dict[str, str] | None:
    """URLs del logo oficial (claro/oscuro), o None si los archivos no están."""
    if finders.find(BRAND_LOGO_COLOR) and finders.find(BRAND_LOGO_WHITE):
        return {"color": static(BRAND_LOGO_COLOR), "white": static(BRAND_LOGO_WHITE)}
    return None


@register.filter
def short_when(value) -> str:  # noqa: ANN001
    """Hora corta de un aviso: «10:08» si es de hoy, «17/12 10:08» si no."""
    if not value:
        return ""
    local = timezone.localtime(value)
    if local.date() == timezone.localdate():
        return local.strftime("%H:%M")
    return local.strftime("%d/%m %H:%M")


@register.filter
def has_active(group, module) -> bool:  # noqa: ANN001
    """¿El grupo del menú contiene el módulo que se está viendo? (lo abre por defecto)."""
    return group.has_module(module if hasattr(module, "pk") else None)
