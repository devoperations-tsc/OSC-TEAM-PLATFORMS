"""Fase 2: modelos del portal, validación de URLs y admin."""
from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.urls import reverse

from accounts.models import Team
from accounts.roles import Role, Status
from portal.models import Endpoint, Environment, Module
from portal.validators import is_safe_http_url, validate_http_url


@pytest.mark.parametrize(
    "url",
    [
        "http://192.168.20.46/",
        "http://192.168.20.47:5000",
        "http://192.168.20.47:8080/#/alertas_confirm",
        "http://192.168.20.44:8080/reports_generator/login/?next=/reports_generator/",
        "https://fms.yofc.com.pe:8088/cad/dashboard.html",
    ],
)
def test_valid_urls(url: str) -> None:
    validate_http_url(url)
    assert is_safe_http_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "ftp://192.168.20.46/",
        "//192.168.20.46/",
        "/ruta/relativa",
        "http://",
        "",
    ],
)
def test_invalid_urls(url: str) -> None:
    assert not is_safe_http_url(url)
    with pytest.raises(ValidationError):
        validate_http_url(url)


@pytest.fixture
def module(db) -> Module:  # noqa: ANN001
    return Module.objects.create(slug="monitoreo", name="Monitoreo")


def test_endpoint_defaults(module: Module) -> None:
    endpoint = Endpoint.objects.create(module=module, name="Web", url="http://10.0.0.1/")
    assert endpoint.env == Environment.PROD
    assert endpoint.min_role == Role.VIEWER
    assert endpoint.open_in_new_tab is True
    assert endpoint.is_active is True
    assert endpoint.teams.count() == 0


def test_endpoint_full_clean_rejects_bad_scheme(module: Module) -> None:
    endpoint = Endpoint(module=module, name="Mala", url="javascript:alert(1)")
    with pytest.raises(ValidationError) as excinfo:
        endpoint.full_clean()
    assert "url" in excinfo.value.message_dict


def test_endpoint_name_unique_per_module(module: Module) -> None:
    Endpoint.objects.create(module=module, name="Web", url="http://10.0.0.1/")
    with pytest.raises(IntegrityError):
        Endpoint.objects.create(module=module, name="Web", url="http://10.0.0.2/")


def test_module_can_have_several_endpoints(module: Module) -> None:
    Endpoint.objects.create(module=module, name="A", url="http://10.0.0.1/")
    Endpoint.objects.create(module=module, name="B", url="http://10.0.0.2/")
    assert module.endpoints.count() == 2


@pytest.fixture
def admin_client_portal(client, db):  # noqa: ANN001, ANN201
    user = get_user_model().objects.create_superuser(
        username="root", password="x", role=Role.ADMIN, status=Status.ACTIVE
    )
    client.force_login(user)
    return client


def test_admin_endpoint_filters_and_search(admin_client_portal, module: Module) -> None:  # noqa: ANN001
    noc = Team.objects.create(name="NOC")
    a = Endpoint.objects.create(
        module=module, name="SNMP", url="http://10.0.0.1:8001/", min_role=Role.OPERATOR
    )
    a.teams.add(noc)
    Endpoint.objects.create(module=module, name="Otra", url="http://10.0.0.2/", env=Environment.TEST)

    url = reverse("admin:portal_endpoint_changelist")
    response = admin_client_portal.get(
        url,
        {
            "module__id__exact": module.pk,
            "teams__id__exact": noc.pk,
            "min_role__exact": Role.OPERATOR,
            "env__exact": Environment.PROD,
        },
    )
    assert response.status_code == 200
    assert [e.name for e in response.context["cl"].result_list] == ["SNMP"]

    response = admin_client_portal.get(url, {"q": "10.0.0.2"})
    assert [e.name for e in response.context["cl"].result_list] == ["Otra"]


def test_admin_rejects_non_http_url(admin_client_portal, module: Module) -> None:  # noqa: ANN001
    response = admin_client_portal.post(
        reverse("admin:portal_endpoint_add"),
        {
            "module": module.pk,
            "name": "Mala",
            "url": "javascript:alert(1)",
            "env": Environment.PROD,
            "min_role": Role.VIEWER,
            "order": 0,
        },
    )
    assert response.status_code == 200  # se vuelve a mostrar el formulario con error
    assert "url" in response.context["adminform"].form.errors
    assert not Endpoint.objects.filter(name="Mala").exists()


def test_admin_module_pages_load(admin_client_portal, module: Module) -> None:  # noqa: ANN001
    assert admin_client_portal.get(reverse("admin:portal_module_changelist")).status_code == 200
    assert (
        admin_client_portal.get(reverse("admin:portal_module_change", args=[module.pk])).status_code
        == 200
    )
