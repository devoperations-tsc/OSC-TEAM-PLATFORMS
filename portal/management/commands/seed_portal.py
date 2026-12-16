"""`python manage.py seed_portal`: teams, catálogo y usuarios de demo."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from portal.services.seed import SeedError, run_seed


class Command(BaseCommand):
    help = (
        "Crea los teams iniciales, carga config/seed_catalog.yaml y (en desarrollo) "
        "crea usuarios de demostración. Es idempotente."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--catalog",
            type=Path,
            default=settings.PORTAL_SEED_CATALOG,
            help="Ruta al YAML del catálogo.",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Sobrescribe módulos/endpoints existentes con los valores del catálogo "
            "(se pierden los ajustes hechos en el admin sobre esos registros).",
        )
        group = parser.add_mutually_exclusive_group()
        group.add_argument(
            "--demo-users",
            action="store_true",
            help="Crea usuarios de demo aunque DEBUG=False.",
        )
        group.add_argument(
            "--no-demo-users", action="store_true", help="No crea usuarios de demo."
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["no_demo_users"]:
            demo_users = False
        else:
            demo_users = options["demo_users"] or settings.DEBUG

        try:
            report = run_seed(
                options["catalog"],
                reset=options["reset"],
                demo_users=demo_users,
                demo_password=settings.SEED_DEMO_PASSWORD,
            )
        except SeedError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(f"Teams creados: {report.teams_created}")
        self.stdout.write(
            f"Módulos: {report.modules_created} creados, {report.modules_updated} actualizados"
        )
        self.stdout.write(
            f"Endpoints: {report.endpoints_created} creados, "
            f"{report.endpoints_updated} actualizados, "
            f"{report.endpoints_skipped} ya existían (sin cambios)"
        )
        if demo_users:
            self.stdout.write(f"Usuarios de demo creados: {report.users_created}")
        else:
            self.stdout.write("Usuarios de demo: omitidos (DEBUG=False o --no-demo-users).")
        for warning in report.warnings:
            self.stdout.write(self.style.WARNING(f"Aviso: {warning}"))
        self.stdout.write(self.style.SUCCESS("Seed completado."))
