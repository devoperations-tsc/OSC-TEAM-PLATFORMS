"""Rankings regionales vuelve a ser un módulo propio de Reportes (0015 lo había unido a Speedtest-Intranet)."""
from django.db import migrations


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    Module = apps.get_model("portal", "Module")
    Endpoint = apps.get_model("portal", "Endpoint")
    rankings = Module.objects.filter(slug="rankings").first()
    if rankings is None:
        return
    webs = Endpoint.objects.filter(module__slug="speedtest-intranet", name__startswith="Rankings regionales – ")
    for position, endpoint in enumerate(webs.order_by("order"), start=1):
        endpoint.module = rankings
        endpoint.order = position * 10
        endpoint.save(update_fields=["module", "order"])
    rankings.is_active = True
    rankings.save(update_fields=["is_active"])


class Migration(migrations.Migration):
    dependencies = [("portal", "0016_ibbs_bms_names")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
