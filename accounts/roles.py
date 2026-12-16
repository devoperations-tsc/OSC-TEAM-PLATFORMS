"""Roles, estados y jerarquía de rangos. Única fuente de verdad."""
from __future__ import annotations

from django.db import models


class Role(models.TextChoices):
    ADMIN = "Admin", "Admin"
    MANAGER = "Manager", "Manager"
    OPERATOR = "Operator", "Operator"
    VIEWER = "Viewer", "Viewer"


class Status(models.TextChoices):
    PENDING = "Pending", "Pendiente"
    ACTIVE = "Active", "Activo"
    SUSPENDED = "Suspended", "Suspendido"
    REJECTED = "Rejected", "Rechazado"


ROLE_RANK: dict[str, int] = {
    Role.VIEWER: 1,
    Role.OPERATOR: 2,
    Role.MANAGER: 3,
    Role.ADMIN: 4,
}


def role_rank(role: str) -> int:
    """Rango numérico del rol; 0 si el rol es desconocido (nunca alcanza un mínimo)."""
    return ROLE_RANK.get(role, 0)


def role_at_least(role: str, min_role: str) -> bool:
    """True si `role` es igual o superior a `min_role`."""
    required = ROLE_RANK.get(min_role)
    if required is None:  # mínimo desconocido: denegar por seguridad
        return False
    return role_rank(role) >= required
