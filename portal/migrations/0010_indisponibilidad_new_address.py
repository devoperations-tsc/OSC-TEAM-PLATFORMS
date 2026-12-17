"""Indisponibilidad se mudó a 10.171.5.23:5001."""
from django.db import migrations


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    apps.get_model("portal", "Endpoint").objects.filter(
        module__slug="reportes", name="Indisponibilidad"
    ).update(url="http://10.171.5.23:5001", vm_host="10.171.5.23")


def backwards(apps, schema_editor) -> None:  # noqa: ANN001
    apps.get_model("portal", "Endpoint").objects.filter(
        module__slug="reportes", name="Indisponibilidad"
    ).update(url="http://192.168.20.47:5000", vm_host="192.168.20.47")


class Migration(migrations.Migration):
    dependencies = [("portal", "0009_remove_more_obsolete_webs")]
    operations = [migrations.RunPython(forwards, backwards)]
