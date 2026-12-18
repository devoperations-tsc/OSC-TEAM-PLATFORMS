"""Reorganiza IBB y los Speedtest (pedido del 18/12/2026).

· Speedtest-Internet: módulo nuevo en Reportes con los reportes Speedtest del IBB (antes «BW – …»).
· Speedtest-Intranet: en Reportes, reúne Portal de regiones y Rankings regionales. El área
  Regional queda sin módulos y desaparece del menú. No cambia ninguna dirección.
· «IBB Incidencias» vuelve a llamarse IBB e IBBS pasa a «IBBS Dashboard y Alertas».
"""
from django.db import migrations

REGIONS = ("Ancash", "Arequipa", "La Libertad", "San Martín")


def speedtest_internet(Module, reportes) -> None:  # noqa: ANN001, N803
    webs = {region: reportes.endpoints.filter(name=f"Speedtest IBB – {region}").first() for region in REGIONS}
    if not any(webs.values()):
        return
    module, _ = Module.objects.get_or_create(
        slug="speedtest-internet",
        defaults={"name": "Speedtest-Internet", "icon": "wifi", "category": "Reportes", "order": reportes.order + 1},
    )
    for region, endpoint in webs.items():
        if endpoint is not None:
            endpoint.module = module
            endpoint.name = f"Speedtest-Internet – {region}"
            endpoint.save(update_fields=["module", "name"])


def speedtest_intranet(Module, reportes) -> None:  # noqa: ANN001, N803
    sources = list(Module.objects.filter(slug__in=("portal-regional", "rankings")).order_by("-order"))
    if not sources:
        return
    module, _ = Module.objects.get_or_create(
        slug="speedtest-intranet",
        defaults={"name": "Speedtest-Intranet", "icon": "network", "category": "Reportes", "order": reportes.order + 2},
    )
    # Primero Portal de regiones y después Rankings.
    sources.sort(key=lambda source: source.slug != "portal-regional")
    for position, source in enumerate(sources):
        for endpoint in source.endpoints.all():
            endpoint.module = module
            endpoint.order += position * 1000
            endpoint.save(update_fields=["module", "order"])
        source.is_active = False
        source.save(update_fields=["is_active"])


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    Module = apps.get_model("portal", "Module")
    Endpoint = apps.get_model("portal", "Endpoint")
    reportes = Module.objects.filter(slug="reportes").first()
    if reportes is not None:
        speedtest_internet(Module, reportes)
        speedtest_intranet(Module, reportes)
    Module.objects.filter(slug="ibb", name="IBB Incidencias").update(name="IBB")
    Endpoint.objects.filter(module__slug="ibb", name="IBBS").update(name="IBBS Dashboard y Alertas")


class Migration(migrations.Migration):
    dependencies = [("portal", "0014_portal_corrections")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
