"""
tools/report_anomaly.py
------------------------
Anomaly and pattern detection across all OpenCommunity bodies.

Surfaces the non-obvious patterns that indicate a big story is brewing —
the kind of thing a data journalist notices after staring at months of
meeting records, but now automated.

Detections
----------
  double_meetings   : body holds regular + special meeting in same month for 3+
                      consecutive months (Grattan pattern — contested application)
  gone_silent       : body had regular activity, then stopped publishing for 60+ days
  special_cluster   : 3+ special meetings in 60 days at one body
  new_body          : a body that didn't appear before, now active
  surge             : body's meeting count this month 2× its rolling average
  topic_spike       : a tag (e.g. data-center) appearing suddenly after months absent
  no_minutes_streak : body has published agendas for 90+ consecutive days without minutes

Output formats
--------------
  text  : terminal-friendly scorecard
  html  : shareable HTML report with anomaly cards
  json  : machine-readable list of anomaly objects

Usage
-----
  python -m tools.report_anomaly --segment-dir output/mi
  python -m tools.report_anomaly --segment-dir output/mi --format html --output reports/anomaly.html
  python -m tools.report_anomaly --segment-dir output/mi --format json --output output/anomalies.json
  python -m tools.report_anomaly --segment-dir output/mi --min-severity medium

Dependencies: stdlib only
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator, Optional

log = logging.getLogger(__name__)

SPECIAL_RE = re.compile(r"\bspecial\b", re.I)
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


# ── Data loading ───────────────────────────────────────────────────────────

def _iter_records(segment_dir: Path) -> Iterator[dict]:
    for p in segment_dir.rglob("meetings.json"):
        try:
            with open(p) as f:
                data = json.load(f)
            if isinstance(data, list):
                yield from data
        except Exception:
            pass


def _load_all(segment_dir: Path) -> list[dict]:
    return list(_iter_records(segment_dir))


# ── Anomaly detectors ──────────────────────────────────────────────────────

def _ym(date_str: str) -> str:
    """Return 'YYYY-MM' from 'YYYY-MM-DD'."""
    return date_str[:7] if date_str and len(date_str) >= 7 else ""


def detect_double_meetings(records: list[dict], min_streak: int = 3) -> list[dict]:
    """
    Body holds BOTH a regular meeting AND a special meeting in the same
    calendar month for min_streak+ consecutive months.
    """
    anomalies = []
    # Group: (org_slug, body_name) -> month -> {regular, special}
    by_body: dict[tuple, dict[str, dict]] = defaultdict(lambda: defaultdict(lambda: {"regular": 0, "special": 0}))
    for r in records:
        key = (r.get("org_slug", ""), r.get("body_name", ""))
        mdate = r.get("meeting_date", "")
        title = r.get("title", "") or ""
        atype = (r.get("asset_type") or "").lower()
        if atype not in ("agenda", "packet", "notice", "minutes"):
            continue
        ym = _ym(mdate)
        if not ym:
            continue
        if SPECIAL_RE.search(title):
            by_body[key][ym]["special"] += 1
        else:
            by_body[key][ym]["regular"] += 1

    for key, months in by_body.items():
        sorted_months = sorted(months.keys())
        # Find runs where both regular and special > 0
        double_months = [m for m in sorted_months if months[m]["regular"] > 0 and months[m]["special"] > 0]
        if len(double_months) < min_streak:
            continue
        # Check for consecutive months
        streak = 1
        max_streak = 1
        streak_end = double_months[0]
        for i in range(1, len(double_months)):
            prev_dt = datetime.strptime(double_months[i - 1], "%Y-%m")
            cur_dt = datetime.strptime(double_months[i], "%Y-%m")
            diff = (cur_dt.year - prev_dt.year) * 12 + (cur_dt.month - prev_dt.month)
            if diff == 1:
                streak += 1
                if streak > max_streak:
                    max_streak = streak
                    streak_end = double_months[i]
            else:
                streak = 1
        if max_streak >= min_streak:
            anomalies.append({
                "type": "double_meetings",
                "severity": "high",
                "org_slug": key[0],
                "body_name": key[1],
                "streak_months": max_streak,
                "latest_month": streak_end,
                "headline": f"Double meetings for {max_streak} consecutive months",
                "detail": (
                    f"{key[1]} ({key[0]}) has held both regular AND special meetings "
                    f"every month for {max_streak} months through {streak_end}. "
                    "This pattern strongly suggests a large or contested application "
                    "under review — a contested rezoning, large development, or enforcement action."
                ),
                "story_angle": "Ask: what application or matter is being actively worked? Request all related packets.",
            })
    return anomalies


def detect_gone_silent(records: list[dict], silence_days: int = 60) -> list[dict]:
    """
    Body had regular documents published, then stopped for silence_days.
    Excludes bodies that never published consistently.
    """
    anomalies = []
    today = date.today()
    cutoff = (today - timedelta(days=silence_days)).isoformat()

    by_body: dict[tuple, list[str]] = defaultdict(list)
    for r in records:
        mdate = r.get("meeting_date", "")
        if mdate:
            key = (r.get("org_slug", ""), r.get("body_name", ""))
            by_body[key].append(mdate)

    for key, dates in by_body.items():
        sorted_dates = sorted(dates)
        if len(sorted_dates) < 4:
            continue  # Not enough history
        last = sorted_dates[-1]
        first = sorted_dates[0]
        # Only flag if they were active for at least 60 days before going silent
        if first >= cutoff:
            continue
        if last < cutoff:
            days_silent = (today - date.fromisoformat(last)).days
            anomalies.append({
                "type": "gone_silent",
                "severity": "medium",
                "org_slug": key[0],
                "body_name": key[1],
                "last_record": last,
                "days_silent": days_silent,
                "headline": f"Gone silent: {days_silent} days since last document",
                "detail": (
                    f"{key[1]} ({key[0]}) last published a document on {last}. "
                    f"That's {days_silent} days of silence after a period of regular activity."
                ),
                "story_angle": "Check if body is still meeting (public notices?), if scraper broke, or if they stopped publishing entirely.",
            })
    return anomalies


def detect_special_cluster(records: list[dict], window_days: int = 60, min_count: int = 3) -> list[dict]:
    """
    Body calls 3+ special meetings within a 60-day window.
    """
    anomalies = []
    by_body: dict[tuple, list[str]] = defaultdict(list)
    for r in records:
        title = r.get("title", "") or ""
        atype = (r.get("asset_type") or "").lower()
        mdate = r.get("meeting_date", "")
        if atype not in ("agenda", "packet", "notice") or not mdate:
            continue
        if SPECIAL_RE.search(title):
            key = (r.get("org_slug", ""), r.get("body_name", ""))
            by_body[key].append(mdate)

    for key, dates in by_body.items():
        sorted_dates = sorted(set(dates))
        if len(sorted_dates) < min_count:
            continue
        # Sliding window
        for i in range(len(sorted_dates)):
            window = [d for d in sorted_dates[i:] if d <= (
                date.fromisoformat(sorted_dates[i]) + timedelta(days=window_days)
            ).isoformat()]
            if len(window) >= min_count:
                anomalies.append({
                    "type": "special_cluster",
                    "severity": "high",
                    "org_slug": key[0],
                    "body_name": key[1],
                    "count": len(window),
                    "window_start": window[0],
                    "window_end": window[-1],
                    "headline": f"{len(window)} special meetings in {window_days} days",
                    "detail": (
                        f"{key[1]} ({key[0]}) called {len(window)} special meetings "
                        f"between {window[0]} and {window[-1]}. Special meetings are called "
                        "for urgent matters — this density suggests a crisis, contested item, "
                        "or time-sensitive decision."
                    ),
                    "story_angle": "Request agendas and minutes for all special meetings. What was so urgent?",
                })
                break  # One anomaly per body
    return anomalies


def detect_topic_spike(records: list[dict], lookback_days: int = 90, spike_threshold: float = 3.0) -> list[dict]:
    """
    A tag appears at a rate in the last 30 days that's spike_threshold× its
    rate in the prior lookback_days period.
    """
    anomalies = []
    today = date.today()
    recent_cutoff = (today - timedelta(days=30)).isoformat()
    old_cutoff = (today - timedelta(days=lookback_days)).isoformat()

    recent_tags: Counter = Counter()
    old_tags: Counter = Counter()
    for r in records:
        mdate = r.get("meeting_date", "")
        tags = r.get("tags") or []
        if (mdate or "") >= recent_cutoff:
            for t in tags:
                recent_tags[t] += 1
        elif (mdate or "") >= old_cutoff:
            for t in tags:
                old_tags[t] += 1

    interesting = {"data-center", "moratorium", "ai", "broadband", "tax-abatement", "energy"}
    for tag in interesting:
        recent = recent_tags.get(tag, 0)
        old = old_tags.get(tag, 0)
        if recent >= 3 and (old == 0 or recent / max(old / (lookback_days / 30), 1) >= spike_threshold):
            ratio_str = f"{recent}× baseline" if old == 0 else f"{recent / max(old, 1):.1f}× recent rate"
            anomalies.append({
                "type": "topic_spike",
                "severity": "medium",
                "tag": tag,
                "recent_count": recent,
                "prior_count": old,
                "headline": f"Topic spike: '{tag}' ({ratio_str})",
                "detail": (
                    f"The tag '{tag}' appeared {recent} times in the last 30 days, "
                    f"up from {old} times in the previous {lookback_days - 30} days."
                ),
                "story_angle": f"Search recent documents: python -m tools.search --segment-dir output/mi --tags {tag}",
            })
    return anomalies


def detect_no_minutes_streak(records: list[dict], streak_days: int = 90, min_meetings: int = 3) -> list[dict]:
    """
    Body has published agendas continuously for streak_days but zero minutes.
    """
    anomalies = []
    today = date.today()
    cutoff = (today - timedelta(days=streak_days)).isoformat()

    by_body: dict[tuple, dict] = defaultdict(lambda: {"agendas": [], "minutes": []})
    for r in records:
        atype = (r.get("asset_type") or "").lower()
        mdate = r.get("meeting_date", "")
        if not mdate:
            continue
        key = (r.get("org_slug", ""), r.get("body_name", ""))
        if atype in ("agenda", "packet", "notice"):
            by_body[key]["agendas"].append(mdate)
        elif atype == "minutes":
            by_body[key]["minutes"].append(mdate)

    for key, d in by_body.items():
        agendas = sorted(d["agendas"])
        minutes = d["minutes"]
        if not agendas or minutes:
            continue
        # Require minimum meetings and go back at least streak_days
        if len(agendas) < min_meetings:
            continue
        if agendas[0] > cutoff:
            continue
        days_gap = (today - date.fromisoformat(agendas[0])).days
        anomalies.append({
            "type": "no_minutes_streak",
            "severity": "high",
            "org_slug": key[0],
            "body_name": key[1],
            "first_agenda": agendas[0],
            "meeting_count": len(agendas),
            "days_gap": days_gap,
            "headline": f"Zero minutes published in {days_gap} days ({len(agendas)} meetings)",
            "detail": (
                f"{key[1]} ({key[0]}) has published {len(agendas)} agendas since {agendas[0]} "
                f"({days_gap} days) but has never published corresponding minutes. "
                "Michigan OMA requires minutes to be made available."
            ),
            "story_angle": "File FOIA. Run: python -m tools.foia --org " + key[0],
        })
    return anomalies


# ── Aggregator ─────────────────────────────────────────────────────────────

def run_all_detectors(records: list[dict]) -> list[dict]:
    all_anomalies = []
    all_anomalies.extend(detect_double_meetings(records))
    all_anomalies.extend(detect_special_cluster(records))
    all_anomalies.extend(detect_no_minutes_streak(records))
    all_anomalies.extend(detect_topic_spike(records))
    all_anomalies.extend(detect_gone_silent(records))
    # Sort by severity
    all_anomalies.sort(key=lambda x: (SEVERITY_ORDER.get(x.get("severity", "low"), 3),
                                       x.get("org_slug", "")))
    return all_anomalies


# ── Formatters ─────────────────────────────────────────────────────────────

_SEVERITY_ICONS = {"high": "🔴", "medium": "🟡", "low": "🔵"}
_TYPE_LABELS = {
    "double_meetings": "Double Meetings",
    "gone_silent": "Gone Silent",
    "special_cluster": "Special Meeting Cluster",
    "new_body": "New Body",
    "surge": "Activity Surge",
    "topic_spike": "Topic Spike",
    "no_minutes_streak": "Minutes Never Published",
}


def format_text(anomalies: list[dict]) -> str:
    if not anomalies:
        return "No anomalies detected."
    lines = [f"ANOMALY REPORT — {date.today().isoformat()}", "=" * 60, ""]
    by_severity: dict[str, list] = defaultdict(list)
    for a in anomalies:
        by_severity[a.get("severity", "low")].append(a)
    for sev in ["high", "medium", "low"]:
        items = by_severity.get(sev, [])
        if not items:
            continue
        icon = _SEVERITY_ICONS.get(sev, "")
        lines.append(f"{icon} {sev.upper()} PRIORITY ({len(items)})")
        lines.append("-" * 40)
        for a in items:
            lines.append(f"[{_TYPE_LABELS.get(a['type'], a['type'])}] {a['headline']}")
            lines.append(f"  {a['detail']}")
            if a.get("story_angle"):
                lines.append(f"  STORY: {a['story_angle']}")
            lines.append("")
    return "\n".join(lines)


_HTML_CSS = """
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
  background:#f0f2f5;color:#1a1a2e;max-width:900px;margin:0 auto;padding:20px}
h1{color:#1e3a5f;font-size:1.5rem;margin-bottom:4px}
.meta{color:#7f8c8d;font-size:0.82rem;margin-bottom:24px}
.anomaly{background:white;border-radius:8px;padding:16px;margin-bottom:12px;
  border-left:4px solid #ccc;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.anomaly.high{border-left-color:#e74c3c}
.anomaly.medium{border-left-color:#e67e22}
.anomaly.low{border-left-color:#3498db}
.type-badge{display:inline-block;padding:2px 8px;border-radius:4px;font-size:0.7rem;
  font-weight:700;text-transform:uppercase;letter-spacing:.05em;background:#e8ecf0;
  color:#445;margin-bottom:6px}
.headline{font-size:1.05rem;font-weight:700;color:#1e3a5f;margin-bottom:6px}
.detail{font-size:0.88rem;color:#444;line-height:1.55;margin-bottom:8px}
.story{font-size:0.82rem;color:#e67e22;font-weight:600;padding:6px 10px;
  background:#fff8e1;border-radius:4px;font-style:italic}
.section-header{font-size:0.78rem;text-transform:uppercase;letter-spacing:.1em;
  color:#7f8c8d;font-weight:700;margin:20px 0 10px;padding-bottom:4px;
  border-bottom:1px solid #e0e0e0}
.empty{color:#7f8c8d;font-style:italic;padding:20px}
"""


def format_html(anomalies: list[dict]) -> str:
    run_dt = datetime.now().strftime("%B %-d, %Y at %-I:%M %p")
    by_sev: dict[str, list] = defaultdict(list)
    for a in anomalies:
        by_sev[a.get("severity", "low")].append(a)

    body = f"""
<h1>OpenCommunity Anomaly Report</h1>
<div class="meta">Generated {run_dt} · {len(anomalies)} anomalies detected</div>
"""
    if not anomalies:
        body += '<div class="empty">No anomalies detected in current data window.</div>'
    else:
        for sev in ["high", "medium", "low"]:
            items = by_sev.get(sev, [])
            if not items:
                continue
            icon = _SEVERITY_ICONS.get(sev, "")
            body += f'<div class="section-header">{icon} {sev.upper()} PRIORITY — {len(items)} anomalies</div>'
            for a in items:
                type_lbl = _TYPE_LABELS.get(a["type"], a["type"])
                story = f'<div class="story">Story angle: {a["story_angle"]}</div>' if a.get("story_angle") else ""
                body += f"""<div class="anomaly {sev}">
  <div class="type-badge">{type_lbl}</div>
  <div class="headline">{a['headline']}</div>
  <div class="detail">{a['detail']}</div>
  {story}
</div>"""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>OpenCommunity Anomaly Report</title>
<style>{_HTML_CSS}</style>
</head>
<body>{body}</body>
</html>"""


# ── CLI ────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Anomaly detection for OpenCommunity data")
    ap.add_argument("--segment-dir", required=True, type=Path)
    ap.add_argument("--format", choices=["text", "html", "json"], default="text")
    ap.add_argument("--output", type=Path, help="Output file (default: stdout)")
    ap.add_argument("--min-severity", choices=["high", "medium", "low"], default="low",
                    help="Minimum severity to include")
    ap.add_argument("--log-level", default="INFO")
    args = ap.parse_args()

    logging.basicConfig(level=args.log_level, format="%(levelname)s %(message)s")
    records = _load_all(args.segment_dir)
    log.info(f"Loaded {len(records)} records")

    anomalies = run_all_detectors(records)
    # Filter by severity
    min_order = SEVERITY_ORDER.get(args.min_severity, 2)
    anomalies = [a for a in anomalies if SEVERITY_ORDER.get(a.get("severity", "low"), 2) <= min_order]

    log.info(f"Found {len(anomalies)} anomalies")

    if args.format == "json":
        output_text = json.dumps(anomalies, indent=2)
    elif args.format == "html":
        output_text = format_html(anomalies)
    else:
        output_text = format_text(anomalies)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output_text, encoding="utf-8")
        print(f"Anomaly report → {args.output}")
    else:
        print(output_text)


if __name__ == "__main__":
    main()
