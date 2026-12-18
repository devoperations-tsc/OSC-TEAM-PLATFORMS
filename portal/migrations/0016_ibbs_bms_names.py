"""IBBS pasa a «IBBS Dashboard» y BMS – Alertas a «BMS Dashboard y Alertas»."""
from django.db import migrations

NAMES = (
    ("ibb", "IBBS Dashboard y Alertas", "IBBS Dashboard"),
    ("bms", "BMS – Alertas", "BMS Dashboard y Alertas"),
)


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    for slug, old, new in NAMES:
        apps.get_model("portal", "Endpoint").objects.filter(module__slug=slug, name=old).update(name=new)


def backwards(apps, schema_editor) -> None:  # noqa: ANN001
    for slug, old, new in NAMES:
        apps.get_model("portal", "Endpoint").objects.filter(module__slug=slug, name=new).update(name=old)


class Migration(migrations.Migration):
    dependencies = [("portal", "0015_speedtest_modules")]
    operations = [migrations.RunPython(forwards, backwards)]
