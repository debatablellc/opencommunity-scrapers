"""
officials/loader.py
-------------------
Loads elected official seed data from YAML files and returns Official objects.

YAML file format (one file per org_slug):
    org_slug: kent-county-mi
    place: Kent County
    state: mi
    body_name: Kent County Board of Commissioners
    source_url: https://...

    officials:
      - name: Ben Greene
        role: Commissioner
        leadership: Chair       # optional
        district: District 3    # optional
        party: R                # optional
        term_start: "2022-11-08"
        term_end: "2026-11-03"
        email: ben.greene@kentcountymi.gov
        phone: "(616) 632-7580"
        photo_url: https://...

Usage:
    from opencommunity.officials import load_officials
    officials = load_officials(Path("officials/mi"))
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional

import yaml

from opencommunity.schema import Official


def load_officials(officials_dir: Path) -> list[Official]:
    """
    Load all Official objects from YAML files under officials_dir.
    Recurse one level (state subdirectories like officials/mi/).
    """
    officials: list[Official] = []
    for yaml_file in sorted(officials_dir.rglob("*.yaml")):
        officials.extend(_load_file(yaml_file))
    return officials


def _load_file(path: Path) -> list[Official]:
    with open(path) as f:
        data = yaml.safe_load(f)
    if not data:
        return []

    org_slug   = data.get("org_slug", "")
    place      = data.get("place", "")
    state      = data.get("state", "mi")
    body_name  = data.get("body_name", "")
    source_url = data.get("source_url", "")

    results: list[Official] = []
    for entry in data.get("officials", []):
        results.append(Official(
            org_slug   = org_slug,
            name       = entry["name"],
            role       = entry["role"],
            body_name  = body_name,
            place      = place,
            state      = state,
            leadership = entry.get("leadership"),
            district   = entry.get("district"),
            party      = entry.get("party"),
            term_start = _parse_date(entry.get("term_start")),
            term_end   = _parse_date(entry.get("term_end")),
            email      = entry.get("email"),
            phone      = entry.get("phone"),
            photo_url  = entry.get("photo_url"),
            source_url = source_url,
        ))
    return results


def _parse_date(val) -> Optional[date]:
    if not val:
        return None
    if isinstance(val, date):
        return val
    try:
        return date.fromisoformat(str(val))
    except (ValueError, TypeError):
        return None
