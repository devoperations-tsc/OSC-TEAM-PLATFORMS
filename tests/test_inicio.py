"""Inicio: buscador de webs, destacadas y avisos, «Mis favoritos» y catálogo depurado."""
from __future__ import annotations

import importlib

import pytest
from django.apps import apps as django_apps
from django.urls import reverse

from portal.models import Endpoint, Favorite, Notice

pytestmark = pytest.mark.usefixtures("seeded")

DASHBOARD = reverse("portal:dashboard")


# --- La cuadrícula de módulos ya no se repite en el Inicio -----------------------


def test_dashboard_does_not_repeat_module_grid(act_as) -> None:  # noqa: ANN001
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    assert "aria-controls=\"modulo-" not in content
    assert 'id="filtro-categoria"' not in content
    # Los módulos siguen en el menú lateral.
    assert reverse("portal:module_detail", args=["monitoreo"]) in content


# --- Buscador de webs ---------------------------------------------------------


def test_search_lists_area_webs_with_normalized_text(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_viewer").get(DASHBOARD)
    data = {row["id"]: row["search"] for row in response.context["search_data"]}
    topologia = Endpoint.objects.get(name="Topología")
    assert "topologia" in data[topologia.pk]  # sin tilde y en minúsculas
    assert "monitoreo" in data[topologia.pk]  # incluye el módulo
    cad = Endpoint.objects.get(module__slug="cad")
    assert cad.pk not in data  # CAD no es del área NOC


def test_search_results_open_allowed_and_lock_the_rest(act_as) -> None:  # noqa: ANN001
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    allowed = Endpoint.objects.get(name="SNMP Monitoring")
    locked = Endpoint.objects.get(name="BMS – Alertas")  # pide Operator
    assert reverse("portal:go", args=[allowed.pk]) in content
    assert reverse("portal:go", args=[locked.pk]) not in content
    assert "BMS – Alertas" in content and "Bloqueado" in content
    assert 'openFirst()' in content and "data-open" in content


# --- Destacadas y avisos --------------------------------------------------------


def test_notices_strip_and_featured_cards(act_as) -> None:  # noqa: ANN001
    Endpoint.objects.filter(name__in=["SNMP Monitoring", "NMS Platform"]).update(is_featured=True)
    maint = Endpoint.objects.get(name="Topología")
    maint.notice = Notice.MAINTENANCE
    maint.save()
    nms = Endpoint.objects.get(name="NMS Platform")
    nms.notice = Notice.DOWN
    nms.notice_text = "Sin servicio, en revisión"
    nms.save()

    response = act_as("noc_viewer").get(DASHBOARD)
    # Avisos: la caída antes que el mantenimiento, en la franja de una línea.
    assert [item.endpoint.name for item in response.context["notices"]] == ["NMS Platform", "Topología"]
    # Destacadas: solo las que no tienen aviso (la caída ya sale arriba).
    assert [item.endpoint.name for item in response.context["featured"]] == ["SNMP Monitoring"]
    content = response.content.decode()
    assert "Caída" in content and "Sin servicio, en revisión" in content
    assert ">Destacadas<" in content


def test_short_when_shows_only_time_for_today() -> None:
    from datetime import timedelta

    from django.utils import timezone

    from portal.templatetags.portal_ui import short_when

    now = timezone.now()
    assert short_when(now) == timezone.localtime(now).strftime("%H:%M")
    assert "/" in short_when(now - timedelta(days=2))
    assert short_when(None) == ""


def test_featured_respects_visibility(act_as) -> None:  # noqa: ANN001
    Endpoint.objects.filter(module__slug="cad").update(is_featured=True)  # CAD no es del área NOC
    response = act_as("noc_viewer").get(DASHBOARD)
    assert response.context["featured"] == []
    assert ">Destacadas<" not in response.content.decode()


def test_notice_date_changes_only_with_the_notice() -> None:
    endpoint = Endpoint.objects.get(name="NOC")
    assert endpoint.notice_updated_at is None

    endpoint.notice = Notice.MAINTENANCE
    endpoint.save()
    first = Endpoint.objects.get(pk=endpoint.pk).notice_updated_at
    assert first is not None

    endpoint = Endpoint.objects.get(pk=endpoint.pk)
    endpoint.description = "otro texto"
    endpoint.save()
    assert Endpoint.objects.get(pk=endpoint.pk).notice_updated_at == first

    endpoint.notice = Notice.NONE
    endpoint.save()
    assert Endpoint.objects.get(pk=endpoint.pk).notice_updated_at is None


def test_module_page_shows_notice(act_as) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    endpoint.notice = Notice.MAINTENANCE
    endpoint.notice_text = "Ventana hasta las 18:00"
    endpoint.save()
    content = act_as("noc_viewer").get(reverse("portal:module_detail", args=["monitoreo"])).content.decode()
    assert "En mantenimiento" in content and "Ventana hasta las 18:00" in content


# --- Mis favoritos ---------------------------------------------------------------


def test_favorites_empty_state_explains_how_to_add(act_as) -> None:  # noqa: ANN001
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    assert "Mis favoritos" in content
    assert "Aún no tienes favoritos" in content


def test_toggle_favorite_asks_dashboard_to_refresh(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    response = client.post(reverse("portal:toggle_favorite", args=[endpoint.pk]), HTTP_HX_REQUEST="true")
    assert response["HX-Trigger"] == "favoritos-cambiados"

    section = client.get(reverse("portal:favorites_section"))
    assert section.status_code == 200
    content = section.content.decode()
    assert 'id="seccion-favoritos"' in content
    assert "SNMP Monitoring" in content
    assert reverse("portal:go", args=[endpoint.pk]) in content


def test_favorites_section_is_per_user(act_as) -> None:  # noqa: ANN001
    from django.contrib.auth import get_user_model

    other = get_user_model().objects.get(username="osc_viewer")
    Favorite.objects.create(user=other, endpoint=Endpoint.objects.get(name="SNMP Monitoring"))
    content = act_as("noc_operator").get(reverse("portal:favorites_section")).content.decode()
    assert "Aún no tienes favoritos" in content


# --- Webs que ya no corresponden ----------------------------------------------------

OBSOLETE = ("Dashboard de reportes", "Indicadores por región", "Sistema de análisis")


def test_obsolete_webs_are_not_in_catalog() -> None:
    assert not Endpoint.objects.filter(name__in=OBSOLETE).exists()


def test_migration_deactivates_obsolete_webs() -> None:
    from portal.models import Module

    reportes = Module.objects.get(slug="reportes")
    om = Module.objects.get(slug="om")
    for module, name in ((reportes, OBSOLETE[0]), (reportes, OBSOLETE[1]), (om, OBSOLETE[2])):
        Endpoint.objects.create(module=module, name=name, url="http://192.168.20.48:5050/")

    migration = importlib.import_module("portal.migrations.0006_remove_obsolete_webs")
    migration.deactivate(django_apps, None)
    assert set(Endpoint.objects.filter(name__in=OBSOLETE, is_active=False).values_list("name", flat=True)) == set(OBSOLETE)

    migration.reactivate(django_apps, None)
    assert Endpoint.objects.filter(name__in=OBSOLETE, is_active=True).count() == 3
