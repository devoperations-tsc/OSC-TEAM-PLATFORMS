"""Health check opcional de endpoints (PORTAL_HEALTHCHECK_ENABLED).

Comprueba desde el SERVIDOR del portal si la web responde. Es solo un indicador: que
el portal llegue a una web no garantiza que el navegador del usuario también llegue.

- Timeout corto y resultado en caché para no saturar las webs de destino.
- No sigue redirecciones: un 3xx ya demuestra que la web responde.
- Solo consulta URLs http/https (las mismas que valida el modelo).
"""
from __future__ import annotations

import hashlib
import logging
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from portal.models import Endpoint
from portal.validators import is_safe_http_url

logger = logging.getLogger(__name__)

USER_AGENT = "OSC-Team-Platforms-HealthCheck/1.0"


@dataclass(frozen=True)
class HealthStatus:
    up: bool
    detail: str
    checked_at: datetime


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None  # urllib lanza HTTPError 3xx, que se trata como "responde"


def healthcheck_enabled() -> bool:
    return bool(getattr(settings, "PORTAL_HEALTHCHECK_ENABLED", False))


def _cache_key(endpoint: Endpoint) -> str:
    digest = hashlib.sha256(endpoint.url.encode("utf-8")).hexdigest()[:16]
    return f"portal:health:{endpoint.pk}:{digest}"


def _probe(url: str) -> tuple[bool, str]:
    """Hace la petición real. Devuelve (responde, detalle)."""
    if not is_safe_http_url(url):
        return False, "URL no válida"

    handlers: list[urllib.request.BaseHandler] = [_NoRedirect()]
    if not settings.PORTAL_HEALTHCHECK_VERIFY_TLS:
        # Certificados internos autofirmados: solo afecta al health check.
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        handlers.append(urllib.request.HTTPSHandler(context=context))
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310

    try:
        with opener.open(request, timeout=settings.PORTAL_HEALTHCHECK_TIMEOUT) as response:
            return True, f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        # La web contestó. 3xx/4xx (login, redirección) cuentan como "en línea".
        return exc.code < 500, f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason):
            return False, "Sin respuesta (tiempo agotado)"
        return False, "Sin conexión"


def check_endpoint(endpoint: Endpoint, *, force: bool = False) -> HealthStatus:
    """Estado del endpoint, con caché de PORTAL_HEALTHCHECK_CACHE_SECONDS."""
    key = _cache_key(endpoint)
    if not force:
        cached = cache.get(key)
        if cached is not None:
            return cached

    up, detail = _probe(endpoint.url)
    status = HealthStatus(up=up, detail=detail, checked_at=timezone.now())
    cache.set(key, status, settings.PORTAL_HEALTHCHECK_CACHE_SECONDS)
    logger.info("Health check endpoint=%s up=%s (%s)", endpoint.pk, up, detail)
    return status
