"""Nombres «Dashboard», descripciones cortas, Penalty/Outage a Reportes y Monitoreo Nokia Data."""
from django.db import migrations

# (módulo, nombre actual) -> (nombre nuevo o None, descripción o None)
RENAMES = {
    ("noc", "NOC"): "NOC Dashboard",
    ("soc", "SOC"): "SOC Dashboard",
    ("reportes", "Indisponibilidad"): "Indisponibilidad Dashboard",
    ("monitoreo", "Monitoreo regional"): "Monitoreo Nokia Data",
}
REGIONS = ("Ancash", "Arequipa", "La Libertad", "San Martín", "Lima")
DESCRIPTIONS = {
    "NOC Dashboard": "Panel de operación del NOC",
    "SOC Dashboard": "Panel de operación del SOC",
    "IBB Monitoring": "Sistema de monitoreo de IBB, CAD y Plaza",
    "SNMP Monitoring": "Monitoreo de equipos por SNMP",
    "Topología": "Diagrama topológico de la red",
    "VM Health Dashboard": "Estado de las máquinas virtuales",
    "Monitoreo Nokia Data": "Verificación de reportes de calidad",
    "Reporter": "Generador de reportes de O&M",
    "Indisponibilidad Dashboard": "Seguimiento de la indisponibilidad del servicio",
    "YOFC Report System": "Sistema de reportes de YOFC",
    "IBBS": "Plataforma del sistema IBB",
    "BMS – Alertas": "Confirmación de alertas del BMS",
    "CAD Dashboard": "Panel del sistema CAD",
    "Penalty System": "Cálculo de penalidades por región y mes",
    "Outage Portal": "Registro y consulta de cortes de servicio",
}
PREFIX_DESCRIPTIONS = {
    "BW – Reporte de calidad Speedtest IBB": "Reporte de calidad de velocidad (Speedtest) del IBB",
    "BSS –": "Gestión comercial ALEPO (BSS)",
    "OSS –": "Gestión de red ALEPO (OSS)",
    "Reporter –": "Reportes de ALEPO",
    "Grafana –": "Métricas de ALEPO en Grafana",
    "Centreon TX –": "Monitoreo de la red de transporte en Centreon",
    "Rankings regionales –": "Ranking de indicadores de la región",
    "Portal de regiones –": "Portal web de la región",
}
MOVE_TO_REPORTES = ("Penalty System", "Outage Portal")


def description_for(name: str) -> str:
    if name in DESCRIPTIONS:
        return DESCRIPTIONS[name]
    for prefix, text in PREFIX_DESCRIPTIONS.items():
        if name.startswith(prefix):
            return text
    return ""


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    Module = apps.get_model("portal", "Module")
    Endpoint = apps.get_model("portal", "Endpoint")
    for (slug, old), new in RENAMES.items():
        Endpoint.objects.filter(module__slug=slug, name=old).update(name=new)
    reportes = Module.objects.filter(slug="reportes").first()
    if reportes is not None:
        last = max(reportes.endpoints.values_list("order", flat=True), default=0)
        for i, name in enumerate(MOVE_TO_REPORTES, start=1):
            Endpoint.objects.filter(module__slug="om", name=name).update(module=reportes, order=last + i * 10)
        # O&M queda sin webs activas: se oculta del menú.
        Module.objects.filter(slug="om").exclude(endpoints__is_active=True).update(is_active=False)
    for endpoint in Endpoint.objects.all():
        text = description_for(endpoint.name)
        if text and (not endpoint.description or endpoint.name == "Penalty System"):
            endpoint.description = text
            endpoint.save(update_fields=["description"])


def backwards(apps, schema_editor) -> None:  # noqa: ANN001
    Module = apps.get_model("portal", "Module")
    Endpoint = apps.get_model("portal", "Endpoint")
    for (slug, old), new in RENAMES.items():
        Endpoint.objects.filter(module__slug=slug, name=new).update(name=old)
    om = Module.objects.filter(slug="om").first()
    if om is not None:
        om.is_active = True
        om.save(update_fields=["is_active"])
        Endpoint.objects.filter(module__slug="reportes", name__in=MOVE_TO_REPORTES).update(module=om)


class Migration(migrations.Migration):
    dependencies = [("portal", "0010_indisponibilidad_new_address")]
    operations = [migrations.RunPython(forwards, backwards)]
