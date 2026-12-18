"""Correcciones pedidas el 18/12/2026.

· Los cuatro módulos de ALEPO se unen en uno (BSS / OSS / Reporter / Grafana son pestañas).
· Los reportes Speedtest del IBB siguen la convención «Familia – Región» y comparten fila.
· Queda un solo Report Generator (antes también «Reporter»).
· NMS Platform y SOC Analytics salen del portal: no existen.
· IBBS e IBB Monitoring se diferencian por nombre.

Respeta lo que se haya ajustado en el admin: solo cambia textos que siguen como se cargaron.
No genera notificaciones: son correcciones del catálogo, no altas ni bajas de sistemas.
"""
from django.db import migrations

ALEPO_PARTS = ("alepo-bss", "alepo-oss", "alepo-reporter", "alepo-grafana")
SPEEDTEST = {"AN": "Ancash", "AR": "Arequipa", "LL": "La Libertad", "SM": "San Martín"}
NOT_REAL = ("NMS Platform", "SOC Analytics")
# (módulo, web) -> (descripción cargada antes, descripción nueva)
DESCRIPTIONS = {
    ("ibb", "IBBS"): ("Plataforma del sistema IBB", "Gestión de incidencias de las IBB"),
    ("monitoreo", "VM Health Dashboard"): (
        "Estado de las máquinas virtuales", "Estado de las máquinas virtuales de ALEPO e internas",
    ),
    ("reportes", "Dashboard de indisponibilidad"): (
        "Seguimiento de la indisponibilidad del servicio",
        "Disponibilidad de los nodos de acceso y transporte, por región",
    ),
}


def merge_alepo(Module) -> None:  # noqa: ANN001, N803
    parts = list(Module.objects.filter(slug__in=ALEPO_PARTS).order_by("order"))
    if not parts:
        return
    first = parts[0]
    alepo, _ = Module.objects.get_or_create(
        slug="alepo",
        defaults={"name": "ALEPO", "icon": first.icon, "category": first.category, "order": first.order},
    )
    for position, part in enumerate(parts):
        for endpoint in part.endpoints.all():
            endpoint.module = alepo
            endpoint.order += position * 1000
            endpoint.save(update_fields=["module", "order"])
        part.is_active = False
        part.save(update_fields=["is_active"])


def single_report_generator(apps) -> None:  # noqa: ANN001
    Endpoint = apps.get_model("portal", "Endpoint")
    in_reportes = Endpoint.objects.filter(module__slug="reportes")
    reporter = in_reportes.filter(name="Reporter").first()
    generator = in_reportes.filter(name="Report Generator").first()
    if generator is not None and not generator.description:
        generator.description = "Generador de reportes de O&M"
        generator.save(update_fields=["description"])
    if reporter is None:
        return
    if generator is None:
        reporter.name = "Report Generator"
        reporter.save(update_fields=["name"])
        return
    # Ya existe uno creado desde el admin: se queda ese, con los favoritos del duplicado.
    Favorite = apps.get_model("portal", "Favorite")
    for favorite in Favorite.objects.filter(endpoint=reporter):
        Favorite.objects.get_or_create(user_id=favorite.user_id, endpoint=generator)
    reporter.is_active = False
    reporter.save(update_fields=["is_active"])


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    Module = apps.get_model("portal", "Module")
    Endpoint = apps.get_model("portal", "Endpoint")
    merge_alepo(Module)
    single_report_generator(apps)
    for code, region in SPEEDTEST.items():
        Endpoint.objects.filter(
            module__slug="reportes", name=f"BW – Reporte de calidad Speedtest IBB {code} v2"
        ).update(name=f"Speedtest IBB – {region}")
    Endpoint.objects.filter(module__slug="noc", name__in=NOT_REAL).update(is_active=False, notice="", notice_text="")
    Module.objects.filter(slug="ibb", name="IBB").update(name="IBB Incidencias")
    for (slug, name), (old, new) in DESCRIPTIONS.items():
        Endpoint.objects.filter(module__slug=slug, name=name, description=old).update(description=new)


class Migration(migrations.Migration):
    dependencies = [("portal", "0013_description_fixes")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
