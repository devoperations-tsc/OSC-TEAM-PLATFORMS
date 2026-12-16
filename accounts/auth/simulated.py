"""Proveedor de autenticación SIMULADA (Etapa 1, solo desarrollo).

Guarda en la sesión el id del usuario elegido en el selector "simular usuario".
Con DEBUG=False no devuelve nunca un usuario, aunque la sesión tenga un id guardado.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpRequest

from . import reset_current_user

if TYPE_CHECKING:
    from accounts.models import User

logger = logging.getLogger(__name__)

SESSION_KEY = "simulated_user_id"


def simulation_enabled() -> bool:
    """El simulador solo existe con DEBUG=True y con el proveedor simulado activo."""
    return bool(settings.DEBUG) and settings.PORTAL_AUTH_PROVIDER.endswith(
        "SimulatedAuthProvider"
    )


class SimulatedAuthProvider:
    def get_user(self, request: HttpRequest) -> User | None:
        if not simulation_enabled():
            return None
        users = get_user_model().objects.select_related("team")
        user_id = request.session.get(SESSION_KEY)
        if user_id is not None:
            return users.filter(pk=user_id).first()
        return _default_user(users)


def _default_user(users) -> User | None:  # noqa: ANN001
    """Usuario con el que se entra si aún no se eligió ninguno (PORTAL_SIMULATED_DEFAULT_USER).

    Vacío = sin usuario por defecto: se redirige al selector.
    """
    username = getattr(settings, "PORTAL_SIMULATED_DEFAULT_USER", "")
    if not username:
        return None
    user = users.filter(username=username).first()
    if user is None:
        logger.warning("PORTAL_SIMULATED_DEFAULT_USER=%r no existe; se muestra el selector.", username)
    return user


def set_simulated_user(request: HttpRequest, user: User) -> None:
    if not simulation_enabled():
        raise RuntimeError("La simulación de usuario solo está disponible con DEBUG=True.")
    request.session[SESSION_KEY] = user.pk
    reset_current_user(request)
    logger.info("Simulación: ahora se actúa como %s", user.username)


def clear_simulated_user(request: HttpRequest) -> None:
    request.session.pop(SESSION_KEY, None)
    reset_current_user(request)
