#!/usr/bin/env python3
"""Print registry coverage as Markdown or JSON; no network or scraper imports.

Verified counts entries without an explicit verified: false flag. This is a
registry bookkeeping convention, not evidence that legacy entries were tested.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

REGISTRY_DIR = Path(__file__).resolve().parents[1] / "registry"
COLUMNS = ("state", "entries", "verified", "counties", "cities", "townships", "schools")
LEVELS = {"counties": "county", "cities": "city", "townships": "township", "schools": "school"}


def coverage_report(directory: Path = REGISTRY_DIR) -> list[dict]:
    rows = []
    for path in sorted(directory.glob("*.yaml")):
        entries = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
            raise ValueError(f"{path}: expected a YAML list of organization dictionaries")
        row = dict(state=path.stem, entries=len(entries),
                   verified=sum(e.get("verified") is not False for e in entries))
        row.update({column: sum(e.get("level") == level for e in entries)
                    for column, level in LEVELS.items()})
        rows.append(row)
    total = {column: sum(row[column] for row in rows) for column in COLUMNS[1:]}
    return rows + [dict(state="Total", **total)]


def markdown_table(rows: list[dict]) -> str:
    labels = ("State", "Entries", "Verified", "Counties", "Cities", "Townships", "Schools")
    lines = ["| " + " | ".join(labels) + " |",
             "|" + "|".join("-------" for _ in labels) + "|"]
    for row in rows:
        values = [str(row[column]) if row["state"] != "Total" or column not in LEVELS
                  else "—" for column in COLUMNS]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="JSON array including the Total row")
    args = parser.parse_args(argv)
    try:
        rows = coverage_report()
    except (OSError, ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    print(json.dumps(rows, indent=2) if args.json else markdown_table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
