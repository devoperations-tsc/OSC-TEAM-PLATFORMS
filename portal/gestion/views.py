"""Sección Administración del portal (solo rol Admin): usuarios y actividad."""
from __future__ import annotations

import csv
import logging
from collections.abc import Callable, Iterator
from functools import wraps
from typing import Any

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.auth.decorators import portal_user_required
from accounts.models import Team
from accounts.roles import Role, Status
from portal.services import launcher

from . import queries
from portal.models import EndpointGrant

from .forms import GrantForm, UserForm

logger = logging.getLogger(__name__)
User = get_user_model()
EXPORT_LIMIT = 50_000


def portal_admin_required(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    """Usuario del portal con rol Admin; cualquier otro recibe 403."""

    @portal_user_required
    @wraps(view)
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if not request.portal_user.is_portal_admin:  # type: ignore[attr-defined]
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def _render(request: HttpRequest, template: str, context: dict[str, Any]) -> HttpResponse:
    user = request.portal_user  # type: ignore[attr-defined]
    shell = launcher.build_shell(request, user)
    return render(request, template, {"shell": shell, "portal_user": user, **context})


def _query_without_page(request: HttpRequest) -> str:
    params = request.GET.copy()
    params.pop("pagina", None)
    return params.urlencode()


@require_GET
@portal_admin_required
def overview_view(request: HttpRequest) -> HttpResponse:
    data = queries.overview()
    return _render(
        request,
        "gestion/overview.html",
        {
            "data": data,
            "recent_minutes": queries.RECENT_MINUTES,
            "inactive_days": queries.INACTIVE_DAYS,
            "status_counts": [
                (label, data.users_by_status[value])
                for value, label in Status.choices
                if data.users_by_status.get(value)
            ],
        },
    )


@require_GET
@portal_admin_required
def users(request: HttpRequest) -> HttpResponse:
    page = Paginator(queries.users_with_activity(request.GET), 25).get_page(
        request.GET.get("pagina")
    )
    return _render(
        request,
        "gestion/users.html",
        {
            "page": page,
            "teams": Team.objects.all(),
            "roles": Role.choices,
            "statuses": Status.choices,
            "query": _query_without_page(request),
            "f": request.GET,
        },
    )


@require_http_methods(["GET", "POST"])
@portal_admin_required
def user_edit(request: HttpRequest, user_id: int | None = None) -> HttpResponse:
    target = get_object_or_404(User, pk=user_id) if user_id else None
    me = request.portal_user  # type: ignore[attr-defined]
    form = UserForm(
        request.POST or None,
        instance=target,
        editing_self=bool(target and target.pk == me.pk),
    )
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        verb = "creado" if target is None else "guardado"
        logger.info("Usuario %s %s por %s", saved.username, verb, me.username)
        messages.success(request, f"Usuario «{saved.username}» {verb}.")
        return redirect("gestion:users")
    context: dict[str, Any] = {"form": form, "target": target}
    if target is not None:
        context["grants"] = target.endpoint_grants.select_related("endpoint__module", "granted_by")
        context["grant_form"] = GrantForm(user=target)
    return _render(request, "gestion/user_form.html", context)


@require_POST
@portal_admin_required
def grant_add(request: HttpRequest, user_id: int) -> HttpResponse:
    target = get_object_or_404(User, pk=user_id)
    me = request.portal_user  # type: ignore[attr-defined]
    form = GrantForm(request.POST, user=target)
    if form.is_valid():
        grant = EndpointGrant.objects.create(
            user=target,
            endpoint=form.cleaned_data["endpoint"],
            reason=form.cleaned_data["reason"].strip(),
            granted_by=me,
        )
        logger.info("Acceso extra: %s -> %s concedido por %s", target.username, grant.endpoint_id, me.username)
        messages.success(request, f"«{target.username}» ahora ve «{grant.endpoint.name}».")
    else:
        messages.error(request, "Elige una web válida que el usuario no tenga ya como acceso extra.")
    return redirect("gestion:user_edit", user_id=target.pk)


@require_POST
@portal_admin_required
def grant_remove(request: HttpRequest, user_id: int, grant_id: int) -> HttpResponse:
    grant = get_object_or_404(EndpointGrant.objects.select_related("user", "endpoint"), pk=grant_id, user_id=user_id)
    me = request.portal_user  # type: ignore[attr-defined]
    username, name = grant.user.username, grant.endpoint.name
    grant.delete()
    logger.info("Acceso extra: %s -> %s retirado por %s", username, name, me.username)
    messages.success(request, f"Se retiró el acceso extra de «{username}» a «{name}».")
    return redirect("gestion:user_edit", user_id=user_id)


@require_POST
@portal_admin_required
def user_status(request: HttpRequest, user_id: int) -> HttpResponse:
    target = get_object_or_404(User, pk=user_id)
    me = request.portal_user  # type: ignore[attr-defined]
    action = request.POST.get("accion")
    if target.pk == me.pk:
        messages.error(request, "No puedes cambiar el estado de tu propia cuenta.")
    elif action == "activar":
        target.status, target.is_active = Status.ACTIVE, True
        target.save(update_fields=["status", "is_active"])
        messages.success(request, f"«{target.username}» activado.")
    elif action == "suspender":
        target.status = Status.SUSPENDED
        target.save(update_fields=["status"])
        messages.success(request, f"«{target.username}» suspendido.")
    else:
        raise Http404
    logger.info("Estado de %s: %s por %s", target.username, action, me.username)
    return redirect("gestion:users")


class _Echo:
    def write(self, value: str) -> str:
        return value


def _safe_cell(value: object) -> str:
    """Evita la inyección de fórmulas al abrir el CSV en Excel."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@require_GET
@portal_admin_required
def activity(request: HttpRequest) -> HttpResponse:
    logs = queries.filter_activity(request.GET)
    if request.GET.get("exportar") == "csv":
        writer = csv.writer(_Echo())
        header = ["fecha", "usuario", "web", "url", "resultado", "motivo", "ip", "area_explorada"]

        def rows() -> Iterator[str]:
            yield writer.writerow(header)
            for log in logs[:EXPORT_LIMIT]:
                values = (
                    timezone_iso(log.created_at),
                    log.username,
                    log.endpoint_name,
                    log.url,
                    "permitido" if log.allowed else "denegado",
                    log.reason,
                    log.ip_address,
                    log.browsing_team.name if log.browsing_team else "",
                )
                yield writer.writerow([_safe_cell(v) for v in values])

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="actividad.csv"'
        return response
    page = Paginator(logs, 50).get_page(request.GET.get("pagina"))
    return _render(
        request,
        "gestion/activity.html",
        {
            "page": page,
            "teams": Team.objects.all(),
            "query": _query_without_page(request),
            "f": request.GET,
        },
    )


def timezone_iso(value: Any) -> str:
    from django.utils import timezone

    return timezone.localtime(value).isoformat(timespec="seconds")
