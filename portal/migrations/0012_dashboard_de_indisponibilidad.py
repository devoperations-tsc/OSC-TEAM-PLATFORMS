"""«Indisponibilidad Dashboard» pasa a llamarse «Dashboard de indisponibilidad»."""
from django.db import migrations

OLD, NEW = "Indisponibilidad Dashboard", "Dashboard de indisponibilidad"


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    apps.get_model("portal", "Endpoint").objects.filter(module__slug="reportes", name=OLD).update(name=NEW)


def backwards(apps, schema_editor) -> None:  # noqa: ANN001
    apps.get_model("portal", "Endpoint").objects.filter(module__slug="reportes", name=NEW).update(name=OLD)


class Migration(migrations.Migration):
    dependencies = [("portal", "0011_names_descriptions")]
    operations = [migrations.RunPython(forwards, backwards)]
