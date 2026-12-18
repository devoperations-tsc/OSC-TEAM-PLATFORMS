"""Vistas del portal: dashboard, módulo, cambio de área, favoritos y redirección."""
from __future__ import annotations

import json
import logging
from typing import Any

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from accounts.auth.decorators import portal_user_required
from accounts.models import Team
from portal.models import Endpoint, Favorite, Module, NotificationKind
from portal.services import launcher
from portal.services.audit import record_access
from portal.services.health import check_endpoint, healthcheck_enabled
from portal.services.module_page import MERGED_MODULES, build_module_page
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
    """Inicio: buscador de webs, favoritos y notificaciones (caídas, altas y bajas).

    La lista completa de módulos vive en el menú lateral; el Inicio no la repite.
    """
    user = request.portal_user  # type: ignore[attr-defined]
    shell = launcher.build_shell(request, user)
    area_items = endpoints_for_area(user, browsing_team=shell.browsing_team)
    search = launcher.search_items(area_items)
    notifications = launcher.build_notifications(user, shell.browsing_team, area_items)
    retired = [n for n in notifications if n.kind == "removed"]
    return _render(
        request,
        "portal/dashboard.html",
        {
            "search_items": search,
            "search_data": [{"id": item.endpoint.pk, "search": item.search_text} for item in search],
            "notifications": notifications,
            "retired": retired,
            # Las retiradas cuentan como una sola notificación (van agrupadas).
            "notification_count": len(notifications) - len(retired) + (1 if retired else 0),
            "notification_days": launcher.notification_days(),
            "favorites": launcher.favorite_items(user, shell.browsing_team),
            "favorite_ids": launcher.favorite_ids(user),
            "healthcheck": healthcheck_enabled(),
        },
        shell,
    )


@require_GET
@portal_user_required
def module_detail(request: HttpRequest, slug: str) -> HttpResponse:
    user = request.portal_user  # type: ignore[attr-defined]
    if slug in MERGED_MODULES:
        target, tab = MERGED_MODULES[slug]
        return redirect(f"{reverse('portal:module_detail', args=[target])}?funcion={tab}")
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
            "page": build_module_page(items, request.GET.get("funcion", "")),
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

    # La estrella envía el estado que quiere («1» marcar, «0» quitar), no «invertir»:
    # así una estrella desactualizada o un doble clic nunca dejan el favorito al revés.
    wanted = request.POST.get("favorite")
    exists = Favorite.objects.filter(user=user, endpoint=endpoint).exists()
    make_favorite = (not exists) if wanted not in ("0", "1") else wanted == "1"
    if make_favorite:
        Favorite.objects.get_or_create(user=user, endpoint=endpoint)
    else:
        Favorite.objects.filter(user=user, endpoint=endpoint).delete()
    created = make_favorite

    if request.headers.get("HX-Request"):
        response = render(
            request,
            "portal/_favorite_button.html",
            {"endpoint": endpoint, "is_favorite": created},
        )
        # Avisa a la página: «Mis favoritos» se recarga y las demás estrellas de esta
        # web (buscador, otras secciones) se sincronizan.
        response["HX-Trigger"] = json.dumps(
            {"favoritos-cambiados": {"id": endpoint.pk, "favorite": created}}
        )
        return response
    return redirect("portal:module_detail", slug=endpoint.module.slug)


@require_GET
@portal_user_required
def favorites_section(request: HttpRequest) -> HttpResponse:
    """Fragmento «Mis favoritos» del Inicio (lo recarga HTMX al cambiar una estrella)."""
    user = request.portal_user  # type: ignore[attr-defined]
    browsing_team = launcher.get_browsing_team(request, user)
    return render(
        request,
        "portal/_favorites_section.html",
        {
            "favorites": launcher.favorite_items(user, browsing_team),
            "favorite_ids": launcher.favorite_ids(user),
            "healthcheck": healthcheck_enabled(),
        },
    )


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


@require_GET
@portal_user_required
def notification_history(request: HttpRequest) -> HttpResponse:
    """Historial de notificaciones: caídas, mantenimientos, restablecimientos, altas y bajas."""
    user = request.portal_user  # type: ignore[attr-defined]
    shell = launcher.build_shell(request, user)
    area_items = endpoints_for_area(user, browsing_team=shell.browsing_team)
    kind = request.GET.get("tipo", "")
    if kind not in NotificationKind.values:
        kind = ""
    events = launcher.notification_history(user, shell.browsing_team, area_items, kind)
    page = Paginator(events, 30).get_page(request.GET.get("pagina"))
    return _render(
        request,
        "portal/notification_history.html",
        {"page": page, "kind": kind, "kinds": NotificationKind.choices, "query": f"tipo={kind}" if kind else ""},
        shell,
    )
