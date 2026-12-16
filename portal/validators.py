"""Validadores del portal."""
from __future__ import annotations

from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

ALLOWED_URL_SCHEMES: tuple[str, ...] = ("http", "https")

_url_validator = URLValidator(schemes=list(ALLOWED_URL_SCHEMES))


def is_safe_http_url(url: str) -> bool:
    """True si la URL es absoluta, con esquema http/https y host."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme.lower() in ALLOWED_URL_SCHEMES and bool(parts.hostname)


def validate_http_url(value: str) -> None:
    """Acepta solo URLs http/https bien formadas (bloquea javascript:, data:, file:, etc.)."""
    if not is_safe_http_url(value):
        raise ValidationError("La URL debe comenzar con http:// o https:// e incluir un host.")
    _url_validator(value)
