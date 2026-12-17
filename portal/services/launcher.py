"""Arma los datos que muestra la interfaz (tarjetas, navegación, favoritos).

No decide permisos: se apoya siempre en `portal.services.visibility`.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING

from django.db.models import Count, Max, Prefetch, Q
from django.http import HttpRequest
from django.utils import timezone

from accounts.auth.simulated import simulation_enabled
from accounts.models import Team
from accounts.roles import Role
from portal.models import AccessLog, Endpoint, Favorite, Module, Notice
from portal.services.visibility import (
    EndpointAccess,
    cross_team_browsing_enabled,
    decide,
    endpoints_for_area,
    resolve_browsing_team,
)

if TYPE_CHECKING:
    from accounts.models import User

BROWSING_SESSION_KEY = "browsing_team_id"


def normalize(text: str) -> str:
    """Minúsculas y sin tildes, para el buscador."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


@dataclass
class ModuleCard:
    module: Module
    items: list[EndpointAccess] = field(default_factory=list)
    coming_soon: bool = False

    @property
    def count(self) -> int:
        return len(self.items)

    @property
    def locked_count(self) -> int:
        return sum(1 for item in self.items if item.decision.locked)

    @property
    def envs(self) -> list[str]:
        return sorted({item.endpoint.env for item in self.items})

    @property
    def preview(self) -> str:
        """Primeras webs del módulo, para la tarjeta (sin repetir el nombre del módulo)."""
        prefix = f"{self.module.name} – "
        names = [item.endpoint.name.removeprefix(prefix) for item in self.items[:3]]
        extra = self.count - len(names)
        return " · ".join(names) + (f" · +{extra}" if extra > 0 else "")

    @property
    def search_text(self) -> str:
        parts = [self.module.name, self.module.description, self.module.category]
        for item in self.items:
            parts += [item.endpoint.name, item.endpoint.description, item.endpoint.vm_host]
        return normalize(" ".join(part for part in parts if part))


@dataclass
class Shell:
    """Datos comunes a todas las pantallas (barra superior, lateral y banner)."""

    user: User
    browsing_team: Team | None
    other_teams: list[Team]
    cross_enabled: bool
    cards: list[ModuleCard]
    simulation: bool

    @property
    def area_label(self) -> str:
        if self.browsing_team is not None:
            return self.browsing_team.name
        if self.user.team is not None:
            return self.user.team.name
        return "Todas las áreas" if self.user.role == Role.ADMIN else "Sin área asignada"

    @property
    def own_area_label(self) -> str:
        return self.user.team.name if self.user.team is not None else "Mi área"


def get_browsing_team(request: HttpRequest, user: User) -> Team | None:
    """Área que el usuario está explorando según la sesión (None = la propia)."""
    team_id = request.session.get(BROWSING_SESSION_KEY)
    if team_id is None or not cross_team_browsing_enabled():
        return None
    return resolve_browsing_team(user, Team.objects.filter(pk=team_id).first())


def build_cards(user: User, browsing_team: Team | None) -> list[ModuleCard]:
    """Tarjetas del dashboard para el área actual.

    Un módulo sin ninguna web activa se muestra como "Próximamente". Un módulo cuyas
    webs no corresponden al área actual no se muestra.
    """
    by_module: dict[int, list[EndpointAccess]] = {}
    for item in endpoints_for_area(user, browsing_team=browsing_team):
        by_module.setdefault(item.endpoint.module_id, []).append(item)

    modules = Module.objects.filter(is_active=True).annotate(
        active_endpoints=Count("endpoints", filter=Q(endpoints__is_active=True))
    )
    cards: list[ModuleCard] = []
    for module in modules:
        items = by_module.get(module.pk, [])
        coming_soon = module.active_endpoints == 0
        if items or coming_soon:
            cards.append(ModuleCard(module=module, items=items, coming_soon=coming_soon))
    return cards


def build_shell(request: HttpRequest, user: User) -> Shell:
    browsing_team = get_browsing_team(request, user)
    cross_enabled = cross_team_browsing_enabled()
    other_teams = (
        list(Team.objects.exclude(pk=user.team_id) if user.team_id else Team.objects.all())
        if cross_enabled
        else []
    )
    return Shell(
        user=user,
        browsing_team=browsing_team,
        other_teams=other_teams,
        cross_enabled=cross_enabled,
        cards=build_cards(user, browsing_team),
        simulation=simulation_enabled(),
    )


def favorite_ids(user: User) -> set[int]:
    return set(Favorite.objects.filter(user=user).values_list("endpoint_id", flat=True))


def favorite_items(user: User, browsing_team: Team | None) -> list[EndpointAccess]:
    """Favoritos del usuario que la regla de visibilidad aún le permite ver."""
    endpoints = (
        Endpoint.objects.filter(favorited_by__user=user)
        .select_related("module")
        .prefetch_related(Prefetch("teams", queryset=Team.objects.only("id", "name")))
        .order_by("module__order", "order", "name")
    )
    items: list[EndpointAccess] = []
    for endpoint in endpoints:
        decision = decide(user, endpoint, browsing_team=browsing_team)
        if decision.visible:
            items.append(EndpointAccess(endpoint, decision))
    return items


# --- Inicio: buscador, destacadas y más usadas ---------------------------------

# Orden de los avisos en el Inicio: primero lo que impide trabajar.
NOTICE_ORDER = {Notice.DOWN: 0, Notice.MAINTENANCE: 1, Notice.INFO: 2, Notice.NONE: 3}


@dataclass(frozen=True)
class SearchItem:
    """Una web del área actual, lista para el buscador del Inicio."""

    access: EndpointAccess
    search_text: str

    @property
    def endpoint(self) -> Endpoint:
        return self.access.endpoint

    @property
    def decision(self):  # noqa: ANN201
        return self.access.decision


def search_items(area_items: list[EndpointAccess]) -> list[SearchItem]:
    """Webs del área con su texto de búsqueda normalizado (nombre, módulo, descripción, host)."""
    result: list[SearchItem] = []
    for item in area_items:
        endpoint = item.endpoint
        parts = [
            endpoint.name,
            endpoint.description,
            endpoint.vm_host,
            endpoint.module.name,
            endpoint.module.category,
        ]
        result.append(SearchItem(item, normalize(" ".join(part for part in parts if part))))
    return result


def notice_items(area_items: list[EndpointAccess]) -> list[EndpointAccess]:
    """Webs del área con aviso (caída, mantenimiento…): primero la más grave y la más reciente."""
    chosen = [item for item in area_items if item.endpoint.notice]
    chosen.sort(key=lambda item: -(item.endpoint.notice_updated_at.timestamp() if item.endpoint.notice_updated_at else 0))
    return sorted(chosen, key=lambda item: NOTICE_ORDER.get(item.endpoint.notice, 3))


def featured_items(area_items: list[EndpointAccess]) -> list[EndpointAccess]:
    """Destacadas del área sin aviso (las que tienen aviso ya salen en la franja de avisos)."""
    return [item for item in area_items if item.endpoint.is_featured and not item.endpoint.notice]


@dataclass(frozen=True)
class UsageItem:
    access: EndpointAccess
    opens: int

    @property
    def endpoint(self) -> Endpoint:
        return self.access.endpoint


def most_used_items(
    user: User, browsing_team: Team | None, *, days: int = 30, limit: int = 6
) -> list[UsageItem]:
    """Webs que el usuario más abrió en los últimos `days` días (solo aperturas permitidas).

    Sale del registro de accesos. Solo incluye webs que hoy puede abrir.
    """
    since = timezone.now() - timedelta(days=days)
    rows = list(
        AccessLog.objects.filter(
            user=user, allowed=True, endpoint__isnull=False, created_at__gte=since
        )
        .values("endpoint_id")
        .annotate(opens=Count("id"), last=Max("created_at"))
        .order_by("-opens", "-last")[: limit * 3]  # margen por webs que ya no se pueden abrir
    )
    if not rows:
        return []
    endpoints = {
        endpoint.pk: endpoint
        for endpoint in Endpoint.objects.filter(pk__in=[row["endpoint_id"] for row in rows])
        .select_related("module")
        .prefetch_related(Prefetch("teams", queryset=Team.objects.only("id", "name")))
    }
    items: list[UsageItem] = []
    for row in rows:
        endpoint = endpoints.get(row["endpoint_id"])
        if endpoint is None:
            continue
        decision = decide(user, endpoint, browsing_team=browsing_team)
        if decision.allowed:
            items.append(UsageItem(EndpointAccess(endpoint, decision), row["opens"]))
        if len(items) >= limit:
            break
    return items
