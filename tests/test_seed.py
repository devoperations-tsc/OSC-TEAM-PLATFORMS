"""Fase 2: comando seed_portal."""
from __future__ import annotations

from io import StringIO
from pathlib import Path

import pytest
import yaml
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.models import Team
from accounts.roles import Role, Status
from portal.models import Endpoint, Module
from portal.services.seed import INITIAL_TEAMS, demo_username

User = get_user_model()
pytestmark = pytest.mark.django_db

CATALOG: Path = settings.PORTAL_SEED_CATALOG


def seed(*args: str) -> str:
    out = StringIO()
    call_command("seed_portal", *args, stdout=out)
    return out.getvalue()


def test_seed_creates_initial_teams() -> None:
    seed("--no-demo-users")
    assert sorted(Team.objects.values_list("name", flat=True)) == sorted(INITIAL_TEAMS)
    assert len(INITIAL_TEAMS) == 7


def test_seed_loads_catalog_exactly() -> None:
    """La base de datos refleja el YAML campo por campo, sin nada de más ni de menos."""
    seed("--no-demo-users")
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))["modules"]

    assert list(Module.objects.values_list("slug", flat=True)) == [m["id"] for m in catalog]
    expected_total = sum(len(m.get("endpoints") or []) for m in catalog)
    assert Endpoint.objects.count() == expected_total == 68

    for data in catalog:
        module = Module.objects.get(slug=data["id"])
        assert module.name == data["name"]
        assert module.icon == data["icon"]
        endpoints = list(module.endpoints.order_by("order"))
        assert [e.name for e in endpoints] == [e["name"] for e in data.get("endpoints") or []]
        for endpoint, expected in zip(endpoints, data.get("endpoints") or [], strict=True):
            assert endpoint.url == expected["url"]
            assert endpoint.vm_host == str(expected["vm_host"])
            assert endpoint.min_role == expected["min_role"]
            assert endpoint.env == "prod"
            assert endpoint.open_in_new_tab is True
            assert sorted(endpoint.teams.values_list("name", flat=True)) == sorted(expected["teams"])


def test_seed_soc_module_has_single_endpoint() -> None:
    seed("--no-demo-users")
    soc = Module.objects.get(slug="soc").endpoints.get()
    assert soc.url == "https://10.171.5.23:8005/login"
    assert list(soc.teams.values_list("name", flat=True)) == ["SOC"]


def test_seed_spot_checks() -> None:
    seed("--no-demo-users")
    noc = Endpoint.objects.get(module__slug="noc", name="NOC")
    assert noc.teams.count() == 0  # visible para todos
    bms = Endpoint.objects.get(module__slug="bms")
    assert bms.min_role == Role.OPERATOR
    assert sorted(bms.teams.values_list("name", flat=True)) == ["NOC", "O&M"]
    assert bms.url == "http://192.168.20.47:8080/#/alertas_confirm"


def test_seed_is_idempotent() -> None:
    seed("--demo-users")
    counts = (Team.objects.count(), Module.objects.count(), Endpoint.objects.count(), User.objects.count())
    output = seed("--demo-users")
    assert counts == (
        Team.objects.count(),
        Module.objects.count(),
        Endpoint.objects.count(),
        User.objects.count(),
    )
    assert "68 ya existían" in output


def test_seed_rerun_keeps_admin_adjustments_unless_reset() -> None:
    seed("--no-demo-users")
    reporter = Endpoint.objects.get(name="Reporter")
    reporter.min_role = Role.MANAGER
    reporter.save()
    reporter.teams.clear()

    seed("--no-demo-users")
    reporter.refresh_from_db()
    assert reporter.min_role == Role.MANAGER
    assert reporter.teams.count() == 0

    seed("--no-demo-users", "--reset")
    reporter.refresh_from_db()
    assert reporter.min_role == Role.OPERATOR
    assert sorted(reporter.teams.values_list("name", flat=True)) == ["NOC", "OSC", "PMO"]


def test_seed_demo_users(settings) -> None:  # noqa: ANN001
    settings.SEED_DEMO_PASSWORD = "Demo-solo-desarrollo"
    seed("--demo-users")
    # 7 teams x 4 roles + superusuario admin
    assert User.objects.count() == 7 * 4 + 1
    user = User.objects.get(username=demo_username("O&M", Role.OPERATOR))
    assert user.username == "om_operator"
    assert (user.team.name, user.role, user.status) == ("O&M", Role.OPERATOR, Status.ACTIVE)
    assert user.check_password("Demo-solo-desarrollo")
    assert not user.is_staff
    admin = User.objects.get(username="admin")
    assert admin.is_superuser and admin.is_staff and admin.role == Role.ADMIN


def test_seed_demo_users_without_password_are_unusable(settings) -> None:  # noqa: ANN001
    settings.SEED_DEMO_PASSWORD = ""
    output = seed("--demo-users")
    assert not User.objects.get(username="noc_viewer").has_usable_password()
    assert "SEED_DEMO_PASSWORD" in output


def test_seed_skips_demo_users_when_not_debug(settings) -> None:  # noqa: ANN001
    settings.DEBUG = False
    seed()
    assert User.objects.count() == 0
    settings.DEBUG = True
    seed()
    assert User.objects.count() == 29


def test_seed_does_not_overwrite_existing_user() -> None:
    User.objects.create_user(username="admin", password="propia", full_name="Mi admin")
    seed("--demo-users")
    admin = User.objects.get(username="admin")
    assert admin.full_name == "Mi admin"
    assert admin.check_password("propia")


def write_catalog(tmp_path: Path, text: str) -> str:
    path = tmp_path / "catalog.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        (
            "modules:\n  - id: x\n    name: X\n    endpoints:\n"
            "      - {name: A, url: 'http://10.0.0.1/', teams: [Inventado], min_role: Viewer}\n",
            "desconocido",
        ),
        (
            "modules:\n  - id: x\n    name: X\n    endpoints:\n"
            "      - {name: A, url: 'http://10.0.0.1/', teams: [], min_role: Jefe}\n",
            "min_role",
        ),
        (
            "modules:\n  - id: x\n    name: X\n    endpoints:\n"
            "      - {name: A, url: 'javascript:alert(1)', teams: [], min_role: Viewer}\n",
            "inválido",
        ),
        ("modulos: []\n", "modules"),
    ],
)
def test_seed_rejects_invalid_catalog(tmp_path: Path, text: str, fragment: str) -> None:
    with pytest.raises(CommandError) as excinfo:
        seed("--no-demo-users", "--catalog", write_catalog(tmp_path, text))
    assert fragment in str(excinfo.value)
    # Atómico: un catálogo inválido no deja datos a medias.
    assert Module.objects.count() == 0
    assert Team.objects.count() == 0


def test_seed_missing_catalog(tmp_path: Path) -> None:
    with pytest.raises(CommandError):
        seed("--no-demo-users", "--catalog", str(tmp_path / "no_existe.yaml"))
