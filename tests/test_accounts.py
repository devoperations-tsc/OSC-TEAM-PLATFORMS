"""Fase 1: usuario personalizado, Team, rangos de rol y admin de usuarios."""
from __future__ import annotations

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.urls import reverse

from accounts.models import Team
from accounts.roles import Role, Status, role_at_least, role_rank

User = get_user_model()


def test_auth_user_model_is_custom() -> None:
    assert settings.AUTH_USER_MODEL == "accounts.User"
    assert User._meta.label == "accounts.User"


def test_role_ranks_are_ordered() -> None:
    ranks = [role_rank(r) for r in (Role.VIEWER, Role.OPERATOR, Role.MANAGER, Role.ADMIN)]
    assert ranks == [1, 2, 3, 4]


@pytest.mark.parametrize(
    ("role", "min_role", "expected"),
    [
        (Role.VIEWER, Role.VIEWER, True),
        (Role.VIEWER, Role.OPERATOR, False),
        (Role.OPERATOR, Role.OPERATOR, True),
        (Role.MANAGER, Role.OPERATOR, True),
        (Role.ADMIN, Role.ADMIN, True),
        (Role.MANAGER, Role.ADMIN, False),
        ("Desconocido", Role.VIEWER, False),
        (Role.ADMIN, "Desconocido", False),
    ],
)
def test_role_at_least(role: str, min_role: str, expected: bool) -> None:
    assert role_at_least(role, min_role) is expected


@pytest.mark.django_db
def test_user_defaults() -> None:
    user = User.objects.create_user(username="nuevo", password="x")
    assert user.role == Role.VIEWER
    assert user.status == Status.PENDING
    assert user.team is None
    assert user.is_portal_active is False
    assert user.display_name == "nuevo"


@pytest.mark.django_db
def test_user_portal_active_requires_status_and_is_active() -> None:
    user = User.objects.create_user(username="u", password="x", status=Status.ACTIVE)
    assert user.is_portal_active is True
    user.is_active = False
    assert user.is_portal_active is False


@pytest.mark.django_db
def test_team_name_is_unique() -> None:
    Team.objects.create(name="NOC")
    with pytest.raises(IntegrityError):
        Team.objects.create(name="NOC")


@pytest.mark.django_db
def test_deleting_team_keeps_user() -> None:
    team = Team.objects.create(name="NOC")
    user = User.objects.create_user(username="u", password="x", team=team)
    team.delete()
    user.refresh_from_db()
    assert user.team is None


@pytest.fixture
def superuser(db):  # noqa: ANN001, ANN201
    return User.objects.create_superuser(
        username="root", password="x", role=Role.ADMIN, status=Status.ACTIVE
    )


def test_admin_changelist_and_filters(client, superuser) -> None:  # noqa: ANN001
    team = Team.objects.create(name="NOC")
    User.objects.create_user(username="ana", password="x", team=team, role=Role.OPERATOR)
    client.force_login(superuser)
    url = reverse("admin:accounts_user_changelist")
    response = client.get(url, {"role__exact": Role.OPERATOR, "team__id__exact": team.pk})
    assert response.status_code == 200
    assert [u.username for u in response.context["cl"].result_list] == ["ana"]
    assert client.get(url, {"q": "ana"}).status_code == 200
    assert client.get(url, {"status__exact": Status.PENDING, "is_staff__exact": 0}).status_code == 200
    assert client.get(reverse("admin:accounts_user_add")).status_code == 200


def test_admin_bulk_activate_and_suspend(client, superuser) -> None:  # noqa: ANN001
    a = User.objects.create_user(username="a", password="x")
    b = User.objects.create_user(username="b", password="x")
    client.force_login(superuser)
    url = reverse("admin:accounts_user_changelist")

    client.post(url, {"action": "activar_usuarios", "_selected_action": [a.pk, b.pk]})
    a.refresh_from_db()
    assert a.status == Status.ACTIVE and a.is_active

    client.post(url, {"action": "suspender_usuarios", "_selected_action": [a.pk, superuser.pk]})
    a.refresh_from_db()
    b.refresh_from_db()
    superuser.refresh_from_db()
    assert a.status == Status.SUSPENDED and not a.is_active
    assert b.status == Status.ACTIVE
    assert superuser.status == Status.ACTIVE and superuser.is_active


def test_admin_create_user_with_team_role_status(client, superuser) -> None:  # noqa: ANN001
    team = Team.objects.create(name="OSC")
    client.force_login(superuser)
    response = client.post(
        reverse("admin:accounts_user_add"),
        {
            "username": "carla",
            "full_name": "Carla Pérez",
            "email": "",
            "team": team.pk,
            "role": Role.MANAGER,
            "status": Status.ACTIVE,
            "password1": "Clave-larga-2026",
            "password2": "Clave-larga-2026",
        },
    )
    assert response.status_code == 302, response.context["adminform"].errors
    user = User.objects.get(username="carla")
    assert (user.team, user.role, user.status) == (team, Role.MANAGER, Status.ACTIVE)
