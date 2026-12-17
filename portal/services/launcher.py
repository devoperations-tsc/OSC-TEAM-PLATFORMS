"""Arma los datos que muestra la interfaz (tarjetas, navegación, favoritos).

No decide permisos: se apoya siempre en `portal.services.visibility`.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from django.conf import settings
from django.db.models import Count, Prefetch, Q, QuerySet
from django.http import HttpRequest
from django.utils import timezone

from accounts.auth.simulated import simulation_enabled
from accounts.models import Team
from accounts.roles import Role
from portal.models import Endpoint, Favorite, Module, Notice, NotificationEvent
from portal.services.visibility import (
    EndpointAccess,
    cross_team_browsing_enabled,
    decide,
    endpoints_for_area,
    in_viewed_area,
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


# Áreas del menú lateral, en este orden (categoría del módulo → icono del grupo).
MENU_AREAS: dict[str, str] = {
    "Operación": "radio-tower",
    "Monitoreo": "activity",
    "Reportes": "file-chart-column",
    "Regional": "globe",
}


@dataclass(frozen=True)
class MenuGroup:
    name: str
    icon: str
    cards: list[ModuleCard]

    @property
    def slug(self) -> str:
        return normalize(self.name).replace(" ", "-")

    def has_module(self, module: Module | None) -> bool:
        return module is not None and any(card.module.pk == module.pk for card in self.cards)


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
    def menu_groups(self) -> list[MenuGroup]:
        """Módulos agrupados por área para el menú desplegable (los sin área van en «Otros»)."""
        by_area: dict[str, list[ModuleCard]] = {}
        for card in self.cards:
            area = card.module.category if card.module.category in MENU_AREAS else "Otros"
            by_area.setdefault(area, []).append(card)
        order = [*MENU_AREAS, "Otros"]
        return [
            MenuGroup(area, MENU_AREAS.get(area, "layers"), by_area[area]) for area in order if area in by_area
        ]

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
            endpoint.address,
            endpoint.module.name,
            endpoint.module.category,
        ]
        result.append(SearchItem(item, normalize(" ".join(part for part in parts if part))))
    return result


@dataclass(frozen=True)
class Notification:
    """Una línea del panel «Notificaciones» del Inicio."""

    kind: str  # down | maintenance | info | added | removed
    endpoint: Endpoint
    when: datetime | None
    allowed: bool = False  # ¿se puede abrir desde la notificación?

    @property
    def is_notice(self) -> bool:
        return self.kind in (Notice.DOWN, Notice.MAINTENANCE, Notice.INFO)


def notification_days() -> int:
    return int(getattr(settings, "PORTAL_NOTIFICATIONS_DAYS", 7))


def build_notifications(
    user: User, browsing_team: Team | None, area_items: list[EndpointAccess]
) -> list[Notification]:
    """Avisos (caídas, mantenimientos), webs nuevas y webs retiradas del área.

    Primero los avisos, de la más grave a la más leve y de la más reciente a la más
    antigua; después las altas y bajas de los últimos `PORTAL_NOTIFICATIONS_DAYS` días.
    """
    since = timezone.now() - timedelta(days=notification_days())
    notices = [
        Notification(item.endpoint.notice, item.endpoint, item.endpoint.notice_updated_at, item.decision.allowed)
        for item in area_items
        if item.endpoint.notice
    ]
    notices.sort(key=lambda n: -(n.when.timestamp() if n.when else 0))
    notices.sort(key=lambda n: NOTICE_ORDER.get(n.kind, 3))

    changes = [
        Notification("added", item.endpoint, item.endpoint.created_at, item.decision.allowed)
        for item in area_items
        if item.endpoint.created_at and item.endpoint.created_at >= since
    ]
    retired = (
        Endpoint.objects.filter(is_active=False, deactivated_at__gte=since)
        .select_related("module")
        .prefetch_related(Prefetch("teams", queryset=Team.objects.only("id", "name")))
    )
    resolved = resolve_browsing_team(user, browsing_team)
    changes += [
        Notification("removed", endpoint, endpoint.deactivated_at)
        for endpoint in retired
        if in_viewed_area(user, endpoint, resolved)
    ]
    changes.sort(key=lambda n: n.when, reverse=True)
    return notices + changes


def notification_history(
    user: User, browsing_team: Team | None, area_items: list[EndpointAccess], kind: str = ""
) -> QuerySet[NotificationEvent]:
    """Historial de notificaciones de las webs del área (también las ya retiradas)."""
    resolved = resolve_browsing_team(user, browsing_team)
    ids = {item.endpoint.pk for item in area_items}
    retired = (
        Endpoint.objects.filter(is_active=False)
        .select_related("module")
        .prefetch_related(Prefetch("teams", queryset=Team.objects.only("id", "name")))
    )
    ids |= {endpoint.pk for endpoint in retired if in_viewed_area(user, endpoint, resolved)}
    events = NotificationEvent.objects.filter(endpoint_id__in=ids)
    if kind:
        events = events.filter(kind=kind)
    return events


# --------------------------------------------------------------------------- #
# Tabla por región de la página de un módulo
# --------------------------------------------------------------------------- #
REGIONS: tuple[str, ...] = ("Ancash", "Arequipa", "La Libertad", "San Martín", "Lima")
_VARIANTS: tuple[str, ...] = ("TX", "AX")


@dataclass
class RegionRow:
    region: str
    cells: list[EndpointAccess | None]


@dataclass
class RegionGrid:
    columns: list[str]
    rows: list[RegionRow]


def _region_of(name: str) -> str | None:
    return next((r for r in REGIONS if r in name), None)


def _variant_of(name: str) -> str:
    return next((v for v in _VARIANTS if f"({v})" in name), "")


def region_grid(items: list[EndpointAccess]) -> RegionGrid | None:
    """Ordena las webs de un módulo regional en una tabla región × TX/AX.

    Devuelve None si alguna web no tiene región en el nombre (el módulo no es regional)
    o si hay menos de 2 webs: entonces la página usa tarjetas.
    """
    if len(items) < 2 or any(_region_of(i.endpoint.name) is None for i in items):
        return None
    columns = [v for v in _VARIANTS if any(_variant_of(i.endpoint.name) == v for i in items)]
    if any(_variant_of(i.endpoint.name) == "" for i in items) or not columns:
        columns = [""] if not columns else columns + [""]
    cells: dict[tuple[str, str], EndpointAccess] = {}
    for item in items:
        key = (_region_of(item.endpoint.name) or "", _variant_of(item.endpoint.name))
        if key in cells:  # dos webs en la misma celda: mejor tarjetas
            return None
        cells[key] = item
    # Si ninguna región tiene más de una red (ALEPO – BSS: TX en 4 regiones, AX solo en Lima),
    # una sola columna evita celdas vacías; el botón sigue diciendo «Abrir TX» o «Abrir AX».
    if len(columns) > 1 and all(sum((r, c) in cells for c in columns) <= 1 for r in REGIONS):
        cells = {(r, ""): item for (r, _c), item in cells.items()}
        columns = [""]
    rows = [
        RegionRow(region, [cells.get((region, column)) for column in columns])
        for region in REGIONS
        if any((region, column) in cells for column in columns)
    ]
    return RegionGrid(columns, rows)
