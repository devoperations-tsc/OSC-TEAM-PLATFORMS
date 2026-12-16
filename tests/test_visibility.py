"""Fase 3: regla de visibilidad (team × rol × exploración × estado)."""
from __future__ import annotations

from dataclasses import dataclass

import pytest
from django.contrib.auth import get_user_model

from accounts.models import Team
from accounts.roles import Role, Status
from portal.models import Endpoint, Module
from portal.services.visibility import (
    Access,
    decide,
    endpoints_for_area,
    resolve_browsing_team,
)

User = get_user_model()
pytestmark = pytest.mark.django_db


@dataclass
class World:
    noc: Team
    osc: Team
    tsc: Team
    module: Module
    public: Endpoint  # sin teams, Viewer
    noc_viewer: Endpoint  # [NOC], Viewer
    noc_operator: Endpoint  # [NOC], Operator
    osc_viewer: Endpoint  # [OSC], Viewer
    osc_manager: Endpoint  # [OSC], Manager


@pytest.fixture
def world() -> World:
    noc, osc, tsc = (Team.objects.create(name=n) for n in ("NOC", "OSC", "TSC"))
    module = Module.objects.create(slug="m", name="M")

    def endpoint(name: str, teams: list[Team], min_role: str = Role.VIEWER) -> Endpoint:
        ep = Endpoint.objects.create(
            module=module, name=name, url=f"http://10.0.0.1/{name}", min_role=min_role
        )
        ep.teams.set(teams)
        return ep

    return World(
        noc=noc,
        osc=osc,
        tsc=tsc,
        module=module,
        public=endpoint("public", []),
        noc_viewer=endpoint("noc_viewer", [noc]),
        noc_operator=endpoint("noc_operator", [noc], Role.OPERATOR),
        osc_viewer=endpoint("osc_viewer", [osc]),
        osc_manager=endpoint("osc_manager", [osc], Role.MANAGER),
    )


def make_user(
    team: Team | None, role: str = Role.VIEWER, status: str = Status.ACTIVE, **extra: object
):  # noqa: ANN201
    count = User.objects.count()
    return User.objects.create_user(
        username=f"u{count}", password="x", team=team, role=role, status=status, **extra
    )


def names(user, **kwargs: object) -> dict[str, Access]:  # noqa: ANN001
    return {ea.endpoint.name: ea.decision.access for ea in endpoints_for_area(user, **kwargs)}


# --- Team -------------------------------------------------------------------


def test_default_view_shows_own_team_and_public(world: World) -> None:
    user = make_user(world.noc, Role.OPERATOR)
    assert names(user) == {
        "public": Access.ALLOWED,
        "noc_viewer": Access.ALLOWED,
        "noc_operator": Access.ALLOWED,
    }


def test_other_team_endpoint_is_hidden_without_browsing(world: World) -> None:
    user = make_user(world.noc, Role.MANAGER)
    decision = decide(user, world.osc_viewer)
    assert decision.access is Access.HIDDEN
    assert not decision.allowed


def test_user_without_team_sees_only_public(world: World) -> None:
    user = make_user(None, Role.MANAGER)
    assert names(user) == {"public": Access.ALLOWED}


def test_team_without_endpoints_sees_only_public(world: World) -> None:
    user = make_user(world.tsc, Role.MANAGER)
    assert names(user) == {"public": Access.ALLOWED}


# --- Rol --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "min_role", "expected"),
    [
        (Role.VIEWER, Role.VIEWER, Access.ALLOWED),
        (Role.VIEWER, Role.OPERATOR, Access.LOCKED),
        (Role.VIEWER, Role.MANAGER, Access.LOCKED),
        (Role.VIEWER, Role.ADMIN, Access.LOCKED),
        (Role.OPERATOR, Role.OPERATOR, Access.ALLOWED),
        (Role.OPERATOR, Role.MANAGER, Access.LOCKED),
        (Role.MANAGER, Role.OPERATOR, Access.ALLOWED),
        (Role.MANAGER, Role.MANAGER, Access.ALLOWED),
        (Role.MANAGER, Role.ADMIN, Access.LOCKED),
        (Role.ADMIN, Role.ADMIN, Access.ALLOWED),
    ],
)
def test_role_matrix(world: World, role: str, min_role: str, expected: Access) -> None:
    world.noc_viewer.min_role = min_role
    world.noc_viewer.save()
    user = make_user(world.noc, role)
    assert decide(user, world.noc_viewer).access is expected


def test_locked_endpoint_is_listed_with_reason(world: World) -> None:
    user = make_user(world.noc, Role.VIEWER)
    result = names(user)
    assert result["noc_operator"] is Access.LOCKED  # visible pero bloqueado, no oculto
    decision = decide(user, world.noc_operator)
    assert decision.locked and decision.visible and not decision.allowed
    assert "Operator" in decision.reason and "Viewer" in decision.reason


# --- Exploración de otra área -------------------------------------------------


def test_browsing_other_area_lists_and_allows_its_endpoints(world: World) -> None:
    user = make_user(world.noc, Role.OPERATOR)
    assert names(user, browsing_team=world.osc) == {
        "public": Access.ALLOWED,
        "osc_viewer": Access.ALLOWED,
        "osc_manager": Access.LOCKED,  # el rol mínimo se sigue exigiendo
    }
    assert decide(user, world.osc_viewer, browsing_team=world.osc).allowed


def test_browsing_does_not_bypass_min_role(world: World) -> None:
    user = make_user(world.noc, Role.OPERATOR)
    assert decide(user, world.osc_manager, browsing_team=world.osc).access is Access.LOCKED


def test_browsing_one_area_does_not_open_a_third_area(world: World) -> None:
    user = make_user(world.tsc, Role.MANAGER)
    assert decide(user, world.noc_viewer, browsing_team=world.osc).access is Access.HIDDEN


def test_own_team_endpoints_remain_allowed_while_browsing(world: World) -> None:
    user = make_user(world.noc, Role.OPERATOR)
    assert decide(user, world.noc_viewer, browsing_team=world.osc).allowed


def test_browsing_disabled_by_setting(world: World, settings) -> None:  # noqa: ANN001
    settings.PORTAL_ALLOW_CROSS_TEAM_BROWSING = False
    user = make_user(world.noc, Role.MANAGER)
    assert resolve_browsing_team(user, world.osc) is None
    assert decide(user, world.osc_viewer, browsing_team=world.osc).access is Access.HIDDEN
    # La lista vuelve a ser la del área propia.
    assert names(user, browsing_team=world.osc) == names(user)


def test_browsing_own_team_is_not_browsing(world: World) -> None:
    user = make_user(world.noc)
    assert resolve_browsing_team(user, world.noc) is None
    assert resolve_browsing_team(user, None) is None
    assert resolve_browsing_team(user, world.osc) == world.osc


# --- Estado -----------------------------------------------------------------


@pytest.mark.parametrize("status", [Status.PENDING, Status.SUSPENDED, Status.REJECTED])
@pytest.mark.parametrize("role", [Role.VIEWER, Role.MANAGER, Role.ADMIN])
def test_non_active_status_sees_nothing(world: World, status: str, role: str) -> None:
    user = make_user(world.noc, role, status)
    assert names(user) == {}
    assert names(user, browsing_team=world.osc) == {}
    for endpoint in (world.public, world.noc_viewer):
        assert decide(user, endpoint).access is Access.HIDDEN


def test_disabled_account_sees_nothing(world: World) -> None:
    user = make_user(world.noc, Role.ADMIN, is_active=False)
    assert names(user) == {}
    assert decide(user, world.public).access is Access.HIDDEN


def test_anonymous_sees_nothing(world: World) -> None:
    assert endpoints_for_area(None) == []
    assert decide(None, world.public).access is Access.HIDDEN


# --- Admin ------------------------------------------------------------------


def test_admin_sees_and_opens_everything(world: World) -> None:
    admin = make_user(None, Role.ADMIN)
    assert names(admin) == dict.fromkeys(
        ["public", "noc_viewer", "noc_operator", "osc_viewer", "osc_manager"], Access.ALLOWED
    )
    world.osc_manager.min_role = Role.ADMIN
    world.osc_manager.save()
    assert decide(admin, world.osc_manager).allowed


def test_admin_browsing_filters_list_to_that_area(world: World) -> None:
    admin = make_user(world.noc, Role.ADMIN)
    assert set(names(admin, browsing_team=world.osc)) == {"public", "osc_viewer", "osc_manager"}


# --- Inactivos --------------------------------------------------------------


def test_inactive_endpoint_is_hidden_even_for_admin(world: World) -> None:
    world.public.is_active = False
    world.public.save()
    admin = make_user(None, Role.ADMIN)
    assert decide(admin, world.public).access is Access.HIDDEN
    assert "public" not in names(admin)


def test_inactive_module_hides_its_endpoints(world: World) -> None:
    world.module.is_active = False
    world.module.save()
    world.public.refresh_from_db()
    admin = make_user(None, Role.ADMIN)
    assert decide(admin, world.public).access is Access.HIDDEN
    assert names(admin) == {}


# --- Filtro por módulo y consultas -------------------------------------------


def test_filter_by_module(world: World) -> None:
    other = Module.objects.create(slug="o", name="Otro")
    Endpoint.objects.create(module=other, name="otra", url="http://10.0.0.2/")
    user = make_user(world.noc)
    assert set(names(user, module=other)) == {"otra"}
    assert "otra" not in names(user, module=world.module)


def test_listing_does_not_cause_n_plus_one(world: World, django_assert_max_num_queries) -> None:  # noqa: ANN001
    user = make_user(world.noc, Role.OPERATOR)
    with django_assert_max_num_queries(3):  # endpoints + prefetch de teams + accesos extra (una vez)
        endpoints_for_area(user)
