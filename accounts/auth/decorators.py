"""Decorador de acceso para las vistas del portal."""
from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from . import get_current_user
from .simulated import simulation_enabled

View = Callable[..., HttpResponse]


def portal_user_required(view: View) -> View:
    """Exige un usuario del portal en estado Active.

    Deja el usuario en `request.portal_user`. Si no hay usuario:
    - con el simulador disponible (DEBUG=True) redirige a elegir uno;
    - en caso contrario responde 403 (en la Etapa 1 no hay login real).
    """

    @wraps(view)
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        user = get_current_user(request)
        simulation = simulation_enabled()
        if user is None:
            if simulation:
                return redirect("accounts:simulate")
            return render(request, "portal/auth_unavailable.html", status=403)
        if not user.is_portal_active:
            return render(
                request,
                "portal/account_inactive.html",
                {"portal_user": user, "simulation": simulation},
                status=403,
            )
        request.portal_user = user  # type: ignore[attr-defined]
        return view(request, *args, **kwargs)

    return wrapper
