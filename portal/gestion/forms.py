"""Formulario de usuarios de la sección Administración."""
from __future__ import annotations

from typing import Any

from django import forms
from django.contrib.auth import get_user_model

from accounts.roles import Role, Status
from portal.models import Endpoint

User = get_user_model()

INPUT = (
    "w-full rounded-md border border-ink-300 bg-white px-3 py-2 text-sm "
    "dark:border-ink-700 dark:bg-ink-900"
)


class UserForm(forms.ModelForm):
    """Alta y edición de usuarios.

    No expone is_staff / is_superuser (acceso al admin de Django): eso se concede solo
    desde /admin/. En la Etapa 1 no hay login, así que no se pide contraseña: los usuarios
    nuevos quedan con contraseña inutilizable hasta la Etapa 2.
    """

    class Meta:
        model = User
        fields = ("username", "full_name", "email", "role", "team", "status", "is_active")
        labels = {"is_active": "Cuenta habilitada"}

    def __init__(self, *args: Any, editing_self: bool = False, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.editing_self = editing_self
        for name, field in self.fields.items():
            if name != "is_active":
                field.widget.attrs["class"] = INPUT
        self.fields["team"].empty_label = "— Sin team —"
        if not self.instance.pk:
            self.fields["status"].initial = Status.ACTIVE
            self.fields["is_active"].initial = True

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        if self.editing_self and (
            data.get("role") != Role.ADMIN
            or data.get("status") != Status.ACTIVE
            or not data.get("is_active")
        ):
            raise forms.ValidationError(
                "No puedes quitarte el rol Admin ni suspender tu propia cuenta."
            )
        return data

    def save(self, commit: bool = True) -> Any:
        user = super().save(commit=False)
        if not user.pk:
            user.set_unusable_password()
        if commit:
            user.save()
        return user


class GrantForm(forms.Form):
    """Acceso extra: una web concreta para un usuario."""

    endpoint = forms.ModelChoiceField(Endpoint.objects.none(), label="Web")
    reason = forms.CharField(label="Motivo", max_length=255, required=False)

    def __init__(self, *args: Any, user: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.target = user
        already = user.endpoint_grants.values_list("endpoint_id", flat=True)
        self.fields["endpoint"].queryset = (
            Endpoint.objects.filter(is_active=True, module__is_active=True)
            .exclude(pk__in=already)
            .select_related("module")
            .order_by("module__order", "module__name", "order", "name")
        )
        self.fields["endpoint"].label_from_instance = lambda e: f"{e.module.name} · {e.name}"
        self.fields["endpoint"].empty_label = "— Elige una web —"
        self.fields["endpoint"].widget.attrs["class"] = INPUT
        self.fields["reason"].widget.attrs.update({"class": INPUT, "placeholder": "Motivo (opcional)"})
