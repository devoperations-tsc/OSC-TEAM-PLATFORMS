"""Vistas del portal: dashboard, módulo, cambio de área, favoritos y redirección."""
from __future__ import annotations

import logging
from typing import Any

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.auth.decorators import portal_user_required
from accounts.models import Team
from portal.models import Endpoint, Favorite, Module
from portal.services import launcher
from portal.services.audit import record_access
from portal.services.health import check_endpoint, healthcheck_enabled
from portal.services.visibility import (
    cross_team_browsing_enabled,
    decide,
    endpoints_for_area,
)
from portal.validators import is_safe_http_url

logger = logging.getLogger(__name__)


def _render(
    request: HttpRequest, template: str, context: dict[str, Any], shell: launcher.Shell
) -> HttpResponse:
    return render(request, template, {"shell": shell, "portal_user": shell.user, **context})


@require_GET
@portal_user_required
def dashboard(request: HttpRequest) -> HttpResponse:
    user = request.portal_user  # type: ignore[attr-defined]
    shell = launcher.build_shell(request, user)
    categories = sorted({card.module.category for card in shell.cards if card.module.category})
    groups: dict[str, list[launcher.ModuleCard]] = {}
    for card in shell.cards:
        groups.setdefault(card.module.category, []).append(card)
    # Sin categoría al final; si ninguna tiene categoría hay un único grupo sin título.
    card_groups = [
        {"name": name, "cards": cards, "ids": [card.module.pk for card in cards]}
        for name, cards in sorted(groups.items(), key=lambda kv: (kv[0] == "",))
    ]
    cards_data = [
        {"id": card.module.pk, "search": card.search_text, "category": card.module.category}
        for card in shell.cards
    ]
    return _render(
        request,
        "portal/dashboard.html",
        {
            "categories": categories,
            "card_groups": card_groups,
            "cards_data": cards_data,
            "favorites": launcher.favorite_items(user, shell.browsing_team),
            "recents": launcher.recent_items(user, shell.browsing_team),
        },
        shell,
    )


@require_GET
@portal_user_required
def module_detail(request: HttpRequest, slug: str) -> HttpResponse:
    user = request.portal_user  # type: ignore[attr-defined]
    module = get_object_or_404(Module, slug=slug, is_active=True)
    shell = launcher.build_shell(request, user)
    items = endpoints_for_area(user, browsing_team=shell.browsing_team, module=module)
    coming_soon = not module.endpoints.filter(is_active=True).exists()
    return _render(
        request,
        "portal/module_detail.html",
        {
            "module": module,
            "items": items,
            "coming_soon": coming_soon,
            "favorite_ids": launcher.favorite_ids(user),
            "healthcheck": healthcheck_enabled(),
        },
        shell,
    )


@require_POST
@portal_user_required
def set_area(request: HttpRequest) -> HttpResponse:
    """Selector "Ver otra área". Un valor vacío vuelve a "Mi área"."""
    user = request.portal_user  # type: ignore[attr-defined]
    team_id = request.POST.get("team", "")
    request.session.pop(launcher.BROWSING_SESSION_KEY, None)
    if team_id.isdigit() and cross_team_browsing_enabled():
        team = Team.objects.filter(pk=int(team_id)).first()
        if team is not None and team.pk != user.team_id:
            request.session[launcher.BROWSING_SESSION_KEY] = team.pk
            logger.info("%s explora el área %s", user.username, team.name)
    # Al cambiar de área se vuelve al inicio: el módulo actual puede no existir allí.
    return redirect("portal:dashboard")


@require_POST
@portal_user_required
def toggle_favorite(request: HttpRequest, endpoint_id: int) -> HttpResponse:
    user = request.portal_user  # type: ignore[attr-defined]
    endpoint = get_object_or_404(Endpoint.objects.select_related("module"), pk=endpoint_id)
    browsing_team = launcher.get_browsing_team(request, user)
    if not decide(user, endpoint, browsing_team=browsing_team).visible:
        raise Http404("No encontrado")

    favorite, created = Favorite.objects.get_or_create(user=user, endpoint=endpoint)
    if not created:
        favorite.delete()

    if request.headers.get("HX-Request"):
        return render(
            request,
            "portal/_favorite_button.html",
            {"endpoint": endpoint, "is_favorite": created},
        )
    return redirect("portal:module_detail", slug=endpoint.module.slug)


@require_GET
@portal_user_required
def go(request: HttpRequest, endpoint_id: int) -> HttpResponse:
    """Punto único de salida hacia las webs: valida la regla, audita y redirige."""
    user = request.portal_user  # type: ignore[attr-defined]
    endpoint = get_object_or_404(
        Endpoint.objects.select_related("module").prefetch_related("teams"), pk=endpoint_id
    )
    if not endpoint.is_active or not endpoint.module.is_active:
        raise Http404("No encontrado")

    browsing_team = launcher.get_browsing_team(request, user)
    decision = decide(user, endpoint, browsing_team=browsing_team)
    if not decision.allowed:
        record_access(
            request, user, endpoint, allowed=False, reason=decision.reason, browsing_team=browsing_team
        )
        raise PermissionDenied(decision.reason)

    if not is_safe_http_url(endpoint.url):  # defensa en profundidad
        reason = "La URL de destino no es válida."
        record_access(
            request, user, endpoint, allowed=False, reason=reason, browsing_team=browsing_team
        )
        raise PermissionDenied(reason)

    record_access(request, user, endpoint, allowed=True, browsing_team=browsing_team)
    return HttpResponseRedirect(endpoint.url)


@require_GET
@portal_user_required
def endpoint_health(request: HttpRequest, endpoint_id: int) -> HttpResponse:
    """Indicador verde/rojo de una web (fragmento HTML que carga HTMX)."""
    if not healthcheck_enabled():
        raise Http404("No encontrado")
    user = request.portal_user  # type: ignore[attr-defined]
    endpoint = get_object_or_404(
        Endpoint.objects.select_related("module").prefetch_related("teams"), pk=endpoint_id
    )
    browsing_team = launcher.get_browsing_team(request, user)
    # Solo para webs que el usuario puede ver: no revela el estado de otras áreas.
    if not decide(user, endpoint, browsing_team=browsing_team).visible:
        raise Http404("No encontrado")
    return render(request, "portal/_health_badge.html", {"status": check_endpoint(endpoint)})
