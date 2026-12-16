"""Carga de datos iniciales: teams, catálogo de módulos/endpoints y usuarios de demo.

La lógica vive aquí (y no en el comando) para poder probarla y reutilizarla.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from accounts.models import Team
from accounts.roles import Role, Status
from portal.models import Endpoint, Environment, Module

logger = logging.getLogger(__name__)

INITIAL_TEAMS: tuple[str, ...] = ("NOC", "O&M", "OSC", "PMO", "SOC", "TI", "TSC")
DEMO_ROLES: tuple[str, ...] = (Role.VIEWER, Role.OPERATOR, Role.MANAGER, Role.ADMIN)
DEMO_SUPERUSER = "admin"


class SeedError(Exception):
    """El catálogo es inválido o inconsistente."""


@dataclass
class SeedReport:
    teams_created: int = 0
    modules_created: int = 0
    modules_updated: int = 0
    endpoints_created: int = 0
    endpoints_updated: int = 0
    endpoints_skipped: int = 0
    users_created: int = 0
    warnings: list[str] = field(default_factory=list)


def load_catalog(path: Path) -> list[dict[str, Any]]:
    """Lee y valida la estructura del YAML. No toca la base de datos."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SeedError(f"No existe el catálogo: {path}") from exc
    except yaml.YAMLError as exc:
        raise SeedError(f"YAML inválido en {path}: {exc}") from exc

    modules = (data or {}).get("modules")
    if not isinstance(modules, list):
        raise SeedError("El catálogo debe tener una lista «modules».")

    valid_roles = set(Role.values)
    valid_envs = set(Environment.values)
    seen_ids: set[str] = set()
    for module in modules:
        for key in ("id", "name"):
            if not module.get(key):
                raise SeedError(f"Módulo sin «{key}»: {module!r}")
        if module["id"] in seen_ids:
            raise SeedError(f"Módulo duplicado: {module['id']}")
        seen_ids.add(module["id"])

        seen_names: set[str] = set()
        for endpoint in module.get("endpoints") or []:
            where = f"{module['id']} / {endpoint.get('name', '?')}"
            for key in ("name", "url"):
                if not endpoint.get(key):
                    raise SeedError(f"Endpoint sin «{key}» en {where}")
            if endpoint["name"] in seen_names:
                raise SeedError(f"Endpoint duplicado: {where}")
            seen_names.add(endpoint["name"])
            if endpoint.get("min_role", Role.VIEWER) not in valid_roles:
                raise SeedError(f"min_role inválido en {where}: {endpoint.get('min_role')}")
            if endpoint.get("env", Environment.PROD) not in valid_envs:
                raise SeedError(f"env inválido en {where}: {endpoint.get('env')}")
    return modules


def seed_teams(report: SeedReport) -> dict[str, Team]:
    teams: dict[str, Team] = {}
    for name in INITIAL_TEAMS:
        team, created = Team.objects.get_or_create(name=name)
        teams[name] = team
        report.teams_created += int(created)
    return teams


def seed_catalog(modules: list[dict[str, Any]], report: SeedReport, *, reset: bool = False) -> None:
    """Crea lo que falte del catálogo.

    Por defecto NO pisa módulos/endpoints existentes (para respetar ajustes hechos
    en el admin). Con ``reset=True`` los deja exactamente como en el catálogo.
    """
    teams = {team.name: team for team in Team.objects.all()}

    for position, data in enumerate(modules, start=1):
        module_fields = {
            "name": data["name"],
            "description": data.get("description", ""),
            "icon": data.get("icon", ""),
            "category": data.get("category", ""),
            "order": position * 10,
        }
        module, created = Module.objects.get_or_create(slug=data["id"], defaults=module_fields)
        if created:
            report.modules_created += 1
        elif reset:
            for attr, value in module_fields.items():
                setattr(module, attr, value)
            module.is_active = True
            module.save()
            report.modules_updated += 1

        for ep_position, ep in enumerate(data.get("endpoints") or [], start=1):
            unknown = [name for name in ep.get("teams") or [] if name not in teams]
            if unknown:
                raise SeedError(
                    f"Team(s) desconocido(s) {unknown} en {data['id']} / {ep['name']}. "
                    "Créalos primero o corrige el catálogo."
                )
            endpoint = Endpoint.objects.filter(module=module, name=ep["name"]).first()
            if endpoint is not None and not reset:
                report.endpoints_skipped += 1
                continue

            is_new = endpoint is None
            endpoint = endpoint or Endpoint(module=module, name=ep["name"])
            endpoint.description = ep.get("description", "")
            endpoint.url = ep["url"]
            endpoint.vm_host = str(ep.get("vm_host", ""))
            endpoint.env = ep.get("env", Environment.PROD)
            endpoint.min_role = ep.get("min_role", Role.VIEWER)
            endpoint.open_in_new_tab = ep.get("open_in_new_tab", True)
            endpoint.is_active = True
            endpoint.order = ep_position * 10
            try:
                endpoint.full_clean(validate_unique=False, validate_constraints=False)
            except ValidationError as exc:
                raise SeedError(f"Endpoint inválido {data['id']} / {ep['name']}: {exc}") from exc
            endpoint.save()
            endpoint.teams.set([teams[name] for name in ep.get("teams") or []])
            if is_new:
                report.endpoints_created += 1
            else:
                report.endpoints_updated += 1


def demo_username(team_name: str, role: str) -> str:
    prefix = "".join(ch for ch in team_name.lower() if ch.isalnum())  # "O&M" -> "om"
    return f"{prefix}_{role.lower()}"


def seed_demo_users(report: SeedReport, *, password: str = "") -> None:
    """Un usuario por rol y team, más el superusuario «admin». Solo para desarrollo.

    Sin ``password`` los usuarios quedan con contraseña inutilizable: sirven para el
    selector "simular usuario" pero no pueden iniciar sesión en el admin.
    """
    User = get_user_model()

    def create(username: str, **fields: Any) -> None:
        if User.objects.filter(username=username).exists():
            return
        user = User(username=username, status=Status.ACTIVE, **fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        report.users_created += 1

    for team in Team.objects.filter(name__in=INITIAL_TEAMS):
        for role in DEMO_ROLES:
            create(
                demo_username(team.name, role),
                full_name=f"Demo {team.name} {role}",
                team=team,
                role=role,
            )
    create(
        DEMO_SUPERUSER,
        full_name="Administrador demo",
        role=Role.ADMIN,
        is_staff=True,
        is_superuser=True,
    )
    if not password:
        report.warnings.append(
            "SEED_DEMO_PASSWORD no está definida: los usuarios de demo nuevos no tienen "
            "contraseña utilizable (no pueden entrar al admin)."
        )


@transaction.atomic
def run_seed(
    catalog_path: Path,
    *,
    reset: bool = False,
    demo_users: bool = False,
    demo_password: str = "",
) -> SeedReport:
    """Ejecuta el seed completo de forma atómica e idempotente."""
    modules = load_catalog(catalog_path)
    report = SeedReport()
    seed_teams(report)
    seed_catalog(modules, report, reset=reset)
    if demo_users:
        seed_demo_users(report, password=demo_password)
    logger.info("Seed ejecutado desde %s: %s", catalog_path, report)
    return report
