"""Inicio: buscador de webs, «Mis favoritos», notificaciones y catálogo depurado."""
from __future__ import annotations

import importlib
import json
import re
from datetime import timedelta

import pytest
from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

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
    locked = Endpoint.objects.get(name="BMS Dashboard y Alertas")  # pide Operator
    assert reverse("portal:go", args=[allowed.pk]) in content
    assert reverse("portal:go", args=[locked.pk]) not in content
    assert "BMS Dashboard y Alertas" in content and "Bloqueado" in content
    assert 'openFirst()' in content and "data-open" in content


# --- Notificaciones --------------------------------------------------------------


def kinds(client) -> list[tuple[str, str]]:  # noqa: ANN001
    return [(n.kind, n.endpoint.name) for n in client.get(DASHBOARD).context["notifications"]]


def test_all_good_message_without_notifications(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_viewer").get(DASHBOARD)
    assert response.context["notifications"] == []
    content = response.content.decode()
    assert "Notificaciones" in content
    assert "Todo en orden" in content
    assert ">Destacadas<" not in content


def test_down_and_maintenance_notifications_most_serious_first(act_as) -> None:  # noqa: ANN001
    maint = Endpoint.objects.get(name="Topología")
    maint.notice = Notice.MAINTENANCE
    maint.save()
    nms = Endpoint.objects.get(name="NOC Dashboard")
    nms.notice = Notice.DOWN
    nms.notice_text = "Sin servicio, en revisión"
    nms.save()

    client = act_as("noc_viewer")
    assert kinds(client) == [("down", "NOC Dashboard"), ("maintenance", "Topología")]
    content = client.get(DASHBOARD).content.decode()
    assert "Caída" in content and "Sin servicio, en revisión" in content
    assert "Todo en orden" not in content
    assert "Caída desde" not in content  # solo la hora, sin «desde…»


def test_new_web_is_announced_for_a_week(act_as) -> None:  # noqa: ANN001
    snmp = Endpoint.objects.get(name="SNMP Monitoring")
    new = Endpoint.objects.create(module=snmp.module, name="Grafana NOC", url="https://grafana.example.test")
    client = act_as("noc_viewer")
    assert ("added", "Grafana NOC") in kinds(client)
    assert "Nueva" in client.get(DASHBOARD).content.decode()

    Endpoint.objects.filter(pk=new.pk).update(created_at=timezone.now() - timedelta(days=8))
    assert ("added", "Grafana NOC") not in kinds(client)


def test_seed_catalog_is_not_announced_as_new(act_as) -> None:  # noqa: ANN001
    # La carga inicial (fixture «seeded») no llena las notificaciones de «nuevas».
    assert Endpoint.objects.filter(created_at__isnull=False).count() == 0
    assert kinds(act_as("noc_viewer")) == []


def test_retired_web_is_announced_in_its_area_only(act_as) -> None:  # noqa: ANN001
    snmp = Endpoint.objects.get(name="SNMP Monitoring")
    snmp.is_active = False
    snmp.save()
    assert snmp.deactivated_at is not None

    client = act_as("noc_viewer")
    assert ("removed", "SNMP Monitoring") in kinds(client)
    content = client.get(DASHBOARD).content.decode()
    assert "Retirada" in content
    # La web retirada no se puede abrir desde la notificación.
    assert reverse("portal:go", args=[snmp.pk]) not in content
    # Reactivarla borra la notificación.
    snmp.is_active = True
    snmp.save()
    assert ("removed", "SNMP Monitoring") not in kinds(client)


def test_admin_deactivate_action_stamps_retirement() -> None:
    from django.contrib.admin.sites import site
    from django.test import RequestFactory

    from portal.admin import EndpointAdmin

    request = RequestFactory().post("/")
    request._messages = type("M", (), {"add": lambda *a, **k: None})()  # noqa: SLF001
    admin = EndpointAdmin(Endpoint, site)
    admin.deactivate(request, Endpoint.objects.filter(name="NOC Dashboard"))
    assert Endpoint.objects.get(name="NOC Dashboard").deactivated_at is not None


def test_short_when_shows_only_time_for_today() -> None:
    from datetime import timedelta

    from django.utils import timezone

    from portal.templatetags.portal_ui import short_when

    now = timezone.now()
    assert short_when(now) == timezone.localtime(now).strftime("%H:%M")
    assert "/" in short_when(now - timedelta(days=2))
    assert short_when(None) == ""


def test_notice_date_changes_only_with_the_notice() -> None:
    endpoint = Endpoint.objects.get(name="NOC Dashboard")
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
    assert json.loads(response["HX-Trigger"]) == {"favoritos-cambiados": {"id": endpoint.pk, "favorite": True}}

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
    om = Module.objects.create(slug="om", name="O&M", category="Operación")
    for module, name in ((reportes, OBSOLETE[0]), (reportes, OBSOLETE[1]), (om, OBSOLETE[2])):
        Endpoint.objects.create(module=module, name=name, url="http://192.168.20.48:5050/")

    migration = importlib.import_module("portal.migrations.0006_remove_obsolete_webs")
    migration.deactivate(django_apps, None)
    assert set(Endpoint.objects.filter(name__in=OBSOLETE, is_active=False).values_list("name", flat=True)) == set(OBSOLETE)

    migration.reactivate(django_apps, None)
    assert Endpoint.objects.filter(name__in=OBSOLETE, is_active=True).count() == 3


def test_favorite_star_sends_wanted_state_so_stale_stars_never_invert(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    url = reverse("portal:toggle_favorite", args=[endpoint.pk])
    user_favs = Favorite.objects.filter(user__username="noc_operator", endpoint=endpoint)

    # Dos «marcar» seguidos (doble clic o estrella vieja en otra sección): sigue marcado.
    client.post(url, {"favorite": "1"}, HTTP_HX_REQUEST="true")
    client.post(url, {"favorite": "1"}, HTTP_HX_REQUEST="true")
    assert user_favs.count() == 1
    assert "SNMP Monitoring" in client.get(reverse("portal:favorites_section")).content.decode()

    # Dos «quitar» seguidos: sigue desmarcado.
    response = client.post(url, {"favorite": "0"}, HTTP_HX_REQUEST="true")
    client.post(url, {"favorite": "0"}, HTTP_HX_REQUEST="true")
    assert user_favs.count() == 0
    assert json.loads(response["HX-Trigger"])["favoritos-cambiados"]["favorite"] is False
    # El botón devuelto ya pide el estado contrario.
    assert 'name="favorite" value="1"' in response.content.decode()


def test_every_star_of_a_web_carries_its_id_for_sync(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    client.post(reverse("portal:toggle_favorite", args=[endpoint.pk]), {"favorite": "1"})
    content = client.get(DASHBOARD).content.decode()
    # Sale en el buscador y en «Mis favoritos»: ambas estrellas marcadas y sincronizables.
    assert content.count(f'data-fav="{endpoint.pk}"') == 2
    assert content.count('aria-label="Quitar SNMP Monitoring de favoritos"') == 2


def test_retired_webs_are_grouped_in_one_line(act_as) -> None:  # noqa: ANN001
    for name in ("SNMP Monitoring", "Topología"):
        endpoint = Endpoint.objects.get(name=name)
        endpoint.is_active = False
        endpoint.save()
    response = act_as("noc_viewer").get(DASHBOARD)
    content = response.content.decode()
    assert "2 webs retiradas" in content
    assert response.context["notification_count"] == 1


def test_long_notice_message_is_shortened(act_as) -> None:  # noqa: ANN001
    nms = Endpoint.objects.get(name="NOC Dashboard")
    nms.notice = Notice.DOWN
    nms.notice_text = "Sin servicio desde las 09:40 por falla en el enlace principal; TI revisa el balanceador y el respaldo."
    nms.save()
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    assert nms.notice_text[:69] + "…" in content
    assert f'title="{nms.notice_text}"' in content  # el texto completo, al pasar el mouse


def test_header_shows_current_page(act_as) -> None:  # noqa: ANN001
    from portal.models import Module

    client = act_as("noc_viewer")
    module = Module.objects.get(slug="monitoreo")
    content = client.get(reverse("portal:module_detail", args=[module.slug])).content.decode()
    header = content[content.index("<header"):content.index("</header>")]
    assert module.name in header


def test_menu_is_grouped_by_area_and_opens_current_one(act_as) -> None:  # noqa: ANN001
    client = act_as("om_admin")
    content = client.get(reverse("portal:module_detail", args=["noc"])).content.decode()
    aside = content[content.index("<aside"):content.index("</aside>")]
    positions = [aside.index(f'aria-label="{name}"') for name in ("Operación", "Monitoreo", "Reportes")]
    assert 'aria-label="Regional"' not in aside
    monitoreo = aside[aside.index('aria-label="Monitoreo"'):aside.index('aria-label="Reportes"')]
    assert monitoreo.count('title="ALEPO"') == 1  # un solo ALEPO, dentro de Monitoreo
    assert positions == sorted(positions)
    # El área del módulo abierto viene desplegada; las demás, cerradas.
    assert aside.count(", true)\"") == 1 and "flyout('operacion', true)" in aside
    assert aside.index('aria-label="Operación"') < aside.index('title="NOC"') < aside.index('aria-label="Monitoreo"')
    # Plegado: cada área trae su panel flotante con el nombre resaltado y sus módulos.
    assert aside.count('x-show="fly"') == 5  # Inicio + 3 áreas + Administración
    # Administración: desplegable aparte, con el mismo estilo, al final.
    assert aside.index('aria-label="Reportes"') < aside.index('aria-label="Administración"')
    assert "flyout('administracion', false)" in aside


def test_dashboard_has_no_areas_section(act_as) -> None:  # noqa: ANN001
    assert 'id="titulo-areas"' not in act_as("om_admin").get(DASHBOARD).content.decode()



# --- Historial de notificaciones -------------------------------------------------


def history(client, tipo: str = "") -> list[tuple[str, str]]:  # noqa: ANN001
    url = reverse("portal:notification_history") + (f"?tipo={tipo}" if tipo else "")
    return [(e.kind, e.endpoint_name) for e in client.get(url).context["page"].object_list]


def test_history_records_outage_and_recovery(act_as) -> None:  # noqa: ANN001
    nms = Endpoint.objects.get(name="NOC Dashboard")
    nms.notice = Notice.DOWN
    nms.notice_text = "Sin servicio"
    nms.save()
    nms.notice = Notice.NONE
    nms.notice_text = ""
    nms.save()

    client = act_as("noc_viewer")
    assert history(client) == [("resolved", "NOC Dashboard"), ("down", "NOC Dashboard")]
    # Restablecida: ya no está en el panel del Inicio, pero queda en el historial.
    assert kinds(client) == []
    content = client.get(reverse("portal:notification_history")).content.decode()
    assert "Restablecida" in content and "Sin servicio" in content
    assert history(client, "down") == [("down", "NOC Dashboard")]


def test_history_records_new_and_retired_webs(act_as) -> None:  # noqa: ANN001
    snmp = Endpoint.objects.get(name="SNMP Monitoring")
    snmp.is_active = False
    snmp.save()
    new = Endpoint.objects.create(module=snmp.module, name="Grafana NOC", url="https://grafana.example.test")
    assert history(act_as("noc_viewer"))[:2] == [("added", new.name), ("removed", "SNMP Monitoring")]


def test_history_is_scoped_to_the_users_area(act_as) -> None:  # noqa: ANN001
    from accounts.models import Team

    noc_only = Endpoint.objects.filter(teams=Team.objects.get(name="NOC")).exclude(teams__name="TI").first()
    noc_only.notice = Notice.MAINTENANCE
    noc_only.save()
    assert ("maintenance", noc_only.name) in history(act_as("noc_viewer"))
    assert ("maintenance", noc_only.name) not in history(act_as("ti_viewer"))


def test_panel_links_to_history(act_as) -> None:  # noqa: ANN001
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    assert reverse("portal:notification_history") in content


def test_alepo_modules_are_in_monitoreo() -> None:
    from portal.models import Module

    assert set(Module.objects.filter(slug__startswith="alepo").values_list("category", flat=True)) == {"Monitoreo"}



def test_tracker_omnivista_and_regional_traffic_are_retired() -> None:
    import yaml
    from django.conf import settings

    names = {"Aplicativos Tracker", "Omnivista", "Tráfico región"}
    catalog = yaml.safe_load((settings.BASE_DIR / "config" / "seed_catalog.yaml").read_text(encoding="utf-8"))
    in_catalog = {ep["name"] for module in catalog["modules"] for ep in module.get("endpoints") or []}
    assert not names & in_catalog
    assert not Endpoint.objects.filter(name__in=names, is_active=True).exists()


def test_addresses_are_not_shown(act_as) -> None:  # noqa: ANN001
    client = act_as("tsc_admin")
    pages = [DASHBOARD, *(reverse("portal:module_detail", args=[slug]) for slug in ("monitoreo", "alepo", "centreon"))]
    hosts = {e.vm_host for e in Endpoint.objects.all() if e.vm_host}
    for page in pages:
        visible = re.sub(r"<script.*?</script>", "", client.get(page).content.decode(), flags=re.S)
        assert not [h for h in hosts if h in visible], page


def test_indisponibilidad_points_to_its_new_address() -> None:
    endpoint = Endpoint.objects.get(name="Dashboard de indisponibilidad")
    assert endpoint.url == "http://10.171.5.23:5001"
    assert endpoint.address == "10.171.5.23:5001"



def test_address_shows_default_port_when_url_has_none() -> None:
    assert Endpoint(url="http://10.254.31.188/yofc-operador").address == "10.254.31.188:80"
    assert Endpoint(url="https://fms.example.test/x").address == "fms.example.test:443"



def test_names_descriptions_and_moves() -> None:
    from portal.models import Module

    for name in ("NOC Dashboard", "SOC Dashboard", "Dashboard de indisponibilidad", "Monitoreo Nokia Data"):
        assert Endpoint.objects.filter(name=name, is_active=True).exists(), name
    assert Endpoint.objects.get(name="IBB Monitoring").description == "Sistema de monitoreo de IBB, CAD y Plaza"
    assert Endpoint.objects.get(name="Topología").description == "Diagrama topológico de la red"
    assert Endpoint.objects.get(name="Monitoreo Nokia Data").description == "Verificación de reportes de calidad"
    # Todas las webs tienen una descripción corta.
    assert not Endpoint.objects.filter(is_active=True, description="").exists()
    # Penalty System y Outage Portal pasan a Reportes.
    for name in ("Penalty System", "Outage Portal"):
        assert Endpoint.objects.get(name=name).module.category == "Reportes"
    assert not Module.objects.filter(slug="om").exists()



def test_description_fixes() -> None:
    expected = {
        "SNMP Monitoring": "Monitoreo de equipos (Rectificadores, Generadores, AA) por SNMP",
        "Speedtest-Internet – San Martín": "Reporte de calidad Speedtest-Internet del IBB",
        "BMS Dashboard y Alertas": "Battery Management system",
        "Centreon TX – Ancash": "Monitoreo de la red de transporte en Centreon AX",
        "Portal de regiones – Ancash": "Reporte de calidad Speedtest-Intranet del IBB",
    }
    for name, text in expected.items():
        assert Endpoint.objects.get(name=name).description == text, name


def module_page(client, slug: str, query: str = ""):  # noqa: ANN001, ANN201
    return client.get(reverse("portal:module_detail", args=[slug]) + query)


def labels(row) -> list[str]:  # noqa: ANN001
    return [button.label for button in row.buttons]


def test_alepo_is_one_module_with_a_tab_per_function(act_as) -> None:  # noqa: ANN001
    client = act_as("tsc_admin")
    page = module_page(client, "alepo").context["page"]
    assert [(t.name, t.active) for t in page.tabs] == [("BSS", True), ("OSS", False), ("Reporter", False), ("Grafana", False)]
    # BSS: TX en cuatro regiones y AX solo en Lima.
    assert [(r.title, labels(r)) for r in page.rows] == [
        ("Ancash", ["Abrir TX"]), ("Arequipa", ["Abrir TX"]), ("La Libertad", ["Abrir TX"]),
        ("San Martín", ["Abrir TX"]), ("Lima", ["Abrir AX"]),
    ]
    oss = module_page(client, "alepo", "?funcion=oss").context["page"]
    assert [labels(r) for r in oss.rows] == [["Abrir TX", "Abrir AX"]] * 4
    assert module_page(client, "alepo", "?funcion=no-existe").context["page"].tabs[0].active


def test_old_alepo_addresses_lead_to_their_tab(act_as) -> None:  # noqa: ANN001
    response = module_page(act_as("tsc_admin"), "alepo-oss")
    assert response.status_code == 302
    assert response.url == reverse("portal:module_detail", args=["alepo"]) + "?funcion=oss"


def test_speedtest_modules_live_in_reportes(act_as) -> None:  # noqa: ANN001
    client = act_as("tsc_admin")
    reportes = module_page(client, "reportes").context["page"]
    assert [row.title for row in reportes.rows] == [
        "Report Generator", "Dashboard de indisponibilidad", "YOFC Report System", "Penalty System", "Outage Portal",
    ]
    internet = module_page(client, "speedtest-internet")
    assert internet.context["module"].category == "Reportes"
    assert [row.title for row in internet.context["page"].rows] == ["Ancash", "Arequipa", "La Libertad", "San Martín"]
    intranet = module_page(client, "speedtest-intranet")
    assert intranet.context["module"].category == "Reportes"
    assert intranet.context["page"].tabs == []
    assert module_page(client, "portal-regional").url.startswith("/m/speedtest-intranet/")
    rankings = module_page(client, "rankings")  # módulo aparte
    assert rankings.context["module"].category == "Reportes"
    assert len(rankings.context["page"].rows) == 4


def test_every_module_has_the_same_table_header(act_as) -> None:  # noqa: ANN001
    from portal.models import Module

    client = act_as("tsc_admin")
    headers = set()
    for slug in Module.objects.values_list("slug", flat=True):
        content = module_page(client, slug).content.decode()
        headers.add(content[content.index("<thead"):content.index("</thead>")])
    assert len(headers) == 1


# --- Migración 0014: también debe funcionar con lo que ya hay en el servidor -----


def run_corrections() -> None:
    importlib.import_module("portal.migrations.0014_portal_corrections").forwards(django_apps, None)


def test_migration_merges_alepo_modules_and_keeps_webs() -> None:
    from portal.models import Module

    alepo = Module.objects.get(slug="alepo")
    pk = alepo.endpoints.get(name="OSS – Ancash (TX)").pk
    Module.objects.filter(slug="alepo").update(slug="alepo-oss", name="ALEPO – OSS")
    run_corrections()
    assert Endpoint.objects.get(pk=pk).module.slug == "alepo"
    assert not Module.objects.get(slug="alepo-oss").is_active


def test_migration_keeps_the_report_generator_added_from_the_admin(act_as) -> None:  # noqa: ANN001
    from portal.models import Favorite

    old = Endpoint.objects.get(name="Report Generator")
    Endpoint.objects.filter(pk=old.pk).update(name="Reporter")
    added = Endpoint.objects.create(module=old.module, name="Report Generator", url="https://reports.example.test")
    user = get_user_model().objects.get(username="noc_operator")
    Favorite.objects.create(user=user, endpoint=old)
    run_corrections()
    added.refresh_from_db()
    old.refresh_from_db()
    assert (added.is_active, old.is_active) == (True, False)
    assert added.url == "https://reports.example.test" and added.description
    assert Favorite.objects.filter(user=user, endpoint=added).exists()


def test_migration_moves_speedtest_and_regional_webs_without_touching_urls() -> None:
    from portal.models import Module

    before = dict(Endpoint.objects.values_list("pk", "url"))
    reportes = Module.objects.get(slug="reportes")
    for endpoint in Endpoint.objects.filter(module__slug="speedtest-internet"):
        name = endpoint.name.replace("Speedtest-Internet", "Speedtest IBB")
        Endpoint.objects.filter(pk=endpoint.pk).update(module=reportes, name=name)
    Module.objects.filter(slug="speedtest-intranet").update(slug="portal-regional", category="Regional")
    Module.objects.filter(slug="speedtest-internet").delete()

    for name in ("0015_speedtest_modules", "0017_rankings_own_module"):
        importlib.import_module(f"portal.migrations.{name}").forwards(django_apps, None)

    assert dict(Endpoint.objects.values_list("pk", "url")) == before
    assert Module.objects.get(slug="speedtest-internet").endpoints.count() == 4
    assert Module.objects.get(slug="speedtest-intranet").endpoints.count() == 4
    rankings = Module.objects.get(slug="rankings")
    assert rankings.is_active and rankings.endpoints.count() == 4
    assert not Module.objects.filter(category="Regional", is_active=True).exists()


def test_migration_respects_descriptions_edited_in_the_admin() -> None:
    Endpoint.objects.filter(name="IBBS Dashboard").update(description="Texto del área")
    run_corrections()
    assert Endpoint.objects.get(name="IBBS Dashboard").description == "Texto del área"


def test_systems_that_do_not_exist_are_removed_without_notifications() -> None:
    from portal.models import Module, NotificationEvent

    fake = Endpoint(module=Module.objects.get(slug="noc"), name="SOC Analytics", url="https://x.example.test")
    fake.track_changes = False
    fake.save()
    run_corrections()
    fake.refresh_from_db()
    assert not fake.is_active and fake.deactivated_at is None
    assert not NotificationEvent.objects.filter(endpoint=fake).exists()


def test_menu_follows_the_module_order_not_the_creation_order(act_as) -> None:  # noqa: ANN001
    from portal.models import Module

    Module.objects.filter(slug="centreon").update(order=1)
    cards = act_as("tsc_admin").get(DASHBOARD).context["shell"].cards
    assert cards[0].module.slug == "centreon"


def test_migration_describes_payments_and_report_control() -> None:
    from portal.models import Module

    payments = Module.objects.create(slug="payments", name="Payments", category="Reportes")
    web = Endpoint.objects.create(module=payments, name="Payments Web", url="https://pay.example.test")
    control = Endpoint.objects.create(
        module=Module.objects.get(slug="reportes"), name="Report Control", url="https://control.example.test"
    )
    importlib.import_module("portal.migrations.0018_payments_report_control_descriptions").forwards(django_apps, None)
    web.refresh_from_db()
    control.refresh_from_db()
    assert web.description == "Monitoreo de pagos de Servicios"
    assert control.description == "Seguimiento de cumplimiento de reportes"
