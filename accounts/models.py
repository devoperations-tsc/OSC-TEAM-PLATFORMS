"""Modelos de usuario y team."""
from __future__ import annotations

from django.contrib.auth.models import AbstractUser
from django.db import models

from .roles import Role, Status, role_rank


class Team(models.Model):
    name = models.CharField("nombre", max_length=50, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "team"
        verbose_name_plural = "teams"

    def __str__(self) -> str:
        return self.name


class User(AbstractUser):
    """Usuario del portal. Definido antes de la primera migración (AUTH_USER_MODEL)."""

    full_name = models.CharField("nombre completo", max_length=150, blank=True)
    role = models.CharField("rol", max_length=20, choices=Role.choices, default=Role.VIEWER)
    team = models.ForeignKey(
        Team,
        verbose_name="team",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="users",
    )
    status = models.CharField(
        "estado", max_length=20, choices=Status.choices, default=Status.PENDING
    )

    class Meta(AbstractUser.Meta):
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"

    def __str__(self) -> str:
        return self.username

    @property
    def display_name(self) -> str:
        return self.full_name or self.get_full_name() or self.username

    @property
    def role_rank(self) -> int:
        return role_rank(self.role)

    @property
    def is_portal_admin(self) -> bool:
        return self.role == Role.ADMIN

    @property
    def is_portal_active(self) -> bool:
        """Puede usar el portal: estado Active y cuenta habilitada."""
        return self.is_active and self.status == Status.ACTIVE
