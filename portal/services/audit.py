"""Auditoría de accesos a las webs a través de /go/."""
from __future__ import annotations

import ipaddress
import logging
from typing import TYPE_CHECKING

from django.conf import settings
from django.http import HttpRequest

from accounts.models import Team
from portal.models import AccessLog, Endpoint

if TYPE_CHECKING:
    from accounts.models import User

logger = logging.getLogger(__name__)


def _valid_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def client_ip(request: HttpRequest) -> str | None:
    """IP del cliente.

    Por defecto usa REMOTE_ADDR. La cabecera X-Forwarded-For la puede falsificar
    cualquier cliente, así que solo se confía en ella si el portal está detrás de un
    proxy propio (PORTAL_TRUST_X_FORWARDED_FOR=True).
    """
    if getattr(settings, "PORTAL_TRUST_X_FORWARDED_FOR", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            ip = _valid_ip(forwarded.split(",")[0])
            if ip:
                return ip
    return _valid_ip(request.META.get("REMOTE_ADDR", ""))


def record_access(
    request: HttpRequest,
    user: User,
    endpoint: Endpoint,
    *,
    allowed: bool,
    reason: str = "",
    browsing_team: Team | None = None,
) -> AccessLog:
    """Registra un intento de apertura (permitido o denegado)."""
    entry = AccessLog.objects.create(
        user=user,
        username=user.username,
        endpoint=endpoint,
        endpoint_name=f"{endpoint.module.name} · {endpoint.name}"[:255],
        url=endpoint.url,
        ip_address=client_ip(request),
        allowed=allowed,
        reason=reason[:255],
        browsing_team=browsing_team,
    )
    log = logger.info if allowed else logger.warning
    log(
        "Acceso %s: usuario=%s endpoint=%s ip=%s %s",
        "permitido" if allowed else "DENEGADO",
        user.username,
        endpoint.pk,
        entry.ip_address,
        reason,
    )
    return entry
