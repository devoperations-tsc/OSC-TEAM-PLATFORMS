"""Correcciones de descripciones pedidas el 17/12/2026."""
from django.db import migrations

# Prefijo del nombre de la web -> (descripción anterior, descripción nueva)
FIXES = {
    "SNMP Monitoring": ("Monitoreo de equipos por SNMP", "Monitoreo de equipos (Rectificadores, Generadores, AA) por SNMP"),
    "BW – Reporte de calidad Speedtest IBB": ("Reporte de calidad de velocidad (Speedtest) del IBB", "Reporte de calidad Speedtest-Internet del IBB"),
    "BMS – Alertas": ("Confirmación de alertas del BMS", "Battery Management system"),
    "Centreon TX –": ("Monitoreo de la red de transporte en Centreon", "Monitoreo de la red de transporte en Centreon AX"),
    "Portal de regiones –": ("Portal web de la región", "Reporte de calidad Speedtest-Intranet del IBB"),
}


def _apply(apps, index_from: int, index_to: int) -> None:  # noqa: ANN001
    Endpoint = apps.get_model("portal", "Endpoint")
    for prefix, texts in FIXES.items():
        Endpoint.objects.filter(name__startswith=prefix).update(description=texts[index_to])


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    _apply(apps, 0, 1)


def backwards(apps, schema_editor) -> None:  # noqa: ANN001
    _apply(apps, 1, 0)


class Migration(migrations.Migration):
    dependencies = [("portal", "0012_dashboard_de_indisponibilidad")]
    operations = [migrations.RunPython(forwards, backwards)]
