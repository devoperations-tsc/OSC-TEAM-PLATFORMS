"""Arma los datos que muestra la interfaz (tarjetas, navegación, favoritos).

No decide permisos: se apoya siempre en `portal.services.visibility`.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from django.db.models import Count, Prefetch, Q
from django.http import HttpRequest

from accounts.auth.simulated import simulation_enabled
from accounts.models import Team
from accounts.roles import Role
from portal.models import AccessLog, Endpoint, Favorite, Module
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


def recent_items(user: User, browsing_team: Team | None, limit: int = 5) -> list[EndpointAccess]:
    """Últimas webs que el usuario abrió con éxito (sin repetir), de la más reciente a la más antigua.

    Sale del registro de accesos. Solo incluye webs que hoy puede abrir: si perdió el
    permiso o la web se desactivó, no aparece.
    """
    recent_ids: list[int] = []
    rows = (
        AccessLog.objects.filter(user=user, allowed=True, endpoint__isnull=False)
        .order_by("-created_at", "-pk")
        .values_list("endpoint_id", flat=True)[:100]
    )
    for endpoint_id in rows:
        if endpoint_id not in recent_ids:
            recent_ids.append(endpoint_id)
        if len(recent_ids) >= limit * 3:  # margen por webs que ya no se pueden abrir
            break
    if not recent_ids:
        return []

    endpoints = {
        endpoint.pk: endpoint
        for endpoint in Endpoint.objects.filter(pk__in=recent_ids)
        .select_related("module")
        .prefetch_related(Prefetch("teams", queryset=Team.objects.only("id", "name")))
    }
    items: list[EndpointAccess] = []
    for endpoint_id in recent_ids:
        endpoint = endpoints.get(endpoint_id)
        if endpoint is None:
            continue
        decision = decide(user, endpoint, browsing_team=browsing_team)
        if decision.allowed:
            items.append(EndpointAccess(endpoint, decision))
        if len(items) >= limit:
            break
    return items
