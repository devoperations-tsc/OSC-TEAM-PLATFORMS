"""Regla de visibilidad del portal. ÚNICA fuente de verdad.

La usan el dashboard, la vista de módulo y la redirección /go/. Ninguna vista ni
plantilla debe decidir por su cuenta si un endpoint es accesible.

Regla:
    Un endpoint es accesible si
        el usuario está Active
        Y (el endpoint no tiene teams
           O el team del usuario está entre ellos
           O el usuario está explorando otra área que sí lo incluye, con la opción activada
           O el usuario tiene un acceso extra (EndpointGrant) a esa web)
        Y rol del usuario >= min_role.
    Admin ve todo. Los endpoints con min_role superior se muestran bloqueados, no ocultos.
    Un acceso extra amplía el ALCANCE (team), nunca salta el rol mínimo.

IMPORTANTE: esto solo controla lo que el portal muestra y redirige. No protege las
webs de destino (eso requiere firewall o Nginx auth_request, Etapa 2).
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from django.conf import settings
from django.db.models import Prefetch, QuerySet

from accounts.models import Team
from accounts.roles import Role, role_at_least
from portal.models import Endpoint, Module

if TYPE_CHECKING:
    from accounts.models import User


class Access(Enum):
    ALLOWED = "allowed"  # se muestra y se puede abrir
    LOCKED = "locked"  # se muestra con candado; no se puede abrir
    HIDDEN = "hidden"  # no se muestra ni se puede abrir


@dataclass(frozen=True)
class Decision:
    access: Access
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return self.access is Access.ALLOWED

    @property
    def locked(self) -> bool:
        return self.access is Access.LOCKED

    @property
    def visible(self) -> bool:
        return self.access is not Access.HIDDEN


@dataclass(frozen=True)
class EndpointAccess:
    """Un endpoint junto con la decisión para el usuario actual."""

    endpoint: Endpoint
    decision: Decision


_ALLOWED = Decision(Access.ALLOWED)


def cross_team_browsing_enabled() -> bool:
    return bool(getattr(settings, "PORTAL_ALLOW_CROSS_TEAM_BROWSING", True))


def resolve_browsing_team(user: User | None, team: Team | None) -> Team | None:
    """Devuelve el área que se está explorando, o None si se ve la propia.

    Ignora la exploración si la opción está desactivada o si el área pedida es la
    del propio usuario.
    """
    if team is None or user is None or not cross_team_browsing_enabled():
        return None
    if user.team_id == team.pk:
        return None
    return team


def _team_ids(endpoint: Endpoint) -> set[int]:
    # Usa la caché de prefetch si existe (evita N+1).
    return {team.pk for team in endpoint.teams.all()}


def granted_endpoint_ids(user: User) -> set[int]:
    """IDs de webs con acceso extra para el usuario (se consulta una vez por instancia)."""
    cached = getattr(user, "_granted_endpoint_ids", None)
    if cached is None:
        cached = set(user.endpoint_grants.values_list("endpoint_id", flat=True))
        user._granted_endpoint_ids = cached  # type: ignore[attr-defined]
    return cached


def decide(user: User | None, endpoint: Endpoint, *, browsing_team: Team | None = None) -> Decision:
    """Aplica la regla de visibilidad a un endpoint para un usuario."""
    if user is None or not user.is_portal_active:
        return Decision(Access.HIDDEN, "Tu cuenta no está activa.")

    if not endpoint.is_active or not endpoint.module.is_active:
        return Decision(Access.HIDDEN, "Esta web no está disponible.")

    if user.role == Role.ADMIN:
        return _ALLOWED

    team_ids = _team_ids(endpoint)
    browsing_team = resolve_browsing_team(user, browsing_team)
    in_scope = (
        not team_ids
        or (user.team_id is not None and user.team_id in team_ids)
        or (browsing_team is not None and browsing_team.pk in team_ids)
        or endpoint.pk in granted_endpoint_ids(user)
    )
    if not in_scope:
        return Decision(Access.HIDDEN, "Esta web no pertenece a tu área.")

    if not role_at_least(user.role, endpoint.min_role):
        return Decision(
            Access.LOCKED,
            f"Requiere rol {endpoint.min_role} o superior (tu rol: {user.role}).",
        )
    return _ALLOWED


def _in_viewed_area(user: User, endpoint: Endpoint, browsing_team: Team | None) -> bool:
    """¿El endpoint pertenece al área que se está mirando en pantalla?

    Solo afecta a qué se LISTA; el permiso lo decide `decide`.
    """
    team_ids = _team_ids(endpoint)
    if not team_ids:
        return True
    if browsing_team is not None:
        return browsing_team.pk in team_ids
    if endpoint.pk in granted_endpoint_ids(user):
        return True  # acceso extra: aparece en el inicio del usuario
    if user.role == Role.ADMIN:
        return True  # Admin ve todo en su vista por defecto
    return user.team_id is not None and user.team_id in team_ids


def active_endpoints() -> QuerySet[Endpoint]:
    return (
        Endpoint.objects.filter(is_active=True, module__is_active=True)
        .select_related("module")
        .prefetch_related(Prefetch("teams", queryset=Team.objects.only("id", "name")))
        .order_by("module__order", "module__name", "order", "name")
    )


def endpoints_for_area(
    user: User | None,
    *,
    browsing_team: Team | None = None,
    module: Module | None = None,
    endpoints: Iterable[Endpoint] | None = None,
) -> list[EndpointAccess]:
    """Endpoints a listar en el área actual (propia o explorada), con su decisión.

    Incluye los bloqueados por rol (candado); excluye los ocultos.
    """
    if user is None or not user.is_portal_active:
        return []
    browsing_team = resolve_browsing_team(user, browsing_team)
    if endpoints is None:
        queryset = active_endpoints()
        if module is not None:
            queryset = queryset.filter(module=module)
        endpoints = queryset

    result: list[EndpointAccess] = []
    for endpoint in endpoints:
        if not _in_viewed_area(user, endpoint, browsing_team):
            continue
        decision = decide(user, endpoint, browsing_team=browsing_team)
        if decision.visible:
            result.append(EndpointAccess(endpoint, decision))
    return result
