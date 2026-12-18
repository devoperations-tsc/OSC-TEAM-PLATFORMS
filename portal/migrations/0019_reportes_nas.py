"""«Outage Portal» pasa a «Reportes NAS»: es lo que abre su dirección, que no cambia."""
from django.db import migrations

OLD = {"name": "Outage Portal", "description": "Registro y consulta de cortes de servicio"}
NEW = {"name": "Reportes NAS", "description": "Seguimiento de entrega de reportes por región y mes"}


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    apps.get_model("portal", "Endpoint").objects.filter(module__slug="reportes", name=OLD["name"]).update(**NEW)


def backwards(apps, schema_editor) -> None:  # noqa: ANN001
    apps.get_model("portal", "Endpoint").objects.filter(module__slug="reportes", name=NEW["name"]).update(**OLD)


class Migration(migrations.Migration):
    dependencies = [("portal", "0018_payments_report_control_descriptions")]
    operations = [migrations.RunPython(forwards, backwards)]
