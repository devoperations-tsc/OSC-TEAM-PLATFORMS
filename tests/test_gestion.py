"""Sección Administración del portal: acceso, usuarios, actividad y exportación."""
from __future__ import annotations

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from accounts.models import Team
from accounts.roles import Role, Status
from portal.models import AccessLog, Endpoint

User = get_user_model()
pytestmark = pytest.mark.usefixtures("seeded")

URLS = ["gestion:overview", "gestion:users", "gestion:user_new", "gestion:activity"]


def open_web(client, name: str) -> None:  # noqa: ANN001
    client.get(reverse("portal:go", args=[Endpoint.objects.get(name=name).pk]))


# --- Acceso -------------------------------------------------------------------


@pytest.mark.parametrize("name", URLS)
def test_only_portal_admin_can_enter(act_as, name: str) -> None:  # noqa: ANN001
    for username in ("noc_viewer", "noc_operator", "noc_manager"):
        assert act_as(username).get(reverse(name)).status_code == 403
    assert act_as("noc_admin").get(reverse(name)).status_code == 200


def test_anonymous_is_redirected_to_simulator(client, settings) -> None:  # noqa: ANN001
    settings.DEBUG = True
    assert client.get(reverse("gestion:users")).status_code == 302


def test_non_admin_cannot_post(act_as) -> None:  # noqa: ANN001
    target = User.objects.get(username="osc_viewer")
    client = act_as("noc_manager")
    assert client.post(reverse("gestion:user_status", args=[target.pk]), {"accion": "suspender"}).status_code == 403
    target.refresh_from_db()
    assert target.status == Status.ACTIVE


def test_sidebar_menu_only_for_admin(act_as) -> None:  # noqa: ANN001
    assert "/gestion/usuarios/" not in act_as("noc_manager").get(reverse("portal:dashboard")).content.decode()
    assert "/gestion/usuarios/" in act_as("noc_admin").get(reverse("portal:dashboard")).content.decode()


# --- Usuarios -----------------------------------------------------------------


def test_user_list_filters(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_admin")
    url = reverse("gestion:users")
    names = lambda r: {u.username for u in r.context["page"]}  # noqa: E731
    assert names(client.get(url, {"q": "om_operator"})) == {"om_operator"}
    assert {u.team.name for u in client.get(url, {"team": Team.objects.get(name="TI").pk}).context["page"]} == {"TI"}
    assert {u.role for u in client.get(url, {"rol": "Manager"}).context["page"]} == {"Manager"}
    User.objects.filter(username="osc_viewer").update(status=Status.SUSPENDED)
    assert names(client.get(url, {"estado": "Suspended"})) == {"osc_viewer"}


def test_user_list_shows_last_access(act_as) -> None:  # noqa: ANN001
    open_web(act_as("noc_viewer"), "SNMP Monitoring")
    rows = {u.username: u for u in act_as("noc_admin").get(reverse("gestion:users")).context["page"]}
    assert rows["noc_viewer"].last_access is not None and rows["noc_viewer"].opens_30d == 1
    assert rows["osc_viewer"].last_access is None and rows["osc_viewer"].opens_30d == 0


def test_create_user_has_no_usable_password(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_admin")
    team = Team.objects.get(name="TSC")
    response = client.post(
        reverse("gestion:user_new"),
        {"username": "nuevo", "full_name": "Nuevo Usuario", "email": "n@example.com",
         "role": "Operator", "team": team.pk, "status": "Active", "is_active": "on"},
    )
    assert response.status_code == 302
    created = User.objects.get(username="nuevo")
    assert (created.role, created.team, created.status) == ("Operator", team, "Active")
    assert not created.has_usable_password()
    assert not created.is_staff and not created.is_superuser


def test_create_user_rejects_duplicates(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_admin").post(
        reverse("gestion:user_new"), {"username": "noc_viewer", "role": "Viewer", "status": "Active", "is_active": "on"}
    )
    assert response.status_code == 200 and User.objects.filter(username="noc_viewer").count() == 1


def test_edit_user_and_cannot_grant_django_admin(act_as) -> None:  # noqa: ANN001
    target = User.objects.get(username="osc_viewer")
    response = act_as("noc_admin").post(
        reverse("gestion:user_edit", args=[target.pk]),
        {"username": "osc_viewer", "role": "Manager", "status": "Active", "is_active": "on", "is_staff": "on", "is_superuser": "on"},
    )
    assert response.status_code == 302
    target.refresh_from_db()
    assert target.role == Role.MANAGER and not target.is_staff and not target.is_superuser


def test_admin_cannot_lock_themselves_out(act_as) -> None:  # noqa: ANN001
    me = User.objects.get(username="noc_admin")
    client = act_as("noc_admin")
    response = client.post(
        reverse("gestion:user_edit", args=[me.pk]),
        {"username": "noc_admin", "role": "Viewer", "status": "Active", "is_active": "on"},
    )
    assert response.status_code == 200 and "No puedes quitarte el rol Admin" in response.content.decode()
    me.refresh_from_db()
    assert me.role == Role.ADMIN
    client.post(reverse("gestion:user_status", args=[me.pk]), {"accion": "suspender"})
    me.refresh_from_db()
    assert me.status == Status.ACTIVE


def test_suspend_and_activate(act_as) -> None:  # noqa: ANN001
    target = User.objects.get(username="osc_viewer")
    client = act_as("noc_admin")
    url = reverse("gestion:user_status", args=[target.pk])
    client.post(url, {"accion": "suspender"})
    target.refresh_from_db()
    assert target.status == Status.SUSPENDED and not target.is_portal_active
    client.post(url, {"accion": "activar"})
    target.refresh_from_db()
    assert target.is_portal_active
    assert client.post(url, {"accion": "borrar"}).status_code == 404
    assert client.get(url).status_code == 405


# --- Actividad ----------------------------------------------------------------


def test_activity_filters(act_as) -> None:  # noqa: ANN001
    open_web(act_as("noc_viewer"), "SNMP Monitoring")
    open_web(act_as("noc_viewer"), "BMS – Alertas")  # denegado (pide Operator)
    open_web(act_as("osc_viewer"), "SNMP Monitoring")
    client = act_as("noc_admin")
    url = reverse("gestion:activity")
    rows = lambda **p: list(client.get(url, p).context["page"])  # noqa: E731

    assert len(rows()) == 3
    assert {log.username for log in rows(usuario="osc")} == {"osc_viewer"}
    assert len(rows(web="Alertas")) == 1 and rows(web="Alertas")[0].allowed is False
    assert len(rows(resultado="denegado")) == 1 and len(rows(resultado="permitido")) == 2
    assert {log.username for log in rows(team=Team.objects.get(name="OSC").pk)} == {"osc_viewer"}
    today = timezone.localdate().isoformat()
    assert len(rows(desde=today, hasta=today)) == 3
    tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
    assert rows(desde=tomorrow) == []
    assert len(rows(desde="no-es-fecha")) == 3  # fecha inválida: se ignora


def test_activity_csv_export_and_formula_escape(act_as) -> None:  # noqa: ANN001
    open_web(act_as("noc_viewer"), "SNMP Monitoring")
    AccessLog.objects.create(username="=cmd()", endpoint_name="+x", url="http://x", allowed=False, reason="@motivo")
    response = act_as("noc_admin").get(reverse("gestion:activity"), {"exportar": "csv"})
    assert response["Content-Type"].startswith("text/csv")
    assert "attachment" in response["Content-Disposition"]
    body = b"".join(response.streaming_content).decode()
    lines = body.strip().splitlines()
    assert lines[0].startswith("fecha,usuario,web")
    assert len(lines) == 3
    assert "'=cmd()" in body and "'+x" in body and "'@motivo" in body


def test_activity_pagination(act_as) -> None:  # noqa: ANN001
    AccessLog.objects.bulk_create(
        [AccessLog(username="u", endpoint_name="w", url="http://x", allowed=True) for _ in range(120)]
    )
    client = act_as("noc_admin")
    url = reverse("gestion:activity")
    assert len(client.get(url).context["page"]) == 50
    assert len(client.get(url, {"pagina": 3}).context["page"]) == 20


# --- Resumen ------------------------------------------------------------------


def test_overview(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    for name in ("SNMP Monitoring", "SNMP Monitoring", "IBBS Dashboard y Alertas"):
        open_web(client, name)
    open_web(client, "BMS – Alertas")  # denegado
    data = act_as("noc_admin").get(reverse("gestion:overview")).context["data"]
    assert data.users_total == 29
    assert data.opens_today == 3 and data.opens_7d == 3 and data.denied_7d == 1
    assert data.recent_users == ["noc_viewer"]
    assert data.top_webs[0] == {"endpoint_name": "Monitoreo · SNMP Monitoring", "opens": 2, "people": 1}
    assert "noc_viewer" not in {u.username for u in data.inactive_users}
    assert len(data.inactive_users) == 10  # tope


def test_overview_ignores_old_activity(act_as) -> None:  # noqa: ANN001
    log = AccessLog.objects.create(
        user=User.objects.get(username="osc_viewer"), username="osc_viewer",
        endpoint_name="x", url="http://x", allowed=True,
    )
    AccessLog.objects.filter(pk=log.pk).update(created_at=timezone.now() - timedelta(days=40))
    data = act_as("noc_admin").get(reverse("gestion:overview")).context["data"]
    assert data.opens_7d == 0 and data.top_webs == [] and data.recent_users == []
