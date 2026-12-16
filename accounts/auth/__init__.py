"""Capa de autenticación del portal.

Las vistas NUNCA leen la sesión ni `request.user` directamente: piden el usuario con
`get_current_user(request)` o usan el decorador `portal_user_required`.

El origen del usuario lo decide un *proveedor* configurable (`PORTAL_AUTH_PROVIDER`):

- Etapa 1: `accounts.auth.simulated.SimulatedAuthProvider` (selector "simular
  usuario", solo con DEBUG=True).
- Etapa 2: un proveedor de login real (sesión con contraseña, LDAP/SSO, cabeceras de
  Nginx auth_request...) sin tocar las vistas.
"""
from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING, Protocol

from django.conf import settings
from django.http import HttpRequest
from django.utils.module_loading import import_string

if TYPE_CHECKING:
    from accounts.models import User

_CACHE_ATTR = "_portal_user_cache"


class AuthProvider(Protocol):
    """Contrato mínimo que debe cumplir cualquier proveedor de autenticación."""

    def get_user(self, request: HttpRequest) -> User | None:
        """Usuario autenticado de la petición, o None."""
        ...


@lru_cache(maxsize=None)
def _load_provider(dotted_path: str) -> AuthProvider:
    return import_string(dotted_path)()


def get_provider() -> AuthProvider:
    return _load_provider(settings.PORTAL_AUTH_PROVIDER)


def get_current_user(request: HttpRequest) -> User | None:
    """Usuario actual del portal (cacheado por petición)."""
    if not hasattr(request, _CACHE_ATTR):
        setattr(request, _CACHE_ATTR, get_provider().get_user(request))
    return getattr(request, _CACHE_ATTR)


def reset_current_user(request: HttpRequest) -> None:
    """Invalida la caché de la petición (tras cambiar de usuario)."""
    if hasattr(request, _CACHE_ATTR):
        delattr(request, _CACHE_ATTR)
