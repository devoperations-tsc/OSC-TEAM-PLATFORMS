"""Panel de gestión de usuarios y teams."""
from __future__ import annotations

import logging

from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.db.models import Count, QuerySet
from django.http import HttpRequest

from .models import Team, User
from .roles import Status

logger = logging.getLogger(__name__)


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "user_count")
    search_fields = ("name",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Team]:
        return super().get_queryset(request).annotate(_user_count=Count("users"))

    @admin.display(description="usuarios", ordering="_user_count")
    def user_count(self, obj: Team) -> int:
        return obj._user_count  # type: ignore[attr-defined]


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "email", "nombre", "role", "team", "status", "is_active")
    list_filter = ("role", "team", "status", "is_active", "is_staff")
    search_fields = ("username", "email", "full_name", "first_name", "last_name")
    list_select_related = ("team",)
    ordering = ("username",)
    actions = ("activar_usuarios", "suspender_usuarios")

    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Datos personales", {"fields": ("full_name", "first_name", "last_name", "email")}),
        ("Portal", {"fields": ("team", "role", "status")}),
        (
            "Permisos de Django",
            {
                "classes": ("collapse",),
                "fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions"),
            },
        ),
        ("Fechas", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "username",
                    "full_name",
                    "email",
                    "team",
                    "role",
                    "status",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    @admin.display(description="nombre", ordering="full_name")
    def nombre(self, obj: User) -> str:
        return obj.full_name or obj.get_full_name() or "—"

    @admin.action(description="Activar usuarios seleccionados")
    def activar_usuarios(self, request: HttpRequest, queryset: QuerySet[User]) -> None:
        updated = queryset.update(status=Status.ACTIVE, is_active=True)
        logger.info("Admin %s activó %d usuario(s)", request.user, updated)
        self.message_user(request, f"{updated} usuario(s) activado(s).", messages.SUCCESS)

    @admin.action(description="Suspender usuarios seleccionados")
    def suspender_usuarios(self, request: HttpRequest, queryset: QuerySet[User]) -> None:
        # No permitir que un admin se suspenda a sí mismo por accidente.
        queryset = queryset.exclude(pk=request.user.pk)
        updated = queryset.update(status=Status.SUSPENDED, is_active=False)
        logger.info("Admin %s suspendió %d usuario(s)", request.user, updated)
        self.message_user(request, f"{updated} usuario(s) suspendido(s).", messages.WARNING)
