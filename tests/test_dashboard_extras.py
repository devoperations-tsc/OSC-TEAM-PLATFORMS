"""Inicio: banda de bienvenida, atajo de teclado al buscador y «Más usadas por ti»."""
from __future__ import annotations

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from accounts.models import Team
from portal.models import AccessLog, Endpoint
from portal.services import launcher

User = get_user_model()
pytestmark = pytest.mark.usefixtures("seeded")

DASHBOARD = reverse("portal:dashboard")


def open_web(client, name: str) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name=name)
    client.get(reverse("portal:go", args=[endpoint.pk]))


def recent_names(client) -> list[str]:  # noqa: ANN001
    return [item.endpoint.name for item in client.get(DASHBOARD).context["recents"]]


def test_welcome_band_greets_user_and_area(act_as) -> None:  # noqa: ANN001
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    assert "Hola, Demo NOC Viewer" in content
    assert 'id="titulo-bienvenida"' in content
    assert content.count("<h1") == 1  # un solo h1 por página
    assert "bg-linear-135" in content  # degradado diagonal de la marca


def test_welcome_band_shows_browsed_area(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    client.post(reverse("portal:set_area"), {"team": Team.objects.get(name="TI").pk})
    content = client.get(DASHBOARD).content.decode()
    # La banda de bienvenida es compacta (solo el saludo); el área explorada la indica el banner superior.
    assert "Estás viendo: <strong>TI</strong>" in content
    assert "Explorando TI" not in content


def test_search_shortcut_markup(act_as) -> None:  # noqa: ANN001
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    assert 'x-ref="search"' in content
    assert "focusSearch($event)" in content
    assert "atajo: tecla /" in content  # el lector de pantalla también lo anuncia


# --- Más usadas por ti --------------------------------------------------------


def most_used_names(client) -> list[str]:  # noqa: ANN001
    return [usage.endpoint.name for usage in client.get(DASHBOARD).context["most_used"]]


def test_most_used_empty_without_history(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_viewer").get(DASHBOARD)
    assert response.context["most_used"] == []
    assert "aquí aparecerán las que más usas" in response.content.decode()


def test_most_used_ordered_by_opens_then_recency(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    for name in ("Topología", "SNMP Monitoring", "SNMP Monitoring", "IBBS", "SNMP Monitoring", "IBBS", "Topología", "IBBS"):
        open_web(client, name)
    usage = client.get(DASHBOARD).context["most_used"]
    assert [(u.endpoint.name, u.opens) for u in usage] == [("IBBS", 3), ("SNMP Monitoring", 3), ("Topología", 2)]
    assert "3 aperturas" in client.get(DASHBOARD).content.decode()


def test_most_used_limit(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    names = ["NOC", "IBB Monitoring", "SNMP Monitoring", "Topología", "IBBS", "Reporter", "Indisponibilidad"]
    for name in names:
        open_web(client, name)
    assert len(most_used_names(client)) == 6


def test_most_used_ignores_denied_attempts(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    open_web(client, "BMS – Alertas")  # pide Operator: denegado
    assert AccessLog.objects.filter(allowed=False).count() == 1
    assert most_used_names(client) == []


def test_most_used_are_per_user(act_as) -> None:  # noqa: ANN001
    open_web(act_as("noc_viewer"), "SNMP Monitoring")
    assert most_used_names(act_as("osc_viewer")) == []


def test_most_used_only_last_30_days(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    open_web(client, "SNMP Monitoring")
    open_web(client, "IBBS")
    AccessLog.objects.filter(endpoint__name="IBBS").update(created_at=timezone.now() - timedelta(days=31))
    assert most_used_names(client) == ["SNMP Monitoring"]


def test_most_used_drop_webs_no_longer_available(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    open_web(client, "SNMP Monitoring")
    open_web(client, "IBBS")
    Endpoint.objects.filter(name="IBBS").update(is_active=False)
    assert most_used_names(client) == ["SNMP Monitoring"]

    # Pierde el permiso (rol mínimo sube por encima del suyo): ya no se ofrece.
    Endpoint.objects.filter(name="SNMP Monitoring").update(min_role="Manager")
    assert most_used_names(client) == []


def test_most_used_survive_deleted_endpoint(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    open_web(client, "SNMP Monitoring")
    open_web(client, "IBBS")
    Endpoint.objects.get(name="IBBS").delete()
    assert most_used_names(client) == ["SNMP Monitoring"]


def test_most_used_query_count_is_bounded(act_as, django_assert_max_num_queries) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    for name in ("NOC", "IBBS", "SNMP Monitoring", "Topología", "Reporter"):
        open_web(client, name)
    user = User.objects.get(username="noc_operator")
    with django_assert_max_num_queries(4):  # conteo + endpoints + teams + accesos extra
        launcher.most_used_items(user, None)
