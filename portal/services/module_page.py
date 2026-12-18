"""Arma la página de un módulo: pestañas por función y una tabla con la misma forma en todos.

Las webs que solo cambian de región siguen la convención «Familia – Región» o
«Familia – Región (TX|AX)», p. ej. «Centreon TX – Ancash» u «OSS – Lima (AX)».
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from django.utils.text import slugify

from portal.services.visibility import EndpointAccess

REGIONS: dict[str, str] = {
    "Ancash": "AN",
    "Arequipa": "AR",
    "La Libertad": "LL",
    "San Martín": "SM",
    "Lima": "LI",
}
NETWORKS: tuple[str, ...] = ("TX", "AX")
_REGIONAL_NAME = re.compile(
    rf"^(?P<family>.+) – (?P<region>{'|'.join(REGIONS)})(?: \((?P<network>{'|'.join(NETWORKS)})\))?$"
)

# Módulos que se unieron en otro: su dirección anterior lleva a la pestaña equivalente.
MERGED_MODULES: dict[str, tuple[str, str]] = {
    "alepo-bss": ("alepo", "bss"),
    "alepo-oss": ("alepo", "oss"),
    "alepo-reporter": ("alepo", "reporter"),
    "alepo-grafana": ("alepo", "grafana"),
}


@dataclass(frozen=True)
class RegionalName:
    family: str
    region: str
    network: str


@dataclass(frozen=True)
class AccessButton:
    label: str
    item: EndpointAccess


@dataclass
class Row:
    """Una fila de la tabla: qué es (título y detalle) y sus botones de acceso."""

    title: str
    subtitle: str
    region_code: str = ""
    buttons: list[AccessButton] = field(default_factory=list)

    @property
    def search_text(self) -> str:
        return " ".join([self.title, self.subtitle, *(b.item.endpoint.name for b in self.buttons)])


@dataclass(frozen=True)
class Tab:
    slug: str
    name: str
    active: bool


@dataclass(frozen=True)
class ModulePage:
    rows: list[Row]
    tabs: list[Tab]
    regional: bool
    description: str


def parse_name(name: str) -> RegionalName | None:
    match = _REGIONAL_NAME.match(name)
    return RegionalName(match["family"], match["region"], match["network"] or "") if match else None


def _by_region(entry: tuple[RegionalName, EndpointAccess]) -> tuple[int, int]:
    name = entry[0]
    return list(REGIONS).index(name.region), NETWORKS.index(name.network) if name.network else -1


def _region_rows(entries: list[tuple[RegionalName, EndpointAccess]]) -> list[Row]:
    """Una fila por región, con un botón por red."""
    rows: dict[str, Row] = {}
    for name, item in sorted(entries, key=_by_region):
        row = rows.setdefault(name.region, Row(name.region, name.family, REGIONS[name.region]))
        row.buttons.append(AccessButton(f"Abrir {name.network}".strip(), item))
    return list(rows.values())


def build_module_page(items: list[EndpointAccess], selected: str = "") -> ModulePage:
    parsed = [(parse_name(item.endpoint.name), item) for item in items]
    families: dict[str, list[tuple[RegionalName, EndpointAccess]]] = {}
    for name, item in parsed:
        if name is not None:
            families.setdefault(name.family, []).append((name, item))

    # Todo el módulo es regional: una fila por región y, si hay varias funciones, pestañas.
    if items and all(name is not None for name, _item in parsed):
        slugs = {slugify(family): family for family in families}
        current = selected if selected in slugs else next(iter(slugs))
        entries = families[slugs[current]]
        tabs = [Tab(slug, family, slug == current) for slug, family in slugs.items()] if len(slugs) > 1 else []
        return ModulePage(_region_rows(entries), tabs, True, entries[0][1].endpoint.description)

    # Módulo mixto: las webs que solo cambian de región comparten una fila.
    rows: list[Row] = []
    grouped: set[str] = set()
    for name, item in parsed:
        endpoint = item.endpoint
        if name is None or len(families[name.family]) == 1:
            rows.append(Row(endpoint.name, endpoint.description, buttons=[AccessButton("Abrir", item)]))
        elif name.family not in grouped:
            grouped.add(name.family)
            buttons = [
                AccessButton(f"{n.region} {n.network}".strip(), i)
                for n, i in sorted(families[name.family], key=_by_region)
            ]
            rows.append(Row(name.family, endpoint.description, buttons=buttons))
    return ModulePage(rows, [], False, "")
