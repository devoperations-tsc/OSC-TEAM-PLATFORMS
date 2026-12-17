"""Retira tres webs que ya no corresponden al portal (pedido del 17/12/2026).

Se desactivan en lugar de borrarlas: el registro de accesos y los favoritos se
conservan. Quedan en el historial de notificaciones como «Retirada».
"""
from django.db import migrations
from django.utils import timezone

OBSOLETE = (
    ("om", "Aplicativos Tracker"),
    ("monitoreo", "Omnivista"),
    ("reportes", "Tráfico región"),
)


def retire(apps, schema_editor) -> None:  # noqa: ANN001
    Endpoint = apps.get_model("portal", "Endpoint")
    Event = apps.get_model("portal", "NotificationEvent")
    now = timezone.now()
    for module_slug, name in OBSOLETE:
        for endpoint in Endpoint.objects.filter(module__slug=module_slug, name=name, is_active=True).select_related("module"):
            endpoint.is_active = False
            endpoint.deactivated_at = now
            endpoint.save(update_fields=["is_active", "deactivated_at"])
            Event.objects.create(
                endpoint=endpoint, endpoint_name=endpoint.name, module_name=endpoint.module.name,
                kind="removed", created_at=now,
            )


def restore(apps, schema_editor) -> None:  # noqa: ANN001
    Endpoint = apps.get_model("portal", "Endpoint")
    for module_slug, name in OBSOLETE:
        Endpoint.objects.filter(module__slug=module_slug, name=name).update(is_active=True, deactivated_at=None)


class Migration(migrations.Migration):
    dependencies = [
        ("portal", "0008_notification_history"),
    ]

    operations = [
        migrations.RunPython(retire, restore),
    ]
