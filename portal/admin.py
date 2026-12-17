"""Gestión de módulos y endpoints desde el Django Admin."""
from __future__ import annotations

from django import forms
from django.contrib import admin, messages
from django.db.models import Count, QuerySet
from django.http import HttpRequest, HttpResponse
from django.template.response import TemplateResponse

from accounts.models import Team
from accounts.roles import Role

from .models import AccessLog, Endpoint, EndpointGrant, Environment, Module, Notice, NotificationEvent


class ClassifyForm(forms.Form):
    """Clasificación en lote: cada campo en blanco significa «no cambiar»."""

    module = forms.ModelChoiceField(Module.objects.all(), required=False, label="Mover al módulo")
    teams_mode = forms.ChoiceField(
        required=False,
        label="Teams",
        choices=[
            ("", "— No cambiar —"),
            ("replace", "Reemplazar por los teams elegidos"),
            ("add", "Agregar los teams elegidos"),
            ("all", "Visible para todos (quitar teams)"),
        ],
    )
    teams = forms.ModelMultipleChoiceField(Team.objects.all(), required=False, label="Teams elegidos")
    min_role = forms.ChoiceField(
        required=False, label="Rol mínimo", choices=[("", "— No cambiar —"), *Role.choices]
    )
    env = forms.ChoiceField(
        required=False, label="Ambiente", choices=[("", "— No cambiar —"), *Environment.choices]
    )

    def clean(self) -> dict:
        data = super().clean()
        if data.get("teams_mode") in ("replace", "add") and not data.get("teams"):
            self.add_error("teams", "Elige al menos un team para este modo.")
        return data


class GrantInline(admin.TabularInline):
    model = EndpointGrant
    extra = 0
    fields = ("user", "reason", "granted_by", "created_at")
    readonly_fields = ("created_at",)
    autocomplete_fields = ("user",)


class EndpointInline(admin.TabularInline):
    model = Endpoint
    extra = 0
    fields = ("name", "url", "vm_host", "env", "min_role", "is_active", "order")
    show_change_link = True


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "category", "icon", "endpoint_count", "order", "is_active")
    list_editable = ("order", "is_active")
    list_filter = ("is_active", "category")
    search_fields = ("name", "slug", "description")
    prepopulated_fields = {"slug": ("name",)}
    inlines = (EndpointInline,)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Module]:
        return super().get_queryset(request).annotate(_endpoint_count=Count("endpoints"))

    @admin.display(description="webs", ordering="_endpoint_count")
    def endpoint_count(self, obj: Module) -> int:
        return obj._endpoint_count  # type: ignore[attr-defined]


@admin.register(Endpoint)
class EndpointAdmin(admin.ModelAdmin):
    list_display = (
        "name", "module", "url", "vm_host", "env", "min_role", "team_list", "notice", "is_active",
    )
    list_filter = ("module", "teams", "min_role", "env", "notice", "is_active")
    search_fields = ("name", "url", "vm_host", "description")
    list_select_related = ("module",)
    filter_horizontal = ("teams",)
    inlines = (GrantInline,)
    actions = (
        "classify", "activate", "deactivate", "mark_down", "mark_maintenance", "clear_notice",
    )
    fieldsets = (
        (None, {"fields": ("module", "name", "description")}),
        ("Destino", {"fields": ("url", "vm_host", "env", "open_in_new_tab")}),
        ("Visibilidad", {"fields": ("teams", "min_role", "is_active", "order")}),
        (
            "Inicio: notificaciones",
            {"fields": ("notice", "notice_text", "notice_updated_at", "created_at", "deactivated_at")},
        ),
    )
    readonly_fields = ("notice_updated_at", "created_at", "deactivated_at")

    def get_queryset(self, request: HttpRequest) -> QuerySet[Endpoint]:
        return super().get_queryset(request).prefetch_related("teams")

    @admin.action(description="Clasificar en lote (módulo, teams, rol, ambiente)")
    def classify(self, request: HttpRequest, queryset: QuerySet[Endpoint]) -> HttpResponse | None:
        selected = list(queryset.values_list("pk", flat=True))
        form = ClassifyForm(request.POST) if "apply" in request.POST else ClassifyForm()
        if "apply" in request.POST and form.is_valid():
            data = form.cleaned_data
            updates = {k: data[k] for k in ("module", "min_role", "env") if data[k]}
            for endpoint in Endpoint.objects.filter(pk__in=selected):
                for attr, value in updates.items():
                    setattr(endpoint, attr, value)
                if updates:
                    endpoint.save()
                if data["teams_mode"] == "replace":
                    endpoint.teams.set(data["teams"])
                elif data["teams_mode"] == "add":
                    endpoint.teams.add(*data["teams"])
                elif data["teams_mode"] == "all":
                    endpoint.teams.clear()
            self.message_user(request, f"{len(selected)} webs actualizadas.", messages.SUCCESS)
            return None
        context = {
            **self.admin_site.each_context(request),
            "title": "Clasificar webs en lote",
            "form": form,
            "selected": selected,
            "count": len(selected),
            "back": request.get_full_path(),
            "opts": self.model._meta,
        }
        return TemplateResponse(request, "admin/portal/classify.html", context)

    @admin.action(description="Activar las webs seleccionadas")
    def activate(self, request: HttpRequest, queryset: QuerySet[Endpoint]) -> None:
        changed = 0
        for endpoint in queryset.filter(is_active=False).select_related("module"):
            endpoint.is_active = True
            endpoint.save()  # registra «Nueva» en el historial de notificaciones
            changed += 1
        self.message_user(request, f"{changed} webs activadas.")

    @admin.action(description="Desactivar las webs seleccionadas")
    def deactivate(self, request: HttpRequest, queryset: QuerySet[Endpoint]) -> None:
        # Guardar una por una registra la fecha de baja y la notificación «Retirada».
        changed = 0
        for endpoint in queryset.filter(is_active=True).select_related("module"):
            endpoint.is_active = False
            endpoint.save()
            changed += 1
        self.message_user(request, f"{changed} webs desactivadas.")

    def _set_notice(self, request: HttpRequest, queryset: QuerySet[Endpoint], notice: str) -> None:
        # Uno por uno: save() fija la fecha del aviso.
        endpoints = list(queryset)
        for endpoint in endpoints:
            endpoint.notice = notice
            if not notice:
                endpoint.notice_text = ""
            endpoint.save(update_fields=["notice", "notice_text"])
        label = Notice(notice).label if notice else "sin aviso"
        self.message_user(request, f"{len(endpoints)} webs: {label.lower()}.")

    @admin.action(description="Aviso: caída")
    def mark_down(self, request: HttpRequest, queryset: QuerySet[Endpoint]) -> None:
        self._set_notice(request, queryset, Notice.DOWN)

    @admin.action(description="Aviso: en mantenimiento")
    def mark_maintenance(self, request: HttpRequest, queryset: QuerySet[Endpoint]) -> None:
        self._set_notice(request, queryset, Notice.MAINTENANCE)

    @admin.action(description="Quitar aviso (servicio normal)")
    def clear_notice(self, request: HttpRequest, queryset: QuerySet[Endpoint]) -> None:
        self._set_notice(request, queryset, Notice.NONE)

    @admin.display(description="teams")
    def team_list(self, obj: Endpoint) -> str:
        return ", ".join(team.name for team in obj.teams.all()) or "Todos"


@admin.register(EndpointGrant)
class EndpointGrantAdmin(admin.ModelAdmin):
    list_display = ("user", "endpoint", "reason", "granted_by", "created_at")
    list_filter = ("endpoint__module",)
    search_fields = ("user__username", "endpoint__name", "reason")
    list_select_related = ("user", "endpoint__module", "granted_by")
    autocomplete_fields = ("user", "endpoint")


@admin.register(AccessLog)
class AccessLogAdmin(admin.ModelAdmin):
    """Auditoría de solo lectura: no se puede crear, editar ni borrar desde el admin."""

    list_display = (
        "created_at",
        "username",
        "endpoint_name",
        "allowed",
        "ip_address",
        "browsing_team",
        "reason",
    )
    list_filter = ("allowed", "created_at", "endpoint__module", "user__team", "browsing_team")
    search_fields = ("username", "endpoint_name", "url", "ip_address", "reason")
    date_hierarchy = "created_at"
    list_select_related = ("browsing_team",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: AccessLog | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: AccessLog | None = None) -> bool:
        return False



@admin.register(NotificationEvent)
class NotificationEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "endpoint_name", "module_name", "message")
    list_filter = ("kind", "module_name")
    search_fields = ("endpoint_name", "module_name", "message")
    date_hierarchy = "created_at"

    def has_add_permission(self, request) -> bool:  # noqa: ANN001
        return False

    def has_change_permission(self, request, obj=None) -> bool:  # noqa: ANN001
        return False
