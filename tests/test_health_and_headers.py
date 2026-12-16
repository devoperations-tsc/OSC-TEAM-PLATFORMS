"""Fase 6: health check opcional y cabeceras de seguridad."""
from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.core.cache import cache
from django.urls import reverse

from portal.models import Endpoint
from portal.services import health


class _Handler(BaseHTTPRequestHandler):
    hits = 0

    def do_GET(self) -> None:  # noqa: N802
        type(self).hits += 1
        code = {"/ok": 200, "/login": 401, "/missing": 404, "/boom": 500, "/moved": 302}.get(
            self.path, 200
        )
        self.send_response(code)
        if code == 302:
            self.send_header("Location", "/boom")  # si se siguiera, daría 500
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def web() -> Iterator[str]:
    """Servidor HTTP local que hace de 'web de destino'."""
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    _Handler.hits = 0
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def clean_cache() -> Iterator[None]:
    cache.clear()
    yield
    cache.clear()


# --- Sonda ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "up", "detail"),
    [
        ("/ok", True, "HTTP 200"),
        ("/login", True, "HTTP 401"),  # pide login: la web está viva
        ("/missing", True, "HTTP 404"),
        ("/moved", True, "HTTP 302"),  # no se sigue la redirección
        ("/boom", False, "HTTP 500"),
    ],
)
def test_probe_status_codes(web: str, path: str, up: bool, detail: str) -> None:
    assert health._probe(web + path) == (up, detail)


def test_probe_connection_refused(web: str) -> None:
    port = int(web.rsplit(":", 1)[1])
    # Puerto 1: nadie escucha.
    up, detail = health._probe(f"http://127.0.0.1:{1 if port != 1 else 2}/")
    assert up is False
    assert detail in {"Sin conexión", "Sin respuesta (tiempo agotado)"}


@pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///etc/passwd", "ftp://10.0.0.1/"])
def test_probe_rejects_non_http_urls(url: str) -> None:
    assert health._probe(url) == (False, "URL no válida")


# --- Caché ------------------------------------------------------------------


@pytest.mark.usefixtures("seeded")
def test_result_is_cached(web: str) -> None:
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    endpoint.url = web + "/ok"
    first = health.check_endpoint(endpoint)
    second = health.check_endpoint(endpoint)
    assert first.up and second == first
    assert _Handler.hits == 1  # la segunda vez no se consulta la web

    health.check_endpoint(endpoint, force=True)
    assert _Handler.hits == 2

    endpoint.url = web + "/boom"  # si cambia la URL, la caché anterior no aplica
    assert health.check_endpoint(endpoint).up is False


# --- Vista ------------------------------------------------------------------


@pytest.mark.usefixtures("seeded")
def test_health_view_disabled_by_default(act_as) -> None:  # noqa: ANN001
    client = act_as("noc_viewer")
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    assert client.get(reverse("portal:endpoint_health", args=[endpoint.pk])).status_code == 404
    content = client.get(reverse("portal:module_detail", args=["monitoreo"])).content.decode()
    assert "Comprobando" not in content
    assert "/health/" not in content


@pytest.mark.usefixtures("seeded")
def test_health_view_enabled(act_as, settings, web: str) -> None:  # noqa: ANN001
    settings.PORTAL_HEALTHCHECK_ENABLED = True
    client = act_as("noc_viewer")
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    url = reverse("portal:endpoint_health", args=[endpoint.pk])

    content = client.get(reverse("portal:module_detail", args=["monitoreo"])).content.decode()
    assert url in content and "Comprobando" in content

    Endpoint.objects.filter(pk=endpoint.pk).update(url=web + "/ok")
    response = client.get(url)
    assert response.status_code == 200
    assert "En línea" in response.content.decode()

    cache.clear()
    Endpoint.objects.filter(pk=endpoint.pk).update(url=web + "/boom")
    assert "Sin respuesta" in client.get(url).content.decode()


@pytest.mark.usefixtures("seeded")
def test_health_view_hides_other_areas_and_requires_user(act_as, client, settings) -> None:  # noqa: ANN001
    settings.PORTAL_HEALTHCHECK_ENABLED = True
    cad = Endpoint.objects.get(module__slug="cad")
    url = reverse("portal:endpoint_health", args=[cad.pk])
    assert act_as("noc_viewer").get(url).status_code == 404  # CAD no es del área NOC
    settings.DEBUG = False
    assert client.get(url).status_code == 403  # sin usuario


# --- Cabeceras de seguridad ---------------------------------------------------


@pytest.mark.usefixtures("seeded")
def test_security_headers(act_as) -> None:  # noqa: ANN001
    response = act_as("noc_viewer").get(reverse("portal:dashboard"))
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert "form-action 'self'" in csp
    assert "http://" not in csp and "https://" not in csp  # nada externo permitido
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "same-origin"
    assert "geolocation=()" in response.headers["Permissions-Policy"]


@pytest.mark.usefixtures("seeded")
def test_csp_can_be_disabled(act_as, settings) -> None:  # noqa: ANN001
    settings.PORTAL_CSP_ENABLED = False
    response = act_as("noc_viewer").get(reverse("portal:dashboard"))
    assert "Content-Security-Policy" not in response.headers


@pytest.mark.usefixtures("seeded")
def test_pages_have_no_inline_scripts_or_external_assets(act_as) -> None:  # noqa: ANN001
    """La CSP solo funciona si las páginas no dependen de scripts en línea ni de CDN."""
    client = act_as("noc_viewer")
    for path in (reverse("portal:dashboard"), reverse("portal:module_detail", args=["reportes"])):
        content = client.get(path).content.decode()
        assert "<script>" not in content
        assert "onclick=" not in content and "onchange=" not in content
        assert "cdn." not in content and "unpkg" not in content
        assert 'src="http' not in content


@pytest.mark.usefixtures("seeded")
def test_csrf_is_enforced(settings) -> None:  # noqa: ANN001
    from django.test import Client

    from accounts.auth.simulated import SESSION_KEY
    from accounts.models import User

    settings.DEBUG = True
    client = Client(enforce_csrf_checks=True)
    session = client.session
    session[SESSION_KEY] = User.objects.get(username="noc_viewer").pk
    session.save()
    assert client.post(reverse("portal:set_area"), {"team": ""}).status_code == 403
    endpoint = Endpoint.objects.get(name="SNMP Monitoring")
    assert client.post(reverse("portal:toggle_favorite", args=[endpoint.pk])).status_code == 403
