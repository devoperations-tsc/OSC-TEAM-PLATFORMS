"""Descripción de IBBS Dashboard indicada por el área."""
from django.db import migrations

DESCRIPTION = "Sistema de registro, monitoreo y seguimiento de incidencias"


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    apps.get_model("portal", "Endpoint").objects.filter(module__slug="ibb", name="IBBS Dashboard").update(
        description=DESCRIPTION
    )


class Migration(migrations.Migration):
    dependencies = [("portal", "0020_reviewed_descriptions")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
