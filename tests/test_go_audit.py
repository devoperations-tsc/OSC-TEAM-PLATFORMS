"""Fase 5: auditoría de /go/<endpoint_id>/."""
from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from accounts.models import Team
from accounts.roles import Role, Status
from portal.models import AccessLog, Endpoint

User = get_user_model()
pytestmark = pytest.mark.usefixtures("seeded")


def go_url(endpoint: Endpoint) -> str:
    return reverse("portal:go", args=[endpoint.pk])


def test_allowed_access_is_audited(act_as) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    before = timezone.now()
    response = act_as("noc_viewer").get(go_url(endpoint), REMOTE_ADDR="10.20.30.40")
    assert response.status_code == 302 and response.url == endpoint.url

    entry = AccessLog.objects.get()
    assert entry.user.username == "noc_viewer"
    assert entry.username == "noc_viewer"
    assert entry.endpoint == endpoint
    assert entry.endpoint_name == "Monitoreo · SNMP Monitoring"
    assert entry.url == endpoint.url
    assert entry.ip_address == "10.20.30.40"
    assert entry.allowed is True
    assert entry.reason == ""
    assert entry.browsing_team is None
    assert before <= entry.created_at <= timezone.now()


def test_denied_by_role_is_audited(act_as) -> None:  # noqa: ANN001
    bms = Endpoint.objects.get(module__slug="bms")
    response = act_as("noc_viewer").get(go_url(bms))
    assert response.status_code == 403
    entry = AccessLog.objects.get()
    assert entry.allowed is False
    assert "Requiere rol Operator" in entry.reason
    assert entry.endpoint == bms


def test_denied_by_team_is_audited(act_as) -> None:  # noqa: ANN001
    cad = Endpoint.objects.get(module__slug="cad")
    assert act_as("noc_manager").get(go_url(cad)).status_code == 403
    entry = AccessLog.objects.get()
    assert entry.allowed is False
    assert "área" in entry.reason


def test_browsed_area_is_recorded(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    ti = Team.objects.get(name="TI")
    client.post(reverse("portal:set_area"), {"team": ti.pk})
    cad = Endpoint.objects.get(module__slug="cad")
    assert client.get(go_url(cad)).status_code == 302
    entry = AccessLog.objects.get()
    assert entry.allowed is True
    assert entry.browsing_team == ti


def test_unsafe_url_is_blocked_and_audited(act_as) -> None:  # noqa: ANN001
    """Aunque una URL peligrosa llegue a la base saltándose la validación, /go/ no redirige."""
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    Endpoint.objects.filter(pk=endpoint.pk).update(url="javascript:alert(1)")
    response = act_as("noc_admin").get(go_url(endpoint))
    assert response.status_code == 403
    entry = AccessLog.objects.get()
    assert entry.allowed is False
    assert "URL" in entry.reason


def test_not_found_and_inactive_are_not_audited(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_admin")
    assert client.get(reverse("portal:go", args=[999999])).status_code == 404
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    Endpoint.objects.filter(pk=endpoint.pk).update(is_active=False)
    assert client.get(go_url(endpoint)).status_code == 404
    assert AccessLog.objects.count() == 0


def test_unauthenticated_and_inactive_users_do_not_reach_go(client, act_as, settings) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    settings.DEBUG = False
    assert client.get(go_url(endpoint)).status_code == 403  # sin usuario

    User.objects.filter(username="noc_viewer").update(status=Status.SUSPENDED)
    assert act_as("noc_viewer").get(go_url(endpoint)).status_code == 403
    assert AccessLog.objects.count() == 0


def test_go_only_accepts_get(act_as) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    assert act_as("noc_viewer").post(go_url(endpoint)).status_code == 405
    assert AccessLog.objects.count() == 0


def test_each_open_creates_one_entry(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    endpoint = Endpoint.objects.get(name="Report Generator")
    for _ in range(3):
        client.get(go_url(endpoint))
    assert AccessLog.objects.filter(allowed=True, endpoint=endpoint).count() == 3


# --- IP del cliente -----------------------------------------------------------


def test_x_forwarded_for_is_ignored_by_default(act_as) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    act_as("noc_viewer").get(
        go_url(endpoint), REMOTE_ADDR="10.0.0.5", HTTP_X_FORWARDED_FOR="1.2.3.4"
    )
    assert AccessLog.objects.get().ip_address == "10.0.0.5"


def test_x_forwarded_for_used_when_trusted(act_as, settings) -> None:  # noqa: ANN001
    settings.PORTAL_TRUST_X_FORWARDED_FOR = True
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    client = act_as("noc_viewer")
    client.get(go_url(endpoint), REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="10.9.8.7, 127.0.0.1")
    assert AccessLog.objects.latest("pk").ip_address == "10.9.8.7"
    # Cabecera inválida: se cae a REMOTE_ADDR en lugar de fallar.
    client.get(go_url(endpoint), REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="no-es-una-ip")
    assert AccessLog.objects.latest("pk").ip_address == "127.0.0.1"


# --- Persistencia y admin -------------------------------------------------------


def test_log_survives_deletion_of_user_and_endpoint(act_as) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    act_as("noc_viewer").get(go_url(endpoint))
    User.objects.get(username="noc_viewer").delete()
    endpoint.delete()
    entry = AccessLog.objects.get()
    assert entry.user is None and entry.endpoint is None
    assert entry.username == "noc_viewer"
    assert entry.endpoint_name == "Monitoreo · SNMP Monitoring"
    assert entry.url == "http://192.168.20.46:8001/"


def test_admin_audit_is_read_only(client, act_as) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    act_as("noc_viewer").get(go_url(endpoint))
    act_as("noc_viewer").get(go_url(Endpoint.objects.get(module__slug="bms")))
    entry = AccessLog.objects.filter(allowed=True).get()

    root = User.objects.create_superuser(
        username="root", password="x", role=Role.ADMIN, status=Status.ACTIVE
    )
    client.force_login(root)
    changelist = reverse("admin:portal_accesslog_changelist")

    response = client.get(changelist)
    assert response.status_code == 200
    assert response.context["cl"].result_count == 2
    response = client.get(changelist, {"allowed__exact": 0})
    assert [e.allowed for e in response.context["cl"].result_list] == [False]
    assert client.get(changelist, {"q": "noc_viewer"}).context["cl"].result_count == 2

    assert client.get(reverse("admin:portal_accesslog_add")).status_code == 403
    detail = reverse("admin:portal_accesslog_change", args=[entry.pk])
    assert client.get(detail).status_code == 200  # se puede ver
    assert client.post(detail, {"username": "otro"}).status_code == 403  # no editar
    assert client.post(reverse("admin:portal_accesslog_delete", args=[entry.pk]), {"post": "yes"}).status_code == 403
    entry.refresh_from_db()
    assert entry.username == "noc_viewer"
