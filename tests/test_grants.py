"""Acceso extra por usuario: amplía el alcance (team) pero nunca salta el rol mínimo."""
from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from portal.models import AccessLog, Endpoint, EndpointGrant
from portal.services.visibility import Access, decide

User = get_user_model()
pytestmark = pytest.mark.usefixtures("seeded")

DASHBOARD = reverse("portal:dashboard")


def grant(username: str, web: str) -> EndpointGrant:
    return EndpointGrant.objects.create(
        user=User.objects.get(username=username), endpoint=Endpoint.objects.get(name=web)
    )


def go(client, web: str):  # noqa: ANN001, ANN201
    return client.get(reverse("portal:go", args=[Endpoint.objects.get(name=web).pk]))


def listed(client) -> set[str]:  # noqa: ANN001
    cards = client.get(DASHBOARD).context["shell"].cards
    return {item.endpoint.name for card in cards for item in card.items}


def test_without_grant_other_team_web_is_hidden() -> None:
    user = User.objects.get(username="tsc_viewer")
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")  # NOC, OSC, SOC
    assert decide(user, endpoint).access is Access.HIDDEN


def test_grant_makes_web_visible_and_openable(act_as) -> None:  # noqa: ANN001
    client = act_as("tsc_viewer")
    assert "SNMP Monitoring" not in listed(client)
    assert go(client, "SNMP Monitoring").status_code == 403

    grant("tsc_viewer", "SNMP Monitoring")
    assert "SNMP Monitoring" in listed(client)
    assert go(client, "SNMP Monitoring").status_code == 302
    assert AccessLog.objects.filter(username="tsc_viewer", allowed=True).count() == 1


def test_grant_does_not_skip_minimum_role(act_as) -> None:  # noqa: ANN001
    reporter = Endpoint.objects.get(name="Report Generator")  # pide Operator; NOC, OSC, PMO
    grant("tsc_viewer", "Report Generator")
    client = act_as("tsc_viewer")
    decision = decide(User.objects.get(username="tsc_viewer"), reporter)
    assert decision.access is Access.LOCKED and "Operator" in decision.reason
    assert "Report Generator" in listed(client)  # visible con candado
    assert go(client, "Report Generator").status_code == 403

    User.objects.filter(username="tsc_viewer").update(role="Operator")
    assert go(client, "Report Generator").status_code == 302


def test_grant_is_per_user_and_per_web(act_as) -> None:  # noqa: ANN001
    grant("tsc_viewer", "SNMP Monitoring")
    assert "SNMP Monitoring" not in listed(act_as("ti_viewer"))
    assert "IBB Monitoring" not in listed(act_as("tsc_viewer"))


def test_grant_respects_inactive_web_and_account(act_as) -> None:  # noqa: ANN001
    grant("tsc_viewer", "SNMP Monitoring")
    Endpoint.objects.filter(name="SNMP Monitoring").update(is_active=False)
    assert "SNMP Monitoring" not in listed(act_as("tsc_viewer"))
    Endpoint.objects.filter(name="SNMP Monitoring").update(is_active=True)
    User.objects.filter(username="tsc_viewer").update(status="Suspended")
    assert act_as("tsc_viewer").get(DASHBOARD).status_code == 403


def test_grant_does_not_add_queries_per_endpoint(act_as, django_assert_max_num_queries) -> None:  # noqa: ANN001
    grant("tsc_viewer", "SNMP Monitoring")
    client = act_as("tsc_viewer")
    client.get(DASHBOARD)  # calienta sesión
    with django_assert_max_num_queries(20):
        assert client.get(DASHBOARD).status_code == 200


def test_unique_grant_per_user_and_web() -> None:
    grant("tsc_viewer", "SNMP Monitoring")
    with pytest.raises(Exception):  # noqa: B017, PT011
        grant("tsc_viewer", "SNMP Monitoring")


# --- Gestión desde el portal ---------------------------------------------------


def test_admin_adds_and_removes_grant(act_as) -> None:  # noqa: ANN001
    target = User.objects.get(username="tsc_viewer")
    web = Endpoint.objects.get(name="SNMP Monitoring")
    client = act_as("noc_admin")

    response = client.post(
        reverse("gestion:grant_add", args=[target.pk]), {"endpoint": web.pk, "reason": "Apoyo a NOC"}, follow=True
    )
    assert response.status_code == 200
    created = EndpointGrant.objects.get(user=target, endpoint=web)
    assert created.reason == "Apoyo a NOC" and created.granted_by.username == "noc_admin"
    assert "SNMP Monitoring" in client.get(reverse("gestion:user_edit", args=[target.pk])).content.decode()

    # duplicado: no se crea otro
    client.post(reverse("gestion:grant_add", args=[target.pk]), {"endpoint": web.pk})
    assert EndpointGrant.objects.filter(user=target).count() == 1

    client.post(reverse("gestion:grant_remove", args=[target.pk, created.pk]))
    assert not EndpointGrant.objects.filter(user=target).exists()


def test_only_admin_can_manage_grants(act_as) -> None:  # noqa: ANN001
    target = User.objects.get(username="tsc_viewer")
    web = Endpoint.objects.get(name="SNMP Monitoring")
    client = act_as("noc_manager")
    assert client.post(reverse("gestion:grant_add", args=[target.pk]), {"endpoint": web.pk}).status_code == 403
    assert not EndpointGrant.objects.exists()
    created = grant("tsc_viewer", "SNMP Monitoring")
    assert client.post(reverse("gestion:grant_remove", args=[target.pk, created.pk])).status_code == 403
    assert EndpointGrant.objects.count() == 1


def test_remove_grant_of_other_user_is_404(act_as) -> None:  # noqa: ANN001
    created = grant("tsc_viewer", "SNMP Monitoring")
    other = User.objects.get(username="ti_viewer")
    response = act_as("noc_admin").post(reverse("gestion:grant_remove", args=[other.pk, created.pk]))
    assert response.status_code == 404 and EndpointGrant.objects.count() == 1


def test_deleting_user_or_web_removes_grants() -> None:
    grant("tsc_viewer", "SNMP Monitoring")
    User.objects.get(username="tsc_viewer").delete()
    assert not EndpointGrant.objects.exists()
