"""
tools/report_coverage.py
------------------------
Registry health dashboard for OpenCommunity scrapers.

Reads the registry YAML and, for each registered body, locates its
meetings.json file under the segment directory. Computes freshness,
record counts, extraction coverage, and data quality signals, then
renders either a plain-text or styled HTML dashboard.

Use this tool to answer:
  - Which scrapers are producing data right now?
  - Which bodies have gone stale (no recent records)?
  - Which bodies have never run or are on unsupported platforms?
  - Where should PDF extraction effort be focused?
  - How many unique sub-bodies does each org expose?

Status definitions
------------------
  RICH        — has records, last record within stale_days, has extracted content
  ACTIVE      — has records, last record within stale_days
  STALE       — has records but last record is older than stale_days
  NO_DATA     — file missing or 0 records (scraper not working or never run)
  UNSUPPORTED — platform = "unsupported" in registry

Usage
-----
  # Text dashboard to terminal
  python -m tools.report_coverage --segment-dir output/mi

  # HTML dashboard saved to file
  python -m tools.report_coverage --segment-dir output/mi --format html --output reports/coverage.html

  # Use a different registry or staleness threshold
  python -m tools.report_coverage --segment-dir output/mi --registry registry/michigan.yaml --stale-days 30

Dependencies: stdlib only (yaml via PyYAML, which ships with the project)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Optional

try:
    import yaml
except ImportError:  # pragma: no cover
    print("ERROR: PyYAML is required.  pip install pyyaml", file=sys.stderr)
    sys.exit(1)

log = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

_DEFAULT_REGISTRY = "registry/michigan.yaml"
_DEFAULT_STALE_DAYS = 60

_STATUS_ORDER = ["RICH", "ACTIVE", "STALE", "NO_DATA", "UNSUPPORTED"]

_HTML_COLORS = {
    "header_bg":   "#1e3a5f",
    "header_text": "#ffffff",
    "accent":      "#1e50a0",
    "light_bg":    "#f4f7fb",
    "border":      "#d0dce8",
    "cat_bg":      "#eef3fa",
    "text":        "#222222",
    "subtext":     "#555555",
    # status badge colours
    "badge_rich":        "#1a7a3c",
    "badge_rich_bg":     "#d4edda",
    "badge_active":      "#1e50a0",
    "badge_active_bg":   "#dde8f5",
    "badge_stale":       "#7a5a00",
    "badge_stale_bg":    "#fff3cd",
    "badge_nodata":      "#8b1a1a",
    "badge_nodata_bg":   "#f8d7da",
    "badge_unsup":       "#555555",
    "badge_unsup_bg":    "#e2e3e5",
}


# ── Registry loading ───────────────────────────────────────────────────────────

def _load_registry(registry_path: Path) -> list[dict]:
    """Load and return the list of registry entries from YAML."""
    try:
        with registry_path.open() as fh:
            entries = yaml.safe_load(fh)
        if not isinstance(entries, list):
            log.error("Registry YAML did not parse to a list: %s", registry_path)
            return []
        return entries
    except FileNotFoundError:
        log.error("Registry file not found: %s", registry_path)
        return []
    except yaml.YAMLError as exc:
        log.error("YAML parse error in %s: %s", registry_path, exc)
        return []


# ── Per-org data loading ───────────────────────────────────────────────────────

def _load_org_records(segment_dir: Path, level: str, org_slug: str) -> tuple[bool, list[dict]]:
    """
    Return (file_exists, records) for one org.
    file_exists is True even if the JSON is empty/corrupt — it means the file
    was present on disk.  Records is [] on any parse error.
    """
    path = segment_dir / level / org_slug / "meetings.json"
    if not path.exists():
        return False, []
    try:
        records = json.loads(path.read_text())
        if not isinstance(records, list):
            return True, []
        return True, records
    except Exception as exc:
        log.warning("Could not parse %s: %s", path, exc)
        return True, []


def _meetings_json_path(segment_dir: Path, level: str, org_slug: str) -> Path:
    return segment_dir / level / org_slug / "meetings.json"


# ── Per-org metric computation ─────────────────────────────────────────────────

def _compute_org_metrics(
    entry: dict,
    segment_dir: Path,
    stale_days: int,
    today: date,
) -> dict:
    """Compute all metrics for one registry entry. Returns a metrics dict."""
    org_slug = entry.get("org_slug", "")
    level    = entry.get("level", "")
    platform = entry.get("platform", "")
    place    = entry.get("place", "")
    name     = entry.get("name", "")
    notes    = entry.get("notes", "") or ""

    file_path = _meetings_json_path(segment_dir, level, org_slug)
    file_exists, records = _load_org_records(segment_dir, level, org_slug)

    record_count = len(records)

    # Date range
    dates = [
        r["meeting_date"][:10]
        for r in records
        if r.get("meeting_date") and isinstance(r["meeting_date"], str) and len(r["meeting_date"]) >= 10
    ]
    date_min: Optional[str] = min(dates) if dates else None
    date_max: Optional[str] = max(dates) if dates else None

    days_since_last: Optional[int] = None
    if date_max:
        try:
            last = date.fromisoformat(date_max)
            days_since_last = (today - last).days
        except ValueError:
            pass

    has_tags       = any(r.get("tags") for r in records)
    extracted_count = sum(1 for r in records if r.get("extracted"))
    asset_types    = sorted({r.get("asset_type", "") for r in records if r.get("asset_type")})
    body_names     = {r.get("body_name", "") for r in records if r.get("body_name")}
    body_count     = len(body_names)

    # Status
    if platform == "unsupported":
        status = "UNSUPPORTED"
    elif not file_exists or record_count == 0:
        status = "NO_DATA"
    elif days_since_last is not None and days_since_last > stale_days:
        status = "STALE"
    elif extracted_count > 0:
        status = "RICH"
    else:
        status = "ACTIVE"

    return {
        "org_slug":       org_slug,
        "name":           name,
        "place":          place,
        "level":          level,
        "platform":       platform,
        "notes":          notes.strip(),
        "file_path":      str(file_path),
        "file_exists":    file_exists,
        "record_count":   record_count,
        "date_min":       date_min,
        "date_max":       date_max,
        "days_since_last": days_since_last,
        "has_tags":       has_tags,
        "extracted_count": extracted_count,
        "asset_types":    asset_types,
        "body_count":     body_count,
        "status":         status,
    }


# ── Summary helpers ────────────────────────────────────────────────────────────

def _build_summary(metrics_list: list[dict]) -> dict:
    total = len(metrics_list)
    with_data    = sum(1 for m in metrics_list if m["record_count"] > 0)
    without_data = sum(1 for m in metrics_list if not m["file_exists"] or m["record_count"] == 0)
    stale        = sum(1 for m in metrics_list if m["status"] == "STALE")
    unsupported  = sum(1 for m in metrics_list if m["status"] == "UNSUPPORTED")
    total_records = sum(m["record_count"] for m in metrics_list)
    with_extracted = sum(1 for m in metrics_list if m["extracted_count"] > 0)
    active_rich  = sum(1 for m in metrics_list if m["status"] in ("ACTIVE", "RICH"))
    return {
        "total":           total,
        "with_data":       with_data,
        "without_data":    without_data,
        "stale":           stale,
        "unsupported":     unsupported,
        "total_records":   total_records,
        "with_extracted":  with_extracted,
        "active_rich":     active_rich,
    }


def _fmt_date(d: Optional[str]) -> str:
    if not d:
        return "—"
    try:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%b %-d, %Y")
    except (ValueError, TypeError):
        return d


def _date_range(date_min: Optional[str], date_max: Optional[str]) -> str:
    if not date_min and not date_max:
        return "—"
    if date_min == date_max or not date_min:
        return _fmt_date(date_max)
    return f"{_fmt_date(date_min)} – {_fmt_date(date_max)}"


# ── Text output ────────────────────────────────────────────────────────────────

def format_text(metrics_list: list[dict], stale_days: int = _DEFAULT_STALE_DAYS) -> str:
    today_str = date.today().strftime("%B %-d, %Y")
    summary = _build_summary(metrics_list)

    lines: list[str] = [
        "═" * 78,
        f"  REGISTRY COVERAGE DASHBOARD  —  {today_str}",
        f"  OpenCommunity  |  stale threshold: >{stale_days} days",
        "═" * 78,
    ]

    # ── Section 1: Summary ────────────────────────────────────────────────────
    lines += [
        "",
        "▶ SUMMARY",
        "─" * 78,
        f"  Registered bodies:          {summary['total']}",
        f"  Bodies with data:           {summary['with_data']}",
        f"  Bodies without data:        {summary['without_data']}",
        f"  Active / rich:              {summary['active_rich']}",
        f"  Stale (>{stale_days} days): {summary['stale']}",
        f"  Unsupported platform:       {summary['unsupported']}",
        f"  Total records in system:    {summary['total_records']:,}",
        f"  Bodies with extracted content: {summary['with_extracted']}",
    ]

    # ── Section 2: No data ────────────────────────────────────────────────────
    no_data = [m for m in metrics_list if m["status"] == "NO_DATA"]
    lines += ["", f"▶ NO DATA — NEEDS ATTENTION  ({len(no_data)} bodies)", "─" * 78]
    if not no_data:
        lines.append("  (none)")
    else:
        for m in sorted(no_data, key=lambda x: x["place"]):
            lines.append(f"\n  {m['place'].upper()}  [{m['platform']}]")
            lines.append(f"    Expected: {m['file_path']}")
            if m["notes"]:
                first_line = m["notes"].splitlines()[0][:90]
                lines.append(f"    Notes:    {first_line}")

    # ── Section 3: Unsupported platforms ─────────────────────────────────────
    unsup = [m for m in metrics_list if m["status"] == "UNSUPPORTED"]
    lines += ["", f"▶ UNSUPPORTED PLATFORMS  ({len(unsup)} bodies)", "─" * 78]
    if not unsup:
        lines.append("  (none)")
    else:
        for m in sorted(unsup, key=lambda x: x["place"]):
            lines.append(f"\n  {m['place'].upper()}  [{m['platform']}]")
            if m["notes"]:
                first_line = m["notes"].splitlines()[0][:90]
                lines.append(f"    {first_line}")

    # ── Section 4: Stale data ─────────────────────────────────────────────────
    stale = [m for m in metrics_list if m["status"] == "STALE"]
    lines += ["", f"▶ STALE DATA  ({len(stale)} bodies)", "─" * 78]
    if not stale:
        lines.append("  (none)")
    else:
        col = "  {:<32}  {:>7}  {:>16}  {:>9}"
        lines.append(col.format("Place", "Records", "Last record", "Days old"))
        lines.append("  " + "-" * 72)
        for m in sorted(stale, key=lambda x: -(x["days_since_last"] or 0)):
            lines.append(col.format(
                m["place"][:32],
                m["record_count"],
                _fmt_date(m["date_max"]),
                str(m["days_since_last"]) if m["days_since_last"] is not None else "?",
            ))

    # ── Section 5: Active coverage ────────────────────────────────────────────
    active = [m for m in metrics_list if m["status"] in ("ACTIVE", "RICH")]
    lines += ["", f"▶ ACTIVE COVERAGE  ({len(active)} bodies)", "─" * 78]
    if not active:
        lines.append("  (none — run scrapers first)")
    else:
        col = "  {:<30}  {:<10}  {:>7}  {:>26}  {:>9}  {:>6}"
        lines.append(col.format("Place", "Level", "Records", "Date range", "Extracted", "Bodies"))
        lines.append("  " + "-" * 74)
        for m in sorted(active, key=lambda x: (-x["record_count"], x["place"])):
            status_mark = "★" if m["status"] == "RICH" else " "
            lines.append(col.format(
                (status_mark + " " + m["place"])[:30],
                m["level"][:10],
                m["record_count"],
                _date_range(m["date_min"], m["date_max"])[:26],
                m["extracted_count"],
                m["body_count"],
            ))
        lines.append("  ★ = has extracted content")

    # ── Section 6: Data quality opportunities ────────────────────────────────
    lines += ["", "▶ DATA QUALITY OPPORTUNITIES", "─" * 78]

    no_extract = [
        m for m in metrics_list
        if m["status"] in ("ACTIVE", "RICH", "STALE") and m["extracted_count"] == 0
    ]
    few_records = [
        m for m in metrics_list
        if m["record_count"] > 0 and m["record_count"] < 10
    ]
    no_tags = [
        m for m in metrics_list
        if m["record_count"] > 0 and not m["has_tags"]
    ]

    lines.append(f"\n  PDF extraction not yet run ({len(no_extract)} bodies):")
    if no_extract:
        for m in sorted(no_extract, key=lambda x: x["place"])[:20]:
            lines.append(f"    • {m['place']}  ({m['record_count']} records)")
        if len(no_extract) > 20:
            lines.append(f"    … and {len(no_extract) - 20} more")
    else:
        lines.append("    (none — great!)")

    lines.append(f"\n  Possibly under-scraped — fewer than 10 records ({len(few_records)} bodies):")
    if few_records:
        for m in sorted(few_records, key=lambda x: x["record_count"])[:20]:
            lines.append(f"    • {m['place']}  ({m['record_count']} records, {m['platform']})")
        if len(few_records) > 20:
            lines.append(f"    … and {len(few_records) - 20} more")
    else:
        lines.append("    (none)")

    lines.append(f"\n  Records present but no tags ({len(no_tags)} bodies):")
    if no_tags:
        for m in sorted(no_tags, key=lambda x: x["place"])[:20]:
            lines.append(f"    • {m['place']}  ({m['record_count']} records)")
        if len(no_tags) > 20:
            lines.append(f"    … and {len(no_tags) - 20} more")
    else:
        lines.append("    (none)")

    lines += ["", "═" * 78]
    return "\n".join(lines)


# ── HTML output ────────────────────────────────────────────────────────────────

def _badge(status: str) -> str:
    c = _HTML_COLORS
    cfg = {
        "RICH":        (c["badge_rich"],   c["badge_rich_bg"]),
        "ACTIVE":      (c["badge_active"], c["badge_active_bg"]),
        "STALE":       (c["badge_stale"],  c["badge_stale_bg"]),
        "NO_DATA":     (c["badge_nodata"], c["badge_nodata_bg"]),
        "UNSUPPORTED": (c["badge_unsup"],  c["badge_unsup_bg"]),
    }
    fg, bg = cfg.get(status, ("#333", "#eee"))
    label = status.replace("_", " ")
    return (
        f'<span style="background:{bg};color:{fg};padding:2px 7px;border-radius:10px;'
        f'font-size:10px;font-weight:bold;font-family:Helvetica,Arial,sans-serif;'
        f'letter-spacing:0.5px">{label}</span>'
    )


def _stat_card(label: str, value: str, accent: str = "#1e3a5f") -> str:
    return (
        f'<td style="padding:12px 20px;text-align:center;'
        f'background:#ffffff;border-radius:6px;border:1px solid #d0dce8;margin:4px">'
        f'<div style="font-size:28px;font-weight:bold;color:{accent}">{value}</div>'
        f'<div style="font-size:11px;color:#555;font-family:Helvetica,Arial,sans-serif;'
        f'margin-top:2px">{label}</div>'
        f'</td>'
    )


def _section_header(title: str, c: dict) -> str:
    return (
        f'<h3 style="color:{c["accent"]};border-bottom:2px solid {c["border"]};'
        f'padding-bottom:6px;margin-top:32px;font-family:Helvetica,Arial,sans-serif">'
        f'{title}</h3>'
    )


def _th(label: str, align: str = "left") -> str:
    return (
        f'<th style="padding:7px 12px;text-align:{align};font-family:Helvetica,'
        f'Arial,sans-serif;font-size:12px;white-space:nowrap">{label}</th>'
    )


def _td(content: str, align: str = "left", style: str = "") -> str:
    base = f"padding:6px 12px;font-size:12px;vertical-align:top;text-align:{align}"
    if style:
        base += ";" + style
    return f'<td style="{base}">{content}</td>'


def format_html(metrics_list: list[dict], stale_days: int = _DEFAULT_STALE_DAYS) -> str:
    c = _HTML_COLORS
    today_str = date.today().strftime("%B %-d, %Y")
    footer_str = datetime.now().strftime("%B %-d, %Y at %-I:%M %p")
    summary = _build_summary(metrics_list)

    # ── Stat cards ────────────────────────────────────────────────────────────
    stat_cards = "".join([
        _stat_card("Registered bodies", str(summary["total"])),
        _stat_card("With data", str(summary["with_data"]), "#1a7a3c"),
        _stat_card("Active / rich", str(summary["active_rich"]), "#1e50a0"),
        _stat_card("Stale", str(summary["stale"]), "#7a5a00"),
        _stat_card("No data", str(summary["without_data"]), "#8b1a1a"),
        _stat_card("Unsupported", str(summary["unsupported"]), "#555"),
        _stat_card("Total records", f"{summary['total_records']:,}"),
        _stat_card("With extraction", str(summary["with_extracted"]), "#1e50a0"),
    ])

    # ── Section 2: No data ────────────────────────────────────────────────────
    no_data = [m for m in metrics_list if m["status"] == "NO_DATA"]
    no_data_rows = ""
    for m in sorted(no_data, key=lambda x: x["place"]):
        note_html = m["notes"].splitlines()[0][:100] if m["notes"] else ""
        no_data_rows += (
            f'<tr style="border-bottom:1px solid {c["border"]}">'
            + _td(f'<strong>{m["place"]}</strong><br>'
                  f'<span style="font-size:11px;color:{c["subtext"]}">{m["name"]}</span>')
            + _td(f'<code style="font-size:11px">{m["platform"]}</code>')
            + _td(f'<span style="font-size:11px;color:{c["subtext"]}">{note_html}</span>')
            + _td(f'<code style="font-size:10px;color:{c["subtext"]}">{m["file_path"]}</code>')
            + "</tr>\n"
        )
    if not no_data_rows:
        no_data_rows = f'<tr><td colspan="4" style="padding:10px 12px;color:{c["subtext"]}"><em>(none)</em></td></tr>'

    # ── Section 3: Unsupported platforms ─────────────────────────────────────
    unsup = [m for m in metrics_list if m["status"] == "UNSUPPORTED"]
    unsup_rows = ""
    for m in sorted(unsup, key=lambda x: x["place"]):
        note_html = m["notes"].splitlines()[0][:120] if m["notes"] else ""
        unsup_rows += (
            f'<tr style="border-bottom:1px solid {c["border"]}">'
            + _td(f'<strong>{m["place"]}</strong>')
            + _td(f'<span style="font-size:11px;color:{c["subtext"]}">{note_html}</span>')
            + "</tr>\n"
        )
    if not unsup_rows:
        unsup_rows = f'<tr><td colspan="2" style="padding:10px 12px;color:{c["subtext"]}"><em>(none)</em></td></tr>'

    # ── Section 4: Stale data ─────────────────────────────────────────────────
    stale_list = [m for m in metrics_list if m["status"] == "STALE"]
    stale_rows = ""
    for m in sorted(stale_list, key=lambda x: -(x["days_since_last"] or 0)):
        days_str = str(m["days_since_last"]) if m["days_since_last"] is not None else "?"
        stale_rows += (
            f'<tr style="border-bottom:1px solid {c["border"]}">'
            + _td(f'<strong>{m["place"]}</strong>')
            + _td(str(m["record_count"]), align="right")
            + _td(_fmt_date(m["date_max"]))
            + _td(days_str, align="right",
                  style=f"font-weight:bold;color:{c['badge_stale']}")
            + "</tr>\n"
        )
    if not stale_rows:
        stale_rows = f'<tr><td colspan="4" style="padding:10px 12px;color:{c["subtext"]}"><em>(none)</em></td></tr>'

    # ── Section 5: Active coverage ────────────────────────────────────────────
    active_list = [m for m in metrics_list if m["status"] in ("ACTIVE", "RICH")]
    active_rows = ""
    for m in sorted(active_list, key=lambda x: (-x["record_count"], x["place"])):
        date_rng = _date_range(m["date_min"], m["date_max"])
        asset_str = ", ".join(m["asset_types"][:4]) if m["asset_types"] else "—"
        active_rows += (
            f'<tr style="border-bottom:1px solid {c["border"]}">'
            + _td(f'<strong>{m["place"]}</strong><br>'
                  f'<span style="font-size:11px;color:{c["subtext"]}">{m["level"]}</span>')
            + _td(_badge(m["status"]))
            + _td(str(m["record_count"]), align="right")
            + _td(f'<span style="font-size:11px">{date_rng}</span>')
            + _td(str(m["extracted_count"]) if m["extracted_count"] else
                  f'<span style="color:{c["subtext"]}">0</span>', align="right")
            + _td(str(m["body_count"]), align="right")
            + _td(f'<span style="font-size:10px;color:{c["subtext"]}">{asset_str}</span>')
            + "</tr>\n"
        )
    if not active_rows:
        active_rows = (
            f'<tr><td colspan="7" style="padding:10px 12px;color:{c["subtext"]}">'
            f'<em>(none — run scrapers first)</em></td></tr>'
        )

    # ── Section 6: Data quality ───────────────────────────────────────────────
    no_extract = [
        m for m in metrics_list
        if m["status"] in ("ACTIVE", "RICH", "STALE") and m["extracted_count"] == 0
    ]
    few_records = [
        m for m in metrics_list
        if m["record_count"] > 0 and m["record_count"] < 10
    ]
    no_tags_list = [
        m for m in metrics_list
        if m["record_count"] > 0 and not m["has_tags"]
    ]

    def _quality_rows(items: list[dict], cols: list[tuple[str, str]]) -> str:
        if not items:
            return (
                f'<tr><td colspan="{len(cols)}" style="padding:8px 12px;'
                f'color:{c["subtext"]}"><em>(none)</em></td></tr>'
            )
        rows = ""
        for m in items:
            rows += f'<tr style="border-bottom:1px solid {c["border"]}">'
            for field, align in cols:
                val = m.get(field, "")
                rows += _td(str(val) if val is not None else "—", align=align)
            rows += "</tr>\n"
        return rows

    no_ext_rows = _quality_rows(
        sorted(no_extract, key=lambda x: x["place"]),
        [("place", "left"), ("level", "left"), ("record_count", "right"), ("platform", "left")],
    )
    few_rec_rows = _quality_rows(
        sorted(few_records, key=lambda x: x["record_count"]),
        [("place", "left"), ("level", "left"), ("record_count", "right"), ("platform", "left")],
    )
    no_tags_rows = _quality_rows(
        sorted(no_tags_list, key=lambda x: x["place"]),
        [("place", "left"), ("level", "left"), ("record_count", "right"), ("platform", "left")],
    )

    # ── Full HTML ─────────────────────────────────────────────────────────────
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Coverage Dashboard — {today_str}</title>
<style>
  details summary {{ cursor:pointer; user-select:none; }}
  details summary:hover {{ opacity:0.8; }}
  details[open] summary {{ margin-bottom:8px; }}
  table {{ border-collapse:collapse; width:100%; }}
  th {{ background:{c["cat_bg"]}; }}
</style>
</head>
<body style="margin:0;padding:0;background:#e8edf5;font-family:Georgia,serif">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#e8edf5">
<tr><td align="center" style="padding:24px 12px">
<table width="860" cellpadding="0" cellspacing="0"
    style="background:#ffffff;border-radius:8px;overflow:hidden;max-width:860px;width:100%">

  <!-- Header -->
  <tr>
    <td style="background:{c["header_bg"]};padding:28px 32px">
      <div style="font-family:Helvetica,Arial,sans-serif;color:{c["header_text"]};
          font-size:26px;font-weight:bold">Registry Coverage Dashboard</div>
      <div style="color:#a0b8d8;font-size:13px;margin-top:4px">
          OpenCommunity — Michigan scraper health &mdash; stale threshold: &gt;{stale_days} days
      </div>
    </td>
  </tr>

  <tr>
    <td style="background:{c["cat_bg"]};padding:8px 32px;
        border-bottom:1px solid {c["border"]}">
      <span style="font-size:12px;color:{c["subtext"]};
          font-family:Helvetica,Arial,sans-serif">Generated {today_str}</span>
    </td>
  </tr>

  <tr><td style="padding:24px 32px">

    <!-- Stat cards -->
    <table cellpadding="4" cellspacing="4" style="width:100%;border-collapse:separate">
      <tr>{stat_cards}</tr>
    </table>

    <!-- Section 2: No data -->
    {_section_header(f"No Data &mdash; Needs Attention ({len(no_data)} bodies)", c)}
    <details open>
      <summary style="font-size:12px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif">
        Scrapers not yet run or producing zero records
      </summary>
      <table>
        <tr>{_th("Place")}{_th("Platform")}{_th("Notes")}{_th("Expected file path")}</tr>
        {no_data_rows}
      </table>
    </details>

    <!-- Section 3: Unsupported -->
    {_section_header(f"Unsupported Platforms ({len(unsup)} bodies)", c)}
    <details>
      <summary style="font-size:12px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif">
        Platforms requiring custom work before scraping is possible
      </summary>
      <table>
        <tr>{_th("Place")}{_th("Notes")}</tr>
        {unsup_rows}
      </table>
    </details>

    <!-- Section 4: Stale -->
    {_section_header(f"Stale Data ({len(stale_list)} bodies)", c)}
    <details>
      <summary style="font-size:12px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif">
        Bodies with records but last record older than {stale_days} days
      </summary>
      <table>
        <tr>{_th("Place")}{_th("Records", "right")}{_th("Last record")}{_th("Days old", "right")}</tr>
        {stale_rows}
      </table>
    </details>

    <!-- Section 5: Active coverage -->
    {_section_header(f"Active Coverage ({len(active_list)} bodies)", c)}
    <details open>
      <summary style="font-size:12px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif">
        Bodies with recent records (within {stale_days} days)
      </summary>
      <table>
        <tr>
          {_th("Place / Level")}
          {_th("Status")}
          {_th("Records", "right")}
          {_th("Date range")}
          {_th("Extracted", "right")}
          {_th("Bodies", "right")}
          {_th("Asset types")}
        </tr>
        {active_rows}
      </table>
    </details>

    <!-- Section 6: Data quality -->
    {_section_header("Data Quality Opportunities", c)}

    <p style="font-size:13px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif;margin:0 0 8px">
      PDF extraction not yet run <strong>({len(no_extract)} bodies)</strong>
    </p>
    <details>
      <summary style="font-size:12px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif;margin-bottom:8px">
        Run <code>python -m extract.pdf_extract --segment-dir &lt;dir&gt;</code> to populate extracted content
      </summary>
      <table>
        <tr>{_th("Place")}{_th("Level")}{_th("Records", "right")}{_th("Platform")}</tr>
        {no_ext_rows}
      </table>
    </details>

    <p style="font-size:13px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif;margin:16px 0 8px">
      Possibly under-scraped — fewer than 10 records <strong>({len(few_records)} bodies)</strong>
    </p>
    <details>
      <summary style="font-size:12px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif;margin-bottom:8px">
        May indicate a scraper issue or a genuinely low-volume body
      </summary>
      <table>
        <tr>{_th("Place")}{_th("Level")}{_th("Records", "right")}{_th("Platform")}</tr>
        {few_rec_rows}
      </table>
    </details>

    <p style="font-size:13px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif;margin:16px 0 8px">
      Records present but no tags <strong>({len(no_tags_list)} bodies)</strong>
    </p>
    <details>
      <summary style="font-size:12px;color:{c['subtext']};font-family:Helvetica,Arial,sans-serif;margin-bottom:8px">
        Tagging enriches filtering and story signal detection
      </summary>
      <table>
        <tr>{_th("Place")}{_th("Level")}{_th("Records", "right")}{_th("Platform")}</tr>
        {no_tags_rows}
      </table>
    </details>

  </td></tr>

  <!-- Footer -->
  <tr>
    <td style="background:{c["light_bg"]};padding:16px 32px;
        border-top:1px solid {c["border"]}">
      <p style="margin:0;font-size:11px;color:{c["subtext"]};
          font-family:Helvetica,Arial,sans-serif">
        Generated by OpenCommunity &mdash; {footer_str}<br>
        Coverage data sourced from scraped government meeting records.
        RICH = active + has extracted content. ACTIVE = records within {stale_days} days.
      </p>
    </td>
  </tr>

</table>
</td></tr>
</table>
</body>
</html>"""


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="OpenCommunity registry coverage dashboard",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi
  %(prog)s --segment-dir output/mi --registry registry/michigan.yaml
  %(prog)s --segment-dir output/mi --format html --output reports/coverage.html
  %(prog)s --segment-dir output/mi --stale-days 30
        """,
    )
    parser.add_argument(
        "--segment-dir", dest="segment_dir", required=True,
        help="Segment directory root (e.g. output/mi)",
    )
    parser.add_argument(
        "--registry", default=_DEFAULT_REGISTRY,
        help=f"Registry YAML file (default: {_DEFAULT_REGISTRY})",
    )
    parser.add_argument(
        "--stale-days", dest="stale_days", type=int, default=_DEFAULT_STALE_DAYS,
        help=f"Days without new records before marking STALE (default: {_DEFAULT_STALE_DAYS})",
    )
    parser.add_argument(
        "--format", choices=["text", "html"], default="text",
        help="Output format (default: text)",
    )
    parser.add_argument(
        "--output", "-o", default=None,
        help="Output file path (default: stdout)",
    )
    args = parser.parse_args()

    segment_dir  = Path(args.segment_dir)
    registry_path = Path(args.registry)
    today = date.today()

    if not segment_dir.exists():
        log.warning("Segment directory does not exist: %s — proceeding with empty state", segment_dir)

    entries = _load_registry(registry_path)
    if not entries:
        print(
            f"No registry entries found in {registry_path}.\n"
            "Check the path and YAML structure.",
            file=sys.stderr,
        )
        return 1

    metrics_list: list[dict] = []
    for entry in entries:
        if not entry.get("org_slug") or not entry.get("level"):
            log.warning("Skipping registry entry missing org_slug or level: %s", entry.get("name"))
            continue
        metrics = _compute_org_metrics(entry, segment_dir, args.stale_days, today)
        metrics_list.append(metrics)

    if not metrics_list:
        print("No valid registry entries to report on.", file=sys.stderr)
        return 1

    if args.format == "html":
        content = format_html(metrics_list, stale_days=args.stale_days)
    else:
        content = format_text(metrics_list, stale_days=args.stale_days)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"Written → {out_path}", file=sys.stderr)
    else:
        print(content)

    return 0


if __name__ == "__main__":
    sys.exit(main())
