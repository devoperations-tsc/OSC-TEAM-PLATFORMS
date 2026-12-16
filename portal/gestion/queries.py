"""Consultas de la sección Administración: filtros de actividad y resumen."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from django.contrib.auth import get_user_model
from django.db.models import Count, Max, Q, QuerySet
from django.utils import timezone

from accounts.roles import Status
from portal.models import AccessLog

User = get_user_model()

RECENT_MINUTES = 15
INACTIVE_DAYS = 30


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def filter_activity(params: Any) -> QuerySet[AccessLog]:
    """Aplica los filtros de la pantalla de actividad (parámetros GET ya recibidos)."""
    qs = AccessLog.objects.select_related("browsing_team", "endpoint__module").all()
    if user := params.get("usuario", "").strip():
        qs = qs.filter(username__icontains=user)
    if web := params.get("web", "").strip():
        qs = qs.filter(Q(endpoint_name__icontains=web) | Q(url__icontains=web))
    if team := params.get("team", "").strip():
        if team.isdigit():
            qs = qs.filter(user__team_id=int(team))
    result = params.get("resultado", "")
    if result == "permitido":
        qs = qs.filter(allowed=True)
    elif result == "denegado":
        qs = qs.filter(allowed=False)
    if (start := _parse_date(params.get("desde", ""))) is not None:
        qs = qs.filter(created_at__date__gte=start)
    if (end := _parse_date(params.get("hasta", ""))) is not None:
        qs = qs.filter(created_at__date__lte=end)
    return qs


def users_with_activity(params: Any) -> QuerySet:
    """Usuarios con su último acceso permitido y cuántas webs abrió en 30 días."""
    since = timezone.now() - timedelta(days=INACTIVE_DAYS)
    qs = (
        User.objects.select_related("team")
        .annotate(
            last_access=Max("access_logs__created_at", filter=Q(access_logs__allowed=True)),
            opens_30d=Count(
                "access_logs",
                filter=Q(access_logs__allowed=True, access_logs__created_at__gte=since),
            ),
        )
        .order_by("username")
    )
    if q := params.get("q", "").strip():
        qs = qs.filter(
            Q(username__icontains=q) | Q(email__icontains=q) | Q(full_name__icontains=q)
        )
    for field, key in (("role", "rol"), ("status", "estado")):
        if value := params.get(key, "").strip():
            qs = qs.filter(**{field: value})
    if (team := params.get("team", "").strip()).isdigit():
        qs = qs.filter(team_id=int(team))
    return qs


@dataclass
class Overview:
    users_total: int
    users_by_status: dict[str, int]
    opens_today: int
    opens_7d: int
    denied_7d: int
    recent_users: list[str]
    top_webs: list[dict[str, Any]]
    inactive_users: list[Any]


def overview(now: datetime | None = None) -> Overview:
    now = now or timezone.now()
    day_start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    week = now - timedelta(days=7)
    month = now - timedelta(days=INACTIVE_DAYS)
    logs = AccessLog.objects
    by_status = {
        row["status"]: row["n"] for row in User.objects.values("status").annotate(n=Count("pk"))
    }
    recent = (
        logs.filter(allowed=True, created_at__gte=now - timedelta(minutes=RECENT_MINUTES))
        .values_list("username", flat=True)
        .distinct()
        .order_by("username")
    )
    top = (
        logs.filter(allowed=True, created_at__gte=month)
        .values("endpoint_name")
        .annotate(opens=Count("pk"), people=Count("username", distinct=True))
        .order_by("-opens", "endpoint_name")[:5]
    )
    active_recently = logs.filter(allowed=True, created_at__gte=month).values("user_id")
    inactive = (
        User.objects.filter(status=Status.ACTIVE, is_active=True)
        .exclude(pk__in=active_recently)
        .select_related("team")
        .order_by("username")[:10]
    )
    return Overview(
        users_total=sum(by_status.values()),
        users_by_status=by_status,
        opens_today=logs.filter(allowed=True, created_at__gte=day_start).count(),
        opens_7d=logs.filter(allowed=True, created_at__gte=week).count(),
        denied_7d=logs.filter(allowed=False, created_at__gte=week).count(),
        recent_users=list(recent),
        top_webs=list(top),
        inactive_users=list(inactive),
    )
