"""
tools/dashboard.py
------------------
Single-page HTML editorial dashboard for the debatable newsroom.

Aggregates all OpenCommunity data into one page that non-technical
collaborators can open directly in their browser. No server required.

Panels
------
  1. Coverage overview — total records, bodies, date range
  2. Transparency scorecard — grade distribution, Grade F bodies
  3. Upcoming meetings — next 7 days with notable tags
  4. Notable items — highest alert_score items from recent scrape
  5. Topic heatmap — tag frequency across bodies
  6. Quick links — links to all other HTML reports
  7. Story leads — pre-written angles from anomaly detection

Usage
-----
  python -m tools.dashboard --segment-dir output/mi --output reports/dashboard.html
  python -m tools.dashboard --segment-dir output/mi --output reports/dashboard.html --days 7
  python -m tools.dashboard --segment-dir output/mi --output reports/dashboard.html --since 30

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
from typing import Optional

log = logging.getLogger(__name__)

# ── Tag display config ─────────────────────────────────────────────────────
TAG_LABELS = {
    "data-center": "Data Center",
    "moratorium": "Moratorium",
    "ai": "AI / Tech",
    "broadband": "Broadband",
    "tax-abatement": "Tax Abatement",
    "energy": "Energy",
    "housing": "Housing",
    "environment": "Environment",
    "budget": "Budget",
    "public-safety": "Public Safety",
    "zoning": "Zoning",
    "development": "Development",
    "transportation": "Transportation",
    "water": "Water",
    "parks": "Parks",
}

TAG_COLORS = {
    "data-center": "#e74c3c",
    "moratorium": "#c0392b",
    "ai": "#9b59b6",
    "broadband": "#2980b9",
    "tax-abatement": "#e67e22",
    "energy": "#f39c12",
    "housing": "#27ae60",
    "environment": "#16a085",
    "budget": "#2c3e50",
    "public-safety": "#d35400",
    "zoning": "#7f8c8d",
    "development": "#1abc9c",
}

# ── Data loading ───────────────────────────────────────────────────────────

def _iter_records(segment_dir: Path):
    for meetings_file in segment_dir.rglob("meetings.json"):
        try:
            with open(meetings_file) as f:
                records = json.load(f)
            if isinstance(records, list):
                yield from records
        except Exception:
            pass


def _load_all(segment_dir: Path, since_days: int = 90) -> list[dict]:
    cutoff = (date.today() - timedelta(days=since_days)).isoformat()
    records = []
    for r in _iter_records(segment_dir):
        if (r.get("meeting_date") or "") >= cutoff:
            records.append(r)
    return records


def _load_transparency_data(segment_dir: Path) -> dict:
    """Recompute transparency grades inline (mirrors report_transparency logic)."""
    MIN_AGE = 45
    cutoff_str = (date.today() - timedelta(days=MIN_AGE)).isoformat()
    SPECIAL_RE = re.compile(r"\bspecial\b", re.I)

    from collections import defaultdict
    by_org: dict[str, dict] = defaultdict(lambda: {
        "agendas": set(), "minutes": set(), "open": [], "special_no_min": []
    })

    for r in _iter_records(segment_dir):
        key = (r.get("org_slug", ""), r.get("body_name", ""))
        atype = (r.get("asset_type") or "").lower()
        mdate = r.get("meeting_date") or ""
        if atype in ("agenda", "packet", "notice") and mdate:
            by_org[key]["agendas"].add(mdate)
        elif atype == "minutes" and mdate:
            by_org[key]["minutes"].add(mdate)

    results = {}
    for key, d in by_org.items():
        agendas = d["agendas"]
        minutes = d["minutes"]
        open_dates = agendas - minutes
        old_open = {dt for dt in open_dates if dt and dt < cutoff_str}
        coverage = len(minutes) / len(agendas) if agendas else 0.0
        if coverage >= 0.85 and not old_open:
            grade = "A"
        elif coverage >= 0.70:
            grade = "B"
        elif coverage >= 0.50:
            grade = "C"
        elif coverage >= 0.30:
            grade = "D"
        else:
            grade = "F"
        results[key] = {
            "org_slug": key[0],
            "body_name": key[1],
            "agendas": len(agendas),
            "minutes": len(minutes),
            "open": len(old_open),
            "coverage": coverage,
            "grade": grade,
        }
    return results


# ── HTML generation ────────────────────────────────────────────────────────

_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
       background: #f0f2f5; color: #1a1a2e; line-height: 1.5; }
.topbar { background: #1e3a5f; color: white; padding: 14px 24px;
          display: flex; align-items: center; justify-content: space-between; }
.topbar h1 { font-size: 1.4rem; font-weight: 700; letter-spacing: -0.5px; }
.topbar .meta { font-size: 0.82rem; opacity: 0.75; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
        gap: 16px; padding: 20px; max-width: 1400px; margin: 0 auto; }
.card { background: white; border-radius: 10px; padding: 18px;
        box-shadow: 0 1px 4px rgba(0,0,0,.1); }
.card h2 { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.08em;
           color: #7f8c8d; margin-bottom: 12px; }
.card.wide { grid-column: 1 / -1; }
.card.half { grid-column: span 2; }
.stat-row { display: flex; gap: 16px; flex-wrap: wrap; }
.stat { flex: 1; min-width: 90px; background: #f8f9fa; border-radius: 8px;
        padding: 12px; text-align: center; }
.stat .n { font-size: 2rem; font-weight: 700; color: #1e3a5f; line-height: 1; }
.stat .label { font-size: 0.72rem; color: #7f8c8d; margin-top: 4px; }
.grade-badge { display: inline-block; padding: 2px 8px; border-radius: 4px;
               font-weight: 700; font-size: 0.82rem; }
.grade-A { background: #d5f5e3; color: #1e8449; }
.grade-B { background: #d6eaf8; color: #1a5276; }
.grade-C { background: #fdebd0; color: #784212; }
.grade-D { background: #fadbd8; color: #922b21; }
.grade-F { background: #fdedec; color: #c0392b; border: 1px solid #e74c3c; }
.item { padding: 9px 0; border-bottom: 1px solid #f0f2f5; font-size: 0.88rem; }
.item:last-child { border-bottom: none; }
.item .place { font-weight: 600; color: #1e3a5f; }
.item .title { color: #555; margin-top: 2px; }
.item .tags { margin-top: 4px; display: flex; flex-wrap: wrap; gap: 4px; }
.tag { display: inline-block; padding: 1px 6px; border-radius: 3px;
       font-size: 0.7rem; font-weight: 600; background: #e8ecf0; color: #445; }
.tag-hot { background: #fde8e8; color: #c0392b; }
.tag-warm { background: #fef3cd; color: #856404; }
.score-bar { height: 4px; background: #e8ecf0; border-radius: 2px; margin-top: 6px; }
.score-fill { height: 100%; border-radius: 2px; background: #1e3a5f; }
.heatmap { width: 100%; border-collapse: collapse; font-size: 0.75rem; }
.heatmap th { padding: 4px 6px; text-align: left; color: #7f8c8d; font-weight: 600; }
.heatmap td { padding: 3px 6px; }
.hm-cell { display: inline-block; width: 20px; height: 18px; border-radius: 3px;
           text-align: center; line-height: 18px; font-size: 0.65rem; color: white; font-weight: 700; }
.links-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 8px; }
.link-card { display: block; padding: 10px 12px; border-radius: 6px; text-decoration: none;
             background: #f0f4f8; color: #1e3a5f; font-size: 0.84rem; font-weight: 600;
             border: 1px solid #d8e2ef; transition: background .15s; }
.link-card:hover { background: #dce8f5; }
.link-card .desc { font-size: 0.72rem; color: #7f8c8d; font-weight: 400; margin-top: 2px; }
.meeting-date { display: inline-block; width: 80px; font-size: 0.78rem;
                color: #7f8c8d; flex-shrink: 0; }
.meeting-row { display: flex; align-items: flex-start; gap: 8px;
               padding: 6px 0; border-bottom: 1px solid #f0f2f5; font-size: 0.86rem; }
.meeting-row:last-child { border-bottom: none; }
.tonight { background: #fff8e1; border-radius: 4px; padding: 2px 6px;
           font-size: 0.7rem; font-weight: 700; color: #e67e22; }
.story-lead { padding: 10px 12px; border-left: 3px solid #1e3a5f;
              background: #f8f9fa; border-radius: 0 6px 6px 0; margin-bottom: 8px; }
.story-lead .headline { font-weight: 700; color: #1e3a5f; font-size: 0.92rem; }
.story-lead .angle { font-size: 0.82rem; color: #555; margin-top: 4px; }
.story-lead .action { font-size: 0.78rem; color: #e67e22; font-weight: 600; margin-top: 4px; }
.footer { text-align: center; font-size: 0.75rem; color: #aaa;
          padding: 20px; max-width: 1400px; margin: 0 auto; }
"""

def _hm_color(count: int, mx: int) -> str:
    if mx == 0 or count == 0:
        return "#e8ecf0"
    intensity = min(count / mx, 1.0)
    r = int(30 + (200 - 30) * (1 - intensity))
    g = int(58 + (220 - 58) * (1 - intensity))
    b = int(95 + (240 - 95) * (1 - intensity))
    return f"rgb({r},{g},{b})"


def _tag_class(tag: str) -> str:
    hot = {"data-center", "moratorium", "ai", "broadband", "tax-abatement"}
    warm = {"energy", "housing", "zoning", "development"}
    if tag in hot:
        return "tag tag-hot"
    if tag in warm:
        return "tag tag-warm"
    return "tag"


def _fmt_date(d: str) -> str:
    try:
        dt = datetime.strptime(d, "%Y-%m-%d")
        return dt.strftime("%b %-d")
    except Exception:
        return d


def _is_tonight(d: str) -> bool:
    return d == date.today().isoformat()


def _is_tomorrow(d: str) -> bool:
    return d == (date.today() + timedelta(days=1)).isoformat()


def build_dashboard(
    segment_dir: Path,
    output: Path,
    days_ahead: int = 7,
    since_days: int = 90,
    reports_dir: Optional[Path] = None,
) -> None:
    today = date.today()
    records = _load_all(segment_dir, since_days=since_days)
    log.info(f"Loaded {len(records)} records for dashboard")

    # ── Stats ──────────────────────────────────────────────────────────────
    total_records = len(records)
    orgs = {r.get("org_slug") for r in records if r.get("org_slug")}
    bodies = {(r.get("org_slug"), r.get("body_name")) for r in records}
    dates = [r["meeting_date"] for r in records if r.get("meeting_date")]
    date_min = min(dates) if dates else "—"
    date_max = max(dates) if dates else "—"
    extracted_count = sum(1 for r in records if r.get("extracted"))

    # ── Tag counts ─────────────────────────────────────────────────────────
    tag_counter: Counter = Counter()
    for r in records:
        for t in (r.get("tags") or []):
            tag_counter[t] += 1

    # ── Transparency ───────────────────────────────────────────────────────
    trans = _load_transparency_data(segment_dir)
    grade_counts: Counter = Counter(v["grade"] for v in trans.values())
    grade_f = [v for v in trans.values() if v["grade"] == "F"]
    grade_f.sort(key=lambda x: x["open"], reverse=True)

    # ── Upcoming meetings ──────────────────────────────────────────────────
    cutoff_start = today.isoformat()
    cutoff_end = (today + timedelta(days=days_ahead)).isoformat()
    seen_meetings: set = set()
    upcoming = []
    for r in _iter_records(segment_dir):
        atype = (r.get("asset_type") or "").lower()
        mdate = r.get("meeting_date") or ""
        if atype not in ("agenda", "packet", "notice"):
            continue
        if not mdate or not (cutoff_start <= mdate <= cutoff_end):
            continue
        key = (r.get("org_slug"), r.get("body_name"), mdate)
        if key in seen_meetings:
            continue
        seen_meetings.add(key)
        upcoming.append(r)
    upcoming.sort(key=lambda x: x.get("meeting_date", ""))

    # ── Notable items (recent, high alert_score or notable tags) ──────────
    hot_tags = {"data-center", "moratorium", "ai", "broadband", "tax-abatement"}
    notable = []
    for r in records:
        tags = set(r.get("tags") or [])
        score = r.get("alert_score", 0) or 0
        if score >= 4 or tags & hot_tags:
            notable.append(r)
    notable.sort(key=lambda x: (-(x.get("alert_score") or 0), x.get("meeting_date", "")), reverse=False)
    notable = notable[:20]

    # ── Tag heatmap by place ───────────────────────────────────────────────
    TOP_TAGS = [t for t, _ in tag_counter.most_common(8) if t in TAG_LABELS]
    place_tags: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        place = r.get("place", "Unknown")
        for t in (r.get("tags") or []):
            if t in TOP_TAGS:
                place_tags[place][t] += 1
    top_places = sorted(place_tags.keys(), key=lambda p: sum(place_tags[p].values()), reverse=True)[:12]
    hm_max = max((max(place_tags[p].values(), default=0) for p in top_places), default=1)

    # ── Story leads (auto-generated from patterns) ─────────────────────────
    story_leads = _detect_story_leads(segment_dir, trans, records)

    # ── Build HTML ─────────────────────────────────────────────────────────
    html = _render_html(
        today=today,
        total_records=total_records,
        orgs=orgs,
        bodies=bodies,
        date_min=date_min,
        date_max=date_max,
        extracted_count=extracted_count,
        tag_counter=tag_counter,
        grade_counts=grade_counts,
        grade_f=grade_f,
        upcoming=upcoming,
        notable=notable,
        TOP_TAGS=TOP_TAGS,
        top_places=top_places,
        place_tags=place_tags,
        hm_max=hm_max,
        story_leads=story_leads,
        reports_dir=reports_dir,
        since_days=since_days,
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
    log.info(f"Dashboard written to {output}")
    print(f"Dashboard → {output}")


def _detect_story_leads(segment_dir: Path, trans: dict, records: list[dict]) -> list[dict]:
    """Auto-detect the highest-value story leads from the data."""
    leads = []

    # 1. Grade F bodies with special meetings without minutes
    for key, d in trans.items():
        if d["grade"] == "F" and d["open"] >= 3:
            leads.append({
                "headline": f"Transparency gap: {d['body_name']} ({d['org_slug'].replace('-', ' ').title()})",
                "angle": f"{d['open']} meetings with agendas published but no minutes — potentially violating Michigan OMA.",
                "action": "→ File a FOIA request. Run: python -m tools.foia --org " + d["org_slug"],
                "priority": "high",
            })

    # 2. Bodies with data-center / moratorium tags
    dc_bodies: Counter = Counter()
    for r in records:
        tags = set(r.get("tags") or [])
        if tags & {"data-center", "moratorium"}:
            dc_bodies[f"{r.get('place')} — {r.get('body_name')}"] += 1
    for body, count in dc_bodies.most_common(3):
        leads.append({
            "headline": f"Data center / moratorium activity: {body}",
            "angle": f"{count} agenda items tagged data-center or moratorium.",
            "action": "→ Search: python -m tools.search --segment-dir output/mi --tags data-center moratorium",
            "priority": "high",
        })

    # 3. Bodies with tax-abatement
    tax_bodies: Counter = Counter()
    for r in records:
        tags = set(r.get("tags") or [])
        if "tax-abatement" in tags:
            tax_bodies[f"{r.get('place')} — {r.get('body_name')}"] += 1
    for body, count in tax_bodies.most_common(2):
        leads.append({
            "headline": f"Tax abatement decisions: {body}",
            "angle": f"{count} items flagged as tax abatement. Public money decisions.",
            "action": "→ Run: python -m tools.report_money --segment-dir output/mi --format html --output reports/money.html",
            "priority": "medium",
        })

    # 4. Bodies suddenly gone quiet (had records, then silence for 60+ days)
    today_str = date.today().isoformat()
    cutoff_60 = (date.today() - timedelta(days=60)).isoformat()
    by_org: dict[str, list] = defaultdict(list)
    for r in records:
        key = r.get("org_slug", "")
        mdate = r.get("meeting_date", "")
        if key and mdate:
            by_org[key].append(mdate)
    for slug, dates in by_org.items():
        last = max(dates)
        if last < cutoff_60:
            leads.append({
                "headline": f"Gone quiet: {slug.replace('-', ' ').title()}",
                "angle": f"Last record: {last}. No new documents in 60+ days.",
                "action": "→ Check if scraper is broken or body stopped publishing.",
                "priority": "low",
            })

    # Sort: high first
    order = {"high": 0, "medium": 1, "low": 2}
    leads.sort(key=lambda x: order.get(x.get("priority", "low"), 3))
    return leads[:10]


def _render_html(*, today, total_records, orgs, bodies, date_min, date_max,
                 extracted_count, tag_counter, grade_counts, grade_f, upcoming,
                 notable, TOP_TAGS, top_places, place_tags, hm_max,
                 story_leads, reports_dir, since_days) -> str:

    def card(title: str, body: str, cls: str = "") -> str:
        return f'<div class="card {cls}"><h2>{title}</h2>{body}</div>'

    # ── Coverage stats ─────────────────────────────────────────────────────
    stats_html = '<div class="stat-row">'
    stats = [
        (total_records, "Records"),
        (len(orgs), "Organizations"),
        (len(bodies), "Gov. Bodies"),
        (extracted_count, "PDFs Read"),
    ]
    for n, lbl in stats:
        stats_html += f'<div class="stat"><div class="n">{n:,}</div><div class="label">{lbl}</div></div>'
    stats_html += f'<div class="stat"><div class="n" style="font-size:1.1rem">{_fmt_date(date_min)}–{_fmt_date(date_max)}</div><div class="label">Date Range</div></div>'
    stats_html += "</div>"

    # ── Transparency grades ────────────────────────────────────────────────
    grade_html = '<div class="stat-row">'
    for g in ["A", "B", "C", "D", "F"]:
        n = grade_counts.get(g, 0)
        grade_html += f'<div class="stat"><div class="n"><span class="grade-badge grade-{g}">{g}</span><br><span style="font-size:1.4rem">{n}</span></div><div class="label">Grade {g}</div></div>'
    grade_html += "</div>"
    if grade_f:
        grade_html += '<div style="margin-top:12px">'
        for d in grade_f[:6]:
            slug_display = d["org_slug"].replace("-", " ").title()
            grade_html += f'<div class="item"><div class="place">{d["body_name"]} <span style="font-weight:400;font-size:0.8rem">({slug_display})</span></div>'
            grade_html += f'<div class="title">{d["open"]} open meetings · {d["minutes"]}/{d["agendas"]} minutes published</div></div>'
        grade_html += "</div>"

    # ── Upcoming meetings ──────────────────────────────────────────────────
    up_html = ""
    if upcoming:
        for r in upcoming[:12]:
            mdate = r.get("meeting_date", "")
            place = r.get("place", "")
            body_name = r.get("body_name", "")
            tags = r.get("tags") or []
            badge = ""
            if _is_tonight(mdate):
                badge = '<span class="tonight">TONIGHT</span> '
            elif _is_tomorrow(mdate):
                badge = '<span class="tonight" style="color:#2980b9">TOMORROW</span> '
            tags_html = "".join(f'<span class="{_tag_class(t)}">{TAG_LABELS.get(t, t)}</span>' for t in tags[:4])
            url = r.get("url") or r.get("source_url") or ""
            title_link = f'<a href="{url}" target="_blank">{body_name}</a>' if url else body_name
            up_html += f'<div class="meeting-row"><span class="meeting-date">{badge}{_fmt_date(mdate)}</span><div><span class="place">{place}</span> — {title_link}<div class="tags">{tags_html}</div></div></div>'
    else:
        up_html = '<div class="item" style="color:#7f8c8d">No upcoming meetings found in this window.</div>'

    # ── Notable items ──────────────────────────────────────────────────────
    notable_html = ""
    for r in notable[:10]:
        place = r.get("place", "")
        title = (r.get("title") or "")[:80]
        tags = r.get("tags") or []
        score = r.get("alert_score") or 0
        mdate = r.get("meeting_date", "")
        url = r.get("url") or ""
        tags_html = "".join(f'<span class="{_tag_class(t)}">{TAG_LABELS.get(t, t)}</span>' for t in tags[:5])
        score_pct = min(score / 8.0, 1.0) * 100
        title_disp = f'<a href="{url}" target="_blank">{title}</a>' if url else title
        notable_html += f'''<div class="item">
  <div class="place">{place} · <span style="font-weight:400;font-size:0.8rem">{_fmt_date(mdate)}</span></div>
  <div class="title">{title_disp}</div>
  <div class="tags">{tags_html}</div>
  <div class="score-bar"><div class="score-fill" style="width:{score_pct:.0f}%"></div></div>
</div>'''

    if not notable_html:
        notable_html = '<div class="item" style="color:#7f8c8d">No notable items found. Add more bodies or run with --since larger value.</div>'

    # ── Tag heatmap ────────────────────────────────────────────────────────
    hm_html = '<table class="heatmap"><thead><tr><th>Place</th>'
    for t in TOP_TAGS:
        hm_html += f'<th>{TAG_LABELS.get(t, t)}</th>'
    hm_html += "</tr></thead><tbody>"
    for place in top_places:
        hm_html += f"<tr><td><strong>{place}</strong></td>"
        for t in TOP_TAGS:
            count = place_tags[place].get(t, 0)
            color = _hm_color(count, hm_max)
            cell = f'<span class="hm-cell" style="background:{color}">{count if count else ""}</span>'
            hm_html += f"<td>{cell}</td>"
        hm_html += "</tr>"
    hm_html += "</tbody></table>"

    # ── Quick links ────────────────────────────────────────────────────────
    report_links = [
        ("transparency.html", "Transparency", "OMA grade scorecard"),
        ("calendar.html", "Calendar", "Upcoming meetings"),
        ("votes.html", "Roll Call", "Split votes & dissent"),
        ("money.html", "Money", "Public dollars approved"),
        ("beats.html", "Beats", "Reporter topic notebook"),
    ]
    links_html = '<div class="links-grid">'
    for fname, label, desc in report_links:
        if reports_dir:
            href = fname
        else:
            href = f"reports/{fname}"
        links_html += f'<a class="link-card" href="{href}"><div>{label}</div><div class="desc">{desc}</div></a>'
    links_html += "</div>"

    # ── Story leads ────────────────────────────────────────────────────────
    leads_html = ""
    priority_colors = {"high": "#e74c3c", "medium": "#e67e22", "low": "#3498db"}
    for lead in story_leads:
        pri = lead.get("priority", "medium")
        col = priority_colors.get(pri, "#7f8c8d")
        leads_html += f'''<div class="story-lead" style="border-left-color:{col}">
  <div class="headline">{lead["headline"]}</div>
  <div class="angle">{lead["angle"]}</div>
  <div class="action">{lead["action"]}</div>
</div>'''

    if not leads_html:
        leads_html = '<div style="color:#7f8c8d;font-size:0.88rem">No story leads auto-detected. Check report_anomaly for deeper analysis.</div>'

    # ── Assemble page ──────────────────────────────────────────────────────
    run_dt = datetime.now().strftime("%B %-d, %Y at %-I:%M %p")
    body_html = f"""
<div class="topbar">
  <h1>debatable · OpenCommunity Dashboard</h1>
  <div class="meta">Generated {run_dt} · {since_days}-day window</div>
</div>
<div class="grid">
  {card("Coverage Overview", stats_html)}
  {card("Transparency Grades (A–F)", grade_html)}
  {card("Upcoming Meetings (Next {days} Days)".replace("{days}", "7"), up_html)}
  {card("Notable Items", notable_html)}
  {card("Topic Activity by Place", hm_html, "wide")}
  {card("Story Leads", leads_html, "half")}
  {card("Reports", links_html)}
</div>
<div class="footer">OpenCommunity · debatable · Built with public data · Generated {run_dt}</div>
"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>debatable Dashboard · OpenCommunity</title>
<style>{_CSS}</style>
</head>
<body>{body_html}</body>
</html>"""


# ── CLI ────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Editorial dashboard for debatable newsroom")
    ap.add_argument("--segment-dir", required=True, type=Path)
    ap.add_argument("--output", default="reports/dashboard.html", type=Path)
    ap.add_argument("--days", default=7, type=int, help="Upcoming meeting window (days)")
    ap.add_argument("--since", default=90, type=int, help="Records window (days back)")
    ap.add_argument("--reports-dir", type=Path, help="Path to other HTML reports (for relative links)")
    ap.add_argument("--log-level", default="INFO")
    args = ap.parse_args()

    logging.basicConfig(level=args.log_level, format="%(levelname)s %(message)s")
    build_dashboard(
        segment_dir=args.segment_dir,
        output=args.output,
        days_ahead=args.days,
        since_days=args.since,
        reports_dir=args.reports_dir,
    )


if __name__ == "__main__":
    main()
