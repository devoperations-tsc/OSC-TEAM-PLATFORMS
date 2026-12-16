"""Fase 4: dashboard, vista de módulo, "Ver otra área", favoritos y simulador."""
from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from accounts.auth.simulated import SESSION_KEY
from accounts.models import Team
from accounts.roles import Status
from portal.models import Endpoint, Favorite, Module
from portal.templatetags.portal_ui import resolve_icon

User = get_user_model()
pytestmark = pytest.mark.usefixtures("seeded")

DASHBOARD = reverse("portal:dashboard")


def card_names(response) -> list[str]:  # noqa: ANN001
    return [card.module.name for card in response.context["shell"].cards]


def module_url(slug: str) -> str:
    return reverse("portal:module_detail", args=[slug])


def browse(client, team_name: str | None):  # noqa: ANN001, ANN201
    team_id = Team.objects.get(name=team_name).pk if team_name else ""
    return client.post(reverse("portal:set_area"), {"team": team_id})


# --- Dashboard --------------------------------------------------------------


def test_dashboard_shows_own_team_modules(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_operator").get(DASHBOARD)
    assert response.status_code == 200
    # NOC no tiene CAD ni SOC (la web de SOC es solo de ese team). Los módulos nuevos (sin clasificar) son públicos.
    assert card_names(response) == [
        "NOC", "Monitoreo", "Reportes y calidad", "IBB", "BMS", "O&M", "ALEPO – BSS", "ALEPO – OSS", "ALEPO – Reporter", "ALEPO – Grafana", "Centreon TX", "Rankings regionales", "Portal de regiones",
    ]
    content = response.content.decode()
    assert "noc_operator" in content or "Demo NOC Operator" in content


def test_dashboard_counts_and_locked(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_viewer").get(DASHBOARD)
    cards = {card.module.slug: card for card in response.context["shell"].cards}
    assert cards["reportes"].count == 10
    assert cards["reportes"].locked_count == 2  # Reporter e Indisponibilidad piden Operator
    assert cards["bms"].locked_count == 1
    assert "soc" not in cards  # la web de SOC solo la ve el team SOC
    assert cards["reportes"].envs == ["prod"]


def test_dashboard_team_without_webs_sees_public_only(act_as) -> None:  # noqa: ANN001
    response = act_as("tsc_manager").get(DASHBOARD)
    # Sin webs propias: solo lo público (webs públicas y módulos aún sin clasificar).
    assert card_names(response) == ["NOC", "Monitoreo", "Reportes y calidad", "O&M", "ALEPO – BSS", "ALEPO – OSS", "ALEPO – Reporter", "ALEPO – Grafana", "Centreon TX", "Rankings regionales", "Portal de regiones"]


def test_dashboard_admin_sees_everything(act_as) -> None:  # noqa: ANN001
    response = act_as("tsc_admin").get(DASHBOARD)
    assert len(card_names(response)) == Module.objects.count() == 15
    assert sum(card.count for card in response.context["shell"].cards) == 68


def test_dashboard_search_data_is_normalized(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_viewer").get(DASHBOARD)
    data = {row["id"]: row for row in response.context["cards_data"]}
    monitoreo = data[Module.objects.get(slug="monitoreo").pk]
    assert "topologia" in monitoreo["search"]  # sin tilde y en minúsculas
    assert "snmp monitoring" in monitoreo["search"]


def test_category_filter_appears_only_with_categories(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    Module.objects.update(category="")
    response = client.get(DASHBOARD)
    assert 'id="filtro-categoria"' not in response.content.decode()
    assert [group["name"] for group in response.context["card_groups"]] == [""]  # un solo grupo, sin título

    Module.objects.filter(slug="monitoreo").update(category="Operación")
    response = client.get(DASHBOARD)
    assert response.context["categories"] == ["Operación"]
    assert 'id="filtro-categoria"' in response.content.decode()


def test_dashboard_groups_cards_by_category(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_admin").get(DASHBOARD)
    groups = {group["name"]: [card.module.slug for card in group["cards"]] for group in response.context["card_groups"]}
    assert groups["ALEPO"] == ["alepo-bss", "alepo-oss", "alepo-reporter", "alepo-grafana"]
    assert groups["Monitoreo"] == ["monitoreo", "centreon"]
    # Todas las tarjetas siguen presentes, una sola vez.
    assert sorted(sum(groups.values(), [])) == sorted(card.module.slug for card in response.context["shell"].cards)
    # Los módulos sin categoría van al final, bajo "Otros".
    Module.objects.filter(slug="cad").update(category="")
    names = [group["name"] for group in act_as("noc_admin").get(DASHBOARD).context["card_groups"]]
    assert names[-1] == "" and "Otros" in act_as("noc_admin").get(DASHBOARD).content.decode()


def test_dashboard_shows_module_icons_that_toggle_their_webs(act_as) -> None:  # noqa: ANN001
    """Inicio: un ícono por módulo; al pulsarlo se despliegan sus webs debajo, sin cambiar de página."""
    response = act_as("noc_viewer").get(DASHBOARD)
    content = response.content.decode()
    for card in response.context["shell"].cards:
        pk = card.module.pk
        assert f'@click="toggle({pk})"' in content
        assert f'aria-controls="modulo-{pk}-webs"' in content
        assert f'id="modulo-{pk}-webs"' in content
        assert f'x-show="isOpen({pk})"' in content
    assert 'aria-expanded="false"' in content


def test_dashboard_panel_lists_webs_with_open_and_lock(act_as) -> None:  # noqa: ANN001
    content = act_as("noc_viewer").get(DASHBOARD).content.decode()
    allowed = Endpoint.objects.get(name="SNMP Monitoring")
    locked = Endpoint.objects.get(name="BMS – Alertas")  # pide Operator
    assert reverse("portal:go", args=[allowed.pk]) in content
    assert reverse("portal:go", args=[locked.pk]) not in content
    assert "BMS – Alertas" in content and "Bloqueado" in content
    assert module_url("bms") in content  # enlace a la página del módulo


def test_dashboard_panel_for_coming_soon_module(act_as) -> None:  # noqa: ANN001
    Endpoint.objects.filter(module__slug="ibb").update(is_active=False)
    response = act_as("noc_viewer").get(DASHBOARD)
    cards = {card.module.slug: card for card in response.context["shell"].cards}
    assert cards["ibb"].coming_soon
    assert "Este módulo todavía no tiene webs registradas." in response.content.decode()


# --- Ver otra área ----------------------------------------------------------


def test_browse_other_area_shows_banner_and_its_webs(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    assert "Estás viendo" not in client.get(DASHBOARD).content.decode()

    assert browse(client, "TI").status_code == 302
    response = client.get(DASHBOARD)
    content = response.content.decode()
    assert "Estás viendo: <strong>TI</strong>" in content
    assert "Mi área" in content
    assert card_names(response) == ["NOC", "Monitoreo", "Reportes y calidad", "CAD", "O&M", "ALEPO – BSS", "ALEPO – OSS", "ALEPO – Reporter", "ALEPO – Grafana", "Centreon TX", "Rankings regionales", "Portal de regiones"]

    browse(client, None)  # botón "Mi área"
    response = client.get(DASHBOARD)
    assert "Estás viendo" not in response.content.decode()
    assert "CAD" not in card_names(response)


def test_browse_disabled_by_setting(act_as, settings) -> None:  # noqa: ANN001
    settings.PORTAL_ALLOW_CROSS_TEAM_BROWSING = False
    client = act_as("noc_operator")
    browse(client, "TI")
    response = client.get(DASHBOARD)
    content = response.content.decode()
    assert "Estás viendo" not in content
    assert 'id="selector-area"' not in content
    assert "CAD" not in card_names(response)


def test_browsing_own_team_is_ignored(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    browse(client, "NOC")
    assert "Estás viendo" not in client.get(DASHBOARD).content.decode()


def test_set_area_requires_post(act_as) -> None:  # noqa: ANN001
    assert act_as("noc_operator").get(reverse("portal:set_area")).status_code == 405


# --- Vista de módulo ----------------------------------------------------------


def test_module_detail_lists_endpoints(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_operator").get(module_url("monitoreo"))
    assert response.status_code == 200
    assert [item.endpoint.name for item in response.context["items"]] == [
        "IBB Monitoring",
        "SNMP Monitoring",
        "Topología",
        "Omnivista",
        "VM Health Dashboard",
        "Monitoreo regional",
    ]
    content = response.content.decode()
    assert "192.168.20.46" in content
    snmp = Endpoint.objects.get(name="SNMP Monitoring")
    assert reverse("portal:go", args=[snmp.pk]) in content
    assert 'target="_blank"' in content and "noopener" in content
    # El enlace nunca apunta directo a la web: siempre pasa por /go/.
    assert f'href="{snmp.url}"' not in content


def test_module_detail_locked_endpoint_has_reason_and_no_link(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_viewer").get(module_url("bms"))
    content = response.content.decode()
    bms = Endpoint.objects.get(module__slug="bms")
    assert "Bloqueado" in content
    assert "Requiere rol Operator o superior (tu rol: Viewer)." in content
    assert reverse("portal:go", args=[bms.pk]) not in content


def test_module_detail_without_active_webs_is_coming_soon(act_as) -> None:  # noqa: ANN001
    Module.objects.get(slug="soc").endpoints.update(is_active=False)
    response = act_as("soc_manager").get(module_url("soc"))
    assert response.status_code == 200
    assert response.context["coming_soon"] is True
    assert "Próximamente" in response.content.decode()


def test_module_detail_without_webs_for_area(act_as) -> None:  # noqa: ANN001
    response = act_as("tsc_manager").get(module_url("cad"))
    assert response.status_code == 200
    assert response.context["items"] == []
    assert "Sin webs para TSC" in response.content.decode()


def test_module_detail_404(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    assert client.get(module_url("no-existe")).status_code == 404
    Module.objects.filter(slug="bms").update(is_active=False)
    assert client.get(module_url("bms")).status_code == 404


# --- Favoritos --------------------------------------------------------------


def test_favorite_toggle_with_htmx(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    url = reverse("portal:toggle_favorite", args=[endpoint.pk])

    response = client.post(url, HTTP_HX_REQUEST="true")
    assert response.status_code == 200
    assert 'aria-pressed="true"' in response.content.decode()
    assert Favorite.objects.filter(user__username="noc_operator", endpoint=endpoint).exists()

    dashboard = client.get(DASHBOARD)
    assert [item.endpoint.name for item in dashboard.context["favorites"]] == ["SNMP Monitoring"]

    response = client.post(url, HTTP_HX_REQUEST="true")
    assert 'aria-pressed="false"' in response.content.decode()
    assert not Favorite.objects.exists()


def test_favorite_toggle_without_js_redirects(act_as) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    response = act_as("noc_operator").post(reverse("portal:toggle_favorite", args=[endpoint.pk]))
    assert response.status_code == 302
    assert response.url == module_url("monitoreo")


def test_cannot_favorite_hidden_endpoint(act_as) -> None:  # noqa: ANN001
    cad = Endpoint.objects.get(module__slug="cad")
    response = act_as("noc_operator").post(reverse("portal:toggle_favorite", args=[cad.pk]))
    assert response.status_code == 404
    assert not Favorite.objects.exists()


def test_favorites_are_per_user(act_as, client) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    Favorite.objects.create(user=User.objects.get(username="osc_viewer"), endpoint=endpoint)
    assert act_as("noc_operator").get(DASHBOARD).context["favorites"] == []


def test_favorite_of_hidden_endpoint_is_not_shown(act_as) -> None:  # noqa: ANN001
    user = User.objects.get(username="noc_operator")
    Favorite.objects.create(user=user, endpoint=Endpoint.objects.get(module__slug="cad"))
    assert act_as("noc_operator").get(DASHBOARD).context["favorites"] == []


# --- /go/ (validación; la auditoría se prueba en la Fase 5) ---------------------


def test_go_redirects_when_allowed(act_as) -> None:  # noqa: ANN001
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    response = act_as("noc_viewer").get(reverse("portal:go", args=[endpoint.pk]))
    assert response.status_code == 302
    assert response.url == "http://192.168.20.46:8001/"


def test_go_denies_locked_and_hidden(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    bms = Endpoint.objects.get(module__slug="bms")  # pide Operator
    cad = Endpoint.objects.get(module__slug="cad")  # otra área
    assert client.get(reverse("portal:go", args=[bms.pk])).status_code == 403
    assert client.get(reverse("portal:go", args=[cad.pk])).status_code == 403


def test_go_allows_endpoint_of_browsed_area(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    cad = Endpoint.objects.get(module__slug="cad")
    browse(client, "TI")
    response = client.get(reverse("portal:go", args=[cad.pk]))
    assert response.status_code == 302
    assert response.url == cad.url


def test_go_404_for_missing_or_inactive(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_admin")
    assert client.get(reverse("portal:go", args=[999999])).status_code == 404
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    Endpoint.objects.filter(pk=endpoint.pk).update(is_active=False)
    assert client.get(reverse("portal:go", args=[endpoint.pk])).status_code == 404


# --- Simulador y capa de autenticación ----------------------------------------


def test_simulator_is_404_without_debug(client, settings) -> None:  # noqa: ANN001
    settings.DEBUG = False
    user = User.objects.get(username="noc_admin")
    assert client.get(reverse("accounts:simulate")).status_code == 404
    assert client.post(reverse("accounts:simulate"), {"user_id": user.pk}).status_code == 404
    assert client.post(reverse("accounts:simulate_stop")).status_code == 404
    assert SESSION_KEY not in client.session


def test_portal_is_403_without_debug_even_with_stale_session(client, settings) -> None:  # noqa: ANN001
    """Una sesión con usuario simulado guardado no sirve de nada con DEBUG=False."""
    settings.DEBUG = True
    client.post(reverse("accounts:simulate"), {"user_id": User.objects.get(username="noc_admin").pk})
    assert client.get(DASHBOARD).status_code == 200

    settings.DEBUG = False
    response = client.get(DASHBOARD)
    assert response.status_code == 403
    assert "Autenticación no disponible" in response.content.decode()
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    assert client.get(reverse("portal:go", args=[endpoint.pk])).status_code == 403
    assert client.get(module_url("monitoreo")).status_code == 403


def test_debug_without_user_redirects_to_simulator(client, settings) -> None:  # noqa: ANN001
    settings.DEBUG = True
    response = client.get(DASHBOARD)
    assert response.status_code == 302
    assert response.url == reverse("accounts:simulate")


def test_debug_without_user_uses_default_simulated_user(client, settings) -> None:  # noqa: ANN001
    settings.DEBUG = True
    settings.PORTAL_SIMULATED_DEFAULT_USER = "om_admin"
    response = client.get(DASHBOARD)
    assert response.status_code == 200
    assert response.context["portal_user"].username == "om_admin"

    # Elegir otro usuario en el selector sigue funcionando y tiene prioridad.
    client.post(reverse("accounts:simulate"), {"user_id": User.objects.get(username="noc_viewer").pk})
    assert client.get(DASHBOARD).context["portal_user"].username == "noc_viewer"


def test_default_simulated_user_unknown_falls_back_to_selector(client, settings) -> None:  # noqa: ANN001
    settings.DEBUG = True
    settings.PORTAL_SIMULATED_DEFAULT_USER = "no_existe"
    response = client.get(DASHBOARD)
    assert response.status_code == 302 and response.url == reverse("accounts:simulate")


def test_default_simulated_user_ignored_without_debug(client, settings) -> None:  # noqa: ANN001
    settings.DEBUG = False
    settings.PORTAL_SIMULATED_DEFAULT_USER = "om_admin"
    assert client.get(DASHBOARD).status_code == 403


def test_no_simulation_strip_but_switch_user_link(act_as) -> None:  # noqa: ANN001
    content = act_as("om_admin").get(DASHBOARD).content.decode()
    assert "Modo simulación" not in content  # sin la franja naranja
    assert 'id="selector-area"' not in content  # sin selector "Ver otra área"
    assert 'aria-label="Ruta de navegación"' not in content  # el banner va arriba de todo
    assert content.index('aria-label="Cambiar tema"') < content.index('id="contenido"')  # luna y usuario en el menú lateral
    assert f'href="{reverse("accounts:simulate")}"' in content and 'aria-label="Cambiar usuario"' in content


def test_simulator_lists_filters_and_switches_user(client, settings) -> None:  # noqa: ANN001
    settings.DEBUG = True
    url = reverse("accounts:simulate")
    assert client.get(url).context["users"].count() == 29

    noc = Team.objects.get(name="NOC")
    response = client.get(url, {"team": noc.pk, "role": "Manager"})
    assert [u.username for u in response.context["users"]] == ["noc_manager"]

    user = User.objects.get(username="osc_manager")
    response = client.post(url, {"user_id": user.pk})
    assert response.status_code == 302 and response.url == DASHBOARD
    assert client.get(DASHBOARD).context["portal_user"] == user

    client.post(reverse("accounts:simulate_stop"))
    assert client.get(DASHBOARD).status_code == 302


def test_switching_user_resets_browsed_area(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_operator")
    browse(client, "TI")
    client.post(reverse("accounts:simulate"), {"user_id": User.objects.get(username="osc_viewer").pk})
    assert "Estás viendo" not in client.get(DASHBOARD).content.decode()


@pytest.mark.parametrize("status", [Status.PENDING, Status.SUSPENDED, Status.REJECTED])
def test_non_active_user_gets_403(act_as, status: str) -> None:  # noqa: ANN001
    User.objects.filter(username="noc_operator").update(status=status)
    response = act_as("noc_operator").get(DASHBOARD)
    assert response.status_code == 403
    assert "Tu cuenta no está activa" in response.content.decode()


# --- Páginas de error e íconos -------------------------------------------------


def test_custom_404_page(client, settings) -> None:  # noqa: ANN001
    settings.DEBUG = False
    response = client.get("/ruta-que-no-existe/")
    assert response.status_code == 404
    assert "Página no encontrada" in response.content.decode()


def test_custom_403_page_shows_reason(act_as, settings) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    bms = Endpoint.objects.get(module__slug="bms")
    response = client.get(reverse("portal:go", args=[bms.pk]))
    content = response.content.decode()
    assert response.status_code == 403
    assert "Acceso denegado" in content
    assert "Requiere rol Operator" in content


def test_icon_resolution() -> None:
    assert resolve_icon("radar") == "radar"
    assert resolve_icon("file-chart") == "file-chart-column"  # alias del catálogo
    assert resolve_icon("no-existe-este-icono") == "box"
    assert resolve_icon('"><script>') == "box"
    assert resolve_icon("") == "box"
    # Todos los íconos del catálogo existen en el sprite local.
    for module in Module.objects.all():
        assert resolve_icon(module.icon) != "box", module.icon
