"""Admin: clasificación en lote de webs (módulo, teams, rol mínimo, ambiente)."""
from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from accounts.models import Team
from portal.models import Endpoint

pytestmark = pytest.mark.usefixtures("seeded")
URL = reverse("admin:portal_endpoint_changelist")


@pytest.fixture
def admin_client() -> Client:
    user = get_user_model().objects.create_superuser("root", password="x-test-only")
    client = Client()
    client.force_login(user)
    return client


def pks(prefix: str) -> list[int]:
    return list(Endpoint.objects.filter(module__slug__startswith=prefix).values_list("pk", flat=True))


def run(client: Client, ids: list[int], **data: object):  # noqa: ANN201
    return client.post(URL, {"action": "classify", "_selected_action": ids, **data}, follow=True)


def test_form_is_shown_first(admin_client: Client) -> None:
    response = run(admin_client, pks("centreon"))
    assert response.status_code == 200
    assert "Clasificar webs en lote" in response.content.decode()


def test_replace_teams_and_role(admin_client: Client) -> None:
    ids = pks("alepo-")
    noc, ti = Team.objects.get(name="NOC"), Team.objects.get(name="TI")
    run(admin_client, ids, apply=1, teams_mode="replace", teams=[noc.pk, ti.pk], min_role="Operator")
    for endpoint in Endpoint.objects.filter(pk__in=ids):
        assert sorted(endpoint.teams.values_list("name", flat=True)) == ["NOC", "TI"]
        assert endpoint.min_role == "Operator"


def test_add_teams_keeps_existing_and_all_clears(admin_client: Client) -> None:
    snmp = Endpoint.objects.get(name="SNMP Monitoring")  # NOC, OSC, SOC
    tsc = Team.objects.get(name="TSC")
    run(admin_client, [snmp.pk], apply=1, teams_mode="add", teams=[tsc.pk])
    assert sorted(snmp.teams.values_list("name", flat=True)) == ["NOC", "OSC", "SOC", "TSC"]
    run(admin_client, [snmp.pk], apply=1, teams_mode="all")
    assert snmp.teams.count() == 0


def test_blank_fields_change_nothing_and_move_module(admin_client: Client) -> None:
    ids = pks("rankings")
    before = set(Endpoint.objects.filter(pk__in=ids).values_list("min_role", flat=True))
    run(admin_client, ids, apply=1)
    assert set(Endpoint.objects.filter(pk__in=ids).values_list("min_role", flat=True)) == before

    target = Endpoint.objects.get(name="Omnivista").module
    run(admin_client, ids, apply=1, module=target.pk)
    assert set(Endpoint.objects.filter(pk__in=ids).values_list("module", flat=True)) == {target.pk}


def test_teams_required_for_replace(admin_client: Client) -> None:
    ids = pks("centreon")
    response = run(admin_client, ids, apply=1, teams_mode="replace")
    assert "Elige al menos un team" in response.content.decode()
