"""Inicio: banda de bienvenida y atajo de teclado al buscador."""
from __future__ import annotations

import pytest
from django.urls import reverse

from accounts.models import Team
from portal.models import Endpoint

pytestmark = pytest.mark.usefixtures("seeded")

DASHBOARD = reverse("portal:dashboard")


def open_web(client, name: str) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name=name)
    client.get(reverse("portal:go", args=[endpoint.pk]))


def test_welcome_band_greets_user_and_area(act_as) -> None:  # noqa: ANN001
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    assert "Hola, Demo NOC Viewer" in content
    assert 'id="titulo-bienvenida"' in content
    assert content.count("<h1") == 1  # un solo h1 por página
    assert "bg-brand-gradient" in content  # degradado magenta → celeste, como Report Generator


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


def test_most_used_section_is_gone(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    open_web(client, "SNMP Monitoring")
    response = client.get(DASHBOARD)
    assert "most_used" not in response.context
    assert "Más usadas" not in response.content.decode()
