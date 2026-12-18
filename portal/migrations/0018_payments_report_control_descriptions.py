"""Descripciones de Payments y Report Control.

Se agregaron desde el admin del servidor (no están en el catálogo): donde no existan,
no hace nada. Solo completa descripciones vacías.
"""
from django.db import migrations
from django.db.models import Q

PAYMENTS = "Monitoreo de pagos de Servicios"
REPORT_CONTROL = "Seguimiento de cumplimiento de reportes"


def forwards(apps, schema_editor) -> None:  # noqa: ANN001
    empty = apps.get_model("portal", "Endpoint").objects.filter(description="")
    # Payments es un módulo; la descripción va en su web, como en los demás módulos.
    empty.filter(Q(module__name__iexact="Payments") | Q(name__iexact="Payments")).update(description=PAYMENTS)
    empty.filter(name__iexact="Report Control").update(description=REPORT_CONTROL)


class Migration(migrations.Migration):
    dependencies = [("portal", "0017_rankings_own_module")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
