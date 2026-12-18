"""Descripciones revisadas por el área (18/12/2026)."""
from django.db import migrations

# (módulo, comienzo del nombre, descripción)
DESCRIPTIONS = (
    ("noc", "NOC Dashboard", "Panel de operación y gestión de tickets del NOC"),
    ("soc", "SOC Dashboard", "Panel de operación y gestión de videovigilancia del SOC"),
    ("cad", "CAD Dashboard", "Panel de gestión de CAD y CAU"),
    ("reportes", "YOFC Report System", "Web para consolidar en Excel"),
    ("reportes", "Report Generator", "Generador de documentos del área de reportes"),
    ("centreon", "Centreon TX", "Monitoreo de la red de transporte"),
    ("bms", "BMS Dashboard y Alertas", "Monitoreo de baterías y alertas"),
)


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    endpoints = apps.get_model("portal", "Endpoint").objects
    for slug, name, description in DESCRIPTIONS:
        endpoints.filter(module__slug=slug, name__startswith=name).update(description=description)


class Migration(migrations.Migration):
    dependencies = [("portal", "0019_reportes_nas")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
