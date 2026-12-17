"""Desactiva tres webs que ya no corresponden al portal.

Se desactivan en lugar de borrarlas: el registro de accesos y los favoritos se
conservan, y un administrador puede reactivarlas desde el admin si hiciera falta.
"""
from django.db import migrations

OBSOLETE = (
    ("reportes", "Dashboard de reportes"),
    ("reportes", "Indicadores por región"),
    ("om", "Sistema de análisis"),
)


def _queryset(apps):  # noqa: ANN001, ANN202
    Endpoint = apps.get_model("portal", "Endpoint")
    query = Endpoint.objects.none()
    for module_slug, name in OBSOLETE:
        query = query | Endpoint.objects.filter(module__slug=module_slug, name=name)
    return query


def deactivate(apps, schema_editor) -> None:  # noqa: ANN001
    _queryset(apps).update(is_active=False)


def reactivate(apps, schema_editor) -> None:  # noqa: ANN001
    _queryset(apps).update(is_active=True)


class Migration(migrations.Migration):
    dependencies = [
        ("portal", "0005_endpoint_featured_notice"),
    ]

    operations = [
        migrations.RunPython(deactivate, reactivate),
    ]
