"""Dashboard: banda de bienvenida, "Abiertas recientemente" y atajo de teclado al buscador."""
from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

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


# --- Recientes ----------------------------------------------------------------


def test_recents_empty_without_history(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_viewer").get(DASHBOARD)
    assert response.context["recents"] == []
    assert "Abiertas recientemente" not in response.content.decode()


def test_recents_most_recent_first_without_duplicates(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    for name in ("SNMP Monitoring", "Topología", "SNMP Monitoring", "IBBS"):
        open_web(client, name)
    assert recent_names(client) == ["IBBS", "SNMP Monitoring", "Topología"]
    assert "Abiertas recientemente" in client.get(DASHBOARD).content.decode()


def test_recents_limit(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    names = ["NOC", "IBB Monitoring", "SNMP Monitoring", "Topología", "IBBS", "Reporter", "Indisponibilidad"]
    for name in names:
        open_web(client, name)
    assert recent_names(client) == list(reversed(names))[:5]


def test_recents_ignore_denied_attempts(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    open_web(client, "BMS – Alertas")  # pide Operator: denegado
    assert AccessLog.objects.filter(allowed=False).count() == 1
    assert recent_names(client) == []


def test_recents_are_per_user(act_as) -> None:  # noqa: ANN001
    open_web(act_as("noc_viewer"), "SNMP Monitoring")
    assert recent_names(act_as("osc_viewer")) == []


def test_recents_drop_webs_no_longer_available(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    open_web(client, "SNMP Monitoring")
    open_web(client, "IBBS")
    Endpoint.objects.filter(name="IBBS").update(is_active=False)
    assert recent_names(client) == ["SNMP Monitoring"]

    # Pierde el permiso (rol mínimo sube por encima del suyo): ya no se ofrece.
    Endpoint.objects.filter(name="SNMP Monitoring").update(min_role="Manager")
    assert recent_names(client) == []


def test_recents_survive_deleted_endpoint(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    open_web(client, "SNMP Monitoring")
    open_web(client, "IBBS")
    Endpoint.objects.get(name="IBBS").delete()
    assert recent_names(client) == ["SNMP Monitoring"]


def test_recents_query_count_is_bounded(act_as, django_assert_max_num_queries) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    for name in ("NOC", "IBBS", "SNMP Monitoring", "Topología", "Reporter"):
        open_web(client, name)
    user = User.objects.get(username="noc_operator")
    with django_assert_max_num_queries(3):  # historial + endpoints + teams
        launcher.recent_items(user, None)
