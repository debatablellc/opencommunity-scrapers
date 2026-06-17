"""
tools/meetview.py — Interactive terminal browser for OpenCommunity meetings data.

Shows AI-extracted findings from meetings.json files, color-coded by priority
and formatted for human review. No hardcoded topic filters — surfaces whatever
the AI flagged as significant for residents.

Usage
-----
    python -m tools.meetview output/mi/township/cascade-township-mi/meetings.json
    python -m tools.meetview --slug cascade-township-mi --segment-dir output/mi
    python -m tools.meetview output/mi/township/cascade-township-mi/meetings.json --enriched-only
    python -m tools.meetview output/mi/township/cascade-township-mi/meetings.json --since 90

Keys (list view)
----------------
    j / ↓ / n    next item
    k / ↑ / p    previous item
    Enter        open detail view
    /            filter by keyword  (type, Enter to apply, Esc to clear)
    e            toggle enriched-only (hide meetings with no AI data)
    q            quit

Keys (detail view)
------------------
    j / ↓ / Space    scroll down
    k / ↑            scroll up
    o                open document URL in browser
    q / Esc          back to list
"""
from __future__ import annotations

import argparse
import curses
import json
import os
import re
import subprocess
import sys
import textwrap
from datetime import date, timedelta
from pathlib import Path
from typing import Optional


# ── Data model ────────────────────────────────────────────────────────────────

class Finding:
    __slots__ = ("tier", "headline", "why", "detail")

    def __init__(self, tier: int, headline: str, why: str = "", detail: str = ""):
        self.tier    = tier
        self.headline = headline
        self.why     = why
        self.detail  = detail


class Meeting:
    __slots__ = (
        "slug", "date", "title", "body_name", "asset_type", "url",
        "tags", "priority", "priority_reason", "summary",
        "findings", "agenda_items", "dollar_amounts", "has_extracted",
    )

    def __init__(self, rec: dict):
        self.slug     = rec.get("org_slug", "")
        self.date     = (rec.get("meeting_date") or "")[:10]
        self.title    = rec.get("title", "")
        self.body_name = rec.get("body_name", "")
        self.asset_type = rec.get("asset_type", "")
        self.url      = rec.get("url", "")
        self.tags     = rec.get("tags", [])

        ext = rec.get("extracted") or {}
        self.has_extracted = bool(ext and len(ext) > 2)

        # Priority from ai_gov_tag
        tag = ext.get("ai_gov_tag") or {}
        self.priority        = tag.get("priority") or ""
        self.priority_reason = tag.get("priority_reason") or ""
        self.summary         = tag.get("summary") or ext.get("summary") or ""

        # Merge topic tags from ai_gov_tag into self.tags
        ai_topics = tag.get("topics") or []
        if ai_topics:
            merged = set(self.tags) | set(ai_topics)
            self.tags = sorted(merged)

        # Parse findings from gov-citizen JSON (preferred) or gov-alert free text
        citizen_raw = ext.get("ai_citizen_findings")
        if citizen_raw and isinstance(citizen_raw, dict):
            self.findings = _parse_citizen_json(citizen_raw)
        elif citizen_raw and isinstance(citizen_raw, str):
            try:
                self.findings = _parse_citizen_json(json.loads(citizen_raw))
            except Exception:
                self.findings = _parse_alert_text(ext.get("ai_alerts_md") or "")
        else:
            self.findings = _parse_alert_text(ext.get("ai_alerts_md") or "")

        self.agenda_items  = ext.get("agenda_items") or []
        self.dollar_amounts = ext.get("dollar_amounts") or []

    @property
    def finding_count(self) -> int:
        return len(self.findings)

    @property
    def tier1_count(self) -> int:
        return sum(1 for f in self.findings if f.tier == 1)

    def matches(self, query: str) -> bool:
        if not query:
            return True
        q = query.lower()
        haystack = " ".join([
            self.date, self.title, self.body_name, self.asset_type,
            self.summary, self.priority,
            " ".join(self.tags),
            " ".join(f.headline for f in self.findings),
        ]).lower()
        return q in haystack


# ── Parsers ───────────────────────────────────────────────────────────────────

def _parse_citizen_json(data: dict) -> list[Finding]:
    findings = []
    for item in data.get("findings") or []:
        headline = item.get("headline") or ""
        why = item.get("why_it_matters") or item.get("what_happened") or ""
        detail_parts = []
        amt = item.get("dollar_amount")
        if amt:
            detail_parts.append(f"${amt:,}")
        vote = item.get("vote")
        if vote:
            detail_parts.append(f"Vote: {vote}")
        tags = item.get("topic_tags") or []
        if tags:
            detail_parts.append("Tags: " + ", ".join(tags))
        findings.append(Finding(
            tier=int(item.get("tier") or 1),
            headline=headline,
            why=why,
            detail=" · ".join(detail_parts),
        ))
    return findings


_TIER_RE  = re.compile(r'\[TIER\s*(\d+)[^\]]*\]', re.IGNORECASE)
_ALERT_RE = re.compile(r'^ALERT:\s*(.+)$', re.MULTILINE)
_WHY_RE   = re.compile(r'^Why:\s*(.+)$', re.MULTILINE)
_DET_RE   = re.compile(r'^Detail:\s*(.+)$', re.MULTILINE | re.DOTALL)


def _parse_alert_text(text: str) -> list[Finding]:
    """Parse free-text gov-alert output into Finding objects."""
    if not text or text.strip() in ("NO ALERTS", ""):
        return []

    findings: list[Finding] = []
    # Split on tier headers
    parts = _TIER_RE.split(text)
    # parts = [pre, tier_num, block, tier_num, block, ...]
    i = 1
    while i < len(parts) - 1:
        try:
            tier = int(parts[i])
        except ValueError:
            i += 2
            continue
        block = parts[i + 1] if i + 1 < len(parts) else ""

        alert_m = _ALERT_RE.search(block)
        why_m   = _WHY_RE.search(block)
        det_m   = _DET_RE.search(block)

        headline = alert_m.group(1).strip() if alert_m else block.strip()[:80]
        why      = why_m.group(1).strip()   if why_m  else ""
        detail_raw = det_m.group(1).strip() if det_m  else ""
        # Trim detail at next ALERT or tier header
        detail = detail_raw.split("\n\n")[0].strip()

        if headline:
            findings.append(Finding(tier=tier, headline=headline, why=why, detail=detail))
        i += 2

    return findings


# ── Data loading ──────────────────────────────────────────────────────────────

def _load_meetings(path: Path, since_days: Optional[int] = None) -> list[Meeting]:
    records = json.loads(path.read_text())
    cutoff = (date.today() - timedelta(days=since_days)).isoformat() if since_days else None
    meetings = []
    for rec in records:
        if rec.get("asset_type") not in ("agenda", "minutes", "packet", "notice", "document"):
            continue
        if cutoff and (rec.get("meeting_date") or "") < cutoff:
            continue
        meetings.append(Meeting(rec))
    # Sort: most recent first
    meetings.sort(key=lambda m: m.date or "", reverse=True)
    return meetings


def _find_meetings_file(slug: str, segment_dir: Path) -> Optional[Path]:
    for p in segment_dir.rglob(f"{slug}/meetings.json"):
        return p
    return None


# ── TUI colors ────────────────────────────────────────────────────────────────

PAIR_STATUS  = 1   # status bar  (white on blue)
PAIR_HIGH    = 2   # red bold    (high priority)
PAIR_MED     = 3   # yellow      (medium priority)
PAIR_TIER1   = 4   # green       (TIER 1 finding)
PAIR_TIER2   = 5   # cyan        (TIER 2 finding)
PAIR_DIM     = 6   # dim
PAIR_HEADING = 7   # bold white
PAIR_FILTER  = 8   # black on yellow (filter bar)


def _init_colors():
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(PAIR_STATUS,  curses.COLOR_WHITE,  curses.COLOR_BLUE)
    curses.init_pair(PAIR_HIGH,    curses.COLOR_RED,    -1)
    curses.init_pair(PAIR_MED,     curses.COLOR_YELLOW, -1)
    curses.init_pair(PAIR_TIER1,   curses.COLOR_GREEN,  -1)
    curses.init_pair(PAIR_TIER2,   curses.COLOR_CYAN,   -1)
    curses.init_pair(PAIR_DIM,     -1,                  -1)
    curses.init_pair(PAIR_HEADING, curses.COLOR_WHITE,  -1)
    curses.init_pair(PAIR_FILTER,  curses.COLOR_BLACK,  curses.COLOR_YELLOW)


def _priority_pair(priority: str) -> int:
    if priority == "high":   return PAIR_HIGH
    if priority == "medium": return PAIR_MED
    return PAIR_DIM


def _priority_label(priority: str) -> str:
    if priority == "high":   return "HIGH"
    if priority == "medium": return "MED "
    if priority == "low":    return "LOW "
    return "    "


def _tier_pair(tier: int) -> int:
    return PAIR_TIER1 if tier == 1 else PAIR_TIER2


# ── Rendering helpers ─────────────────────────────────────────────────────────

def _safe_addstr(win, y: int, x: int, s: str, attr: int = 0):
    """addstr that silently ignores out-of-bounds writes."""
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x < 0 or x >= w:
        return
    max_len = w - x - 1
    if max_len <= 0:
        return
    try:
        win.addstr(y, x, s[:max_len], attr)
    except curses.error:
        pass


def _draw_status(win, left: str, right: str = ""):
    h, w = win.getmaxyx()
    bar = left.ljust(w - len(right) - 1) + right
    try:
        win.addstr(h - 1, 0, bar[:w - 1], curses.color_pair(PAIR_STATUS))
        win.clrtoeol()
    except curses.error:
        pass


def _wrap_lines(text: str, width: int, indent: str = "") -> list[str]:
    if not text:
        return []
    lines = []
    for para in text.split("\n"):
        if not para.strip():
            lines.append("")
            continue
        for ln in textwrap.wrap(para, width - len(indent)) or [para]:
            lines.append(indent + ln)
    return lines


# ── List view ─────────────────────────────────────────────────────────────────

def _draw_list(stdscr, meetings: list[Meeting], cursor: int, scroll: int,
               query: str, enriched_only: bool, filter_mode: bool):
    stdscr.erase()
    h, w = stdscr.getmaxyx()

    visible = [m for m in meetings if
               (not enriched_only or m.has_extracted) and m.matches(query)]

    # Header
    slug = meetings[0].slug if meetings else ""
    total_e = sum(1 for m in meetings if m.has_extracted)
    header = f" {slug}  —  {total_e} enriched / {len(meetings)} total"
    _safe_addstr(stdscr, 0, 0, header[:w], curses.color_pair(PAIR_HEADING) | curses.A_BOLD)
    _safe_addstr(stdscr, 1, 0, "─" * (w - 1), curses.color_pair(PAIR_DIM))

    # Column headers
    col_hdr = f" {'DATE':<11} {'BODY':<20} {'TYPE':<8} {'PRI ':<5} FINDINGS / TAGS"
    _safe_addstr(stdscr, 2, 0, col_hdr[:w - 1], curses.A_DIM)
    _safe_addstr(stdscr, 3, 0, "─" * (w - 1), curses.color_pair(PAIR_DIM))

    list_h = h - 6  # rows available for list
    if cursor >= scroll + list_h:
        scroll = cursor - list_h + 1
    if cursor < scroll:
        scroll = cursor

    for i, m in enumerate(visible[scroll:scroll + list_h]):
        idx = i + scroll
        row = 4 + i
        selected = (idx == cursor)
        attr_base = curses.A_REVERSE if selected else 0

        pri_label = _priority_label(m.priority)
        pri_pair  = _priority_pair(m.priority)

        body_short = m.body_name[:19] if m.body_name else ""
        type_short = m.asset_type[:7] if m.asset_type else ""

        # Finding summary
        if m.findings:
            n = len(m.findings)
            t1 = m.tier1_count
            finding_str = f"{n} finding{'s' if n != 1 else ''}"
            if t1:
                finding_str += f" ({t1} tier-1)"
        elif m.has_extracted:
            finding_str = "no alerts"
        else:
            finding_str = "—"

        tags_str = " ".join(m.tags[:4]) if m.tags else ""
        right_col = f"{finding_str}  {tags_str}"

        line = f" {m.date:<11} {body_short:<20} {type_short:<8} "
        _safe_addstr(stdscr, row, 0, line, attr_base)
        x = len(line)
        _safe_addstr(stdscr, row, x, pri_label + " ", (curses.color_pair(pri_pair) | curses.A_BOLD) if selected else curses.color_pair(pri_pair))
        x += 5
        rest = right_col
        _safe_addstr(stdscr, row, x, rest, attr_base | curses.A_DIM)

    # Filter bar or status bar
    if filter_mode:
        filter_bar = f" Filter: {query}_"
        _safe_addstr(stdscr, h - 1, 0, filter_bar.ljust(w - 1), curses.color_pair(PAIR_FILTER))
    else:
        shown = len(visible)
        pos   = f"{cursor + 1}/{shown}" if visible else "0/0"
        keys  = "j/k navigate · Enter detail · / filter · e enriched-only · q quit"
        e_flag = " [enriched]" if enriched_only else ""
        q_flag = f" [{query}]" if query else ""
        _draw_status(stdscr, f" {keys}{e_flag}{q_flag}", f" {pos} ")

    stdscr.refresh()
    return visible, scroll


# ── Detail view ───────────────────────────────────────────────────────────────

def _cp(n: int) -> int:
    """Safe curses.color_pair() — returns 0 if curses not initialized."""
    try:
        return curses.color_pair(n)
    except Exception:
        return 0


def _build_detail_lines(m: Meeting, width: int) -> list[tuple[str, int]]:
    """Return list of (text, attr) for the detail view."""
    W = width - 2
    lines: list[tuple[str, int]] = []

    def add(text: str = "", attr: int = 0):
        for ln in _wrap_lines(text, W) or [""]:
            lines.append((ln, attr))

    def rule(char="─"):
        lines.append((char * (W), curses.A_DIM))

    add(f"{m.body_name} — {m.date}", curses.A_BOLD)
    pri_label = _priority_label(m.priority).strip()
    if pri_label:
        lines.append((f"{m.asset_type}  ·  {pri_label} priority",
                      _cp(_priority_pair(m.priority)) | curses.A_BOLD))
    else:
        lines.append((m.asset_type, 0))

    if m.summary:
        add()
        add("Summary:", curses.A_DIM)
        for ln in _wrap_lines(m.summary, W, "  ") or []:
            lines.append((ln, 0))

    if m.priority_reason:
        for ln in _wrap_lines(f"  {m.priority_reason}", W) or []:
            lines.append((ln, curses.A_DIM))

    if m.tags:
        add()
        tag_line = "  " + " · ".join(m.tags)
        for ln in _wrap_lines(tag_line, W, "  ") or []:
            lines.append((ln, curses.A_DIM))

    if m.findings:
        add()
        rule()
        lines.append((" AI FINDINGS", curses.A_BOLD))
        rule()
        for f in m.findings:
            add()
            tier_label = f"TIER {f.tier} — "
            tier_attr  = _cp(_tier_pair(f.tier)) | curses.A_BOLD
            lines.append((f" {tier_label}{f.headline}", tier_attr))
            if f.why:
                for ln in _wrap_lines(f.why, W, "   ") or []:
                    lines.append((ln, 0))
            if f.detail:
                for ln in _wrap_lines(f.detail, W, "   ") or []:
                    lines.append((ln, curses.A_DIM))
    else:
        add()
        rule()
        lines.append((" No AI findings in this document.", curses.A_DIM))

    if m.agenda_items:
        add()
        rule()
        lines.append((" AGENDA ITEMS", curses.A_BOLD))
        rule()
        for item in m.agenda_items:
            num     = item.get("number") or ""
            section = item.get("section") or ""
            text    = item.get("item") or ""
            prefix  = f" {num}. " if num else "  • "
            for ln in _wrap_lines(f"{prefix}{text}", W) or []:
                lines.append((ln, 0))

    if m.dollar_amounts:
        add()
        rule()
        lines.append((" DOLLAR AMOUNTS", curses.A_BOLD))
        rule()
        for amt in m.dollar_amounts:
            lines.append((f"  ${amt}", _cp(PAIR_MED)))

    if m.url:
        add()
        rule()
        for ln in _wrap_lines(f" URL: {m.url}", W) or []:
            lines.append((ln, curses.A_DIM))

    add()
    return lines


def _draw_detail(stdscr, m: Meeting, scroll: int):
    stdscr.erase()
    h, w = stdscr.getmaxyx()

    lines = _build_detail_lines(m, w)
    visible_h = h - 2  # reserve top header line + status bar

    # Header
    header = f" {m.date}  {m.asset_type}  —  {m.slug}"
    _safe_addstr(stdscr, 0, 0, header[:w - 1], curses.color_pair(PAIR_HEADING) | curses.A_BOLD)

    max_scroll = max(0, len(lines) - visible_h)
    scroll = max(0, min(scroll, max_scroll))

    for i, (text, attr) in enumerate(lines[scroll:scroll + visible_h]):
        _safe_addstr(stdscr, 1 + i, 0, " " + text, attr)

    pct = f"{100 * (scroll + visible_h) // max(len(lines), 1)}%"
    _draw_status(stdscr, " j/k scroll · o open URL · q back", f" {pct} ")

    stdscr.refresh()
    return scroll, max_scroll


# ── Main TUI loop ─────────────────────────────────────────────────────────────

def _run(stdscr, meetings: list[Meeting]):
    curses.curs_set(0)
    _init_colors()
    stdscr.keypad(True)

    cursor       = 0
    list_scroll  = 0
    query        = ""
    filter_mode  = False
    enriched_only = False

    # Detail state
    in_detail    = False
    detail_scroll = 0

    while True:
        if in_detail:
            visible = [m for m in meetings if
                       (not enriched_only or m.has_extracted) and m.matches(query)]
            if not visible:
                in_detail = False
                continue
            m = visible[min(cursor, len(visible) - 1)]
            detail_scroll, max_scroll = _draw_detail(stdscr, m, detail_scroll)
            key = stdscr.getch()

            if key in (ord('q'), 27, curses.KEY_LEFT):  # q / Esc / ←
                in_detail = False
                detail_scroll = 0
            elif key in (ord('j'), curses.KEY_DOWN, ord(' ')):
                detail_scroll = min(detail_scroll + 3, max_scroll)
            elif key in (ord('k'), curses.KEY_UP):
                detail_scroll = max(detail_scroll - 3, 0)
            elif key in (curses.KEY_NPAGE,):
                h = stdscr.getmaxyx()[0]
                detail_scroll = min(detail_scroll + h - 3, max_scroll)
            elif key in (curses.KEY_PPAGE,):
                h = stdscr.getmaxyx()[0]
                detail_scroll = max(detail_scroll - h + 3, 0)
            elif key == ord('o') and m.url:
                _open_url(m.url)

        elif filter_mode:
            visible, list_scroll = _draw_list(
                stdscr, meetings, cursor, list_scroll, query, enriched_only, True)
            key = stdscr.getch()
            if key == 27:            # Esc — clear filter
                query = ""
                filter_mode = False
            elif key in (10, 13):    # Enter — apply
                filter_mode = False
                cursor = 0
                list_scroll = 0
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                query = query[:-1]
            elif 32 <= key <= 126:
                query += chr(key)

        else:
            visible, list_scroll = _draw_list(
                stdscr, meetings, cursor, list_scroll, query, enriched_only, False)
            key = stdscr.getch()

            if key in (ord('q'), ord('Q')):
                break
            elif key in (ord('j'), curses.KEY_DOWN, ord('n')):
                cursor = min(cursor + 1, max(len(visible) - 1, 0))
            elif key in (ord('k'), curses.KEY_UP, ord('p')):
                cursor = max(cursor - 1, 0)
            elif key in (curses.KEY_NPAGE,):
                h = stdscr.getmaxyx()[0]
                cursor = min(cursor + h - 6, max(len(visible) - 1, 0))
            elif key in (curses.KEY_PPAGE,):
                h = stdscr.getmaxyx()[0]
                cursor = max(cursor - h + 6, 0)
            elif key in (10, 13, curses.KEY_RIGHT):  # Enter / →
                if visible:
                    in_detail = True
                    detail_scroll = 0
            elif key == ord('/'):
                filter_mode = True
            elif key == ord('e'):
                enriched_only = not enriched_only
                cursor = 0
                list_scroll = 0
            elif key == curses.KEY_RESIZE:
                stdscr.clear()


def _open_url(url: str):
    for cmd in ("xdg-open", "open", "firefox", "chromium-browser"):
        try:
            subprocess.Popen([cmd, url],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except FileNotFoundError:
            continue


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Interactive terminal viewer for OpenCommunity meetings.json",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("file", nargs="?",
                       help="Path to a meetings.json file")
    group.add_argument("--slug",
                       help="Org slug (requires --segment-dir)")

    parser.add_argument("--segment-dir", dest="segment_dir",
                        default=os.environ.get("OC_SEGMENT_DIR", "output/mi"),
                        help="Root output directory (default: output/mi or OC_SEGMENT_DIR)")
    parser.add_argument("--enriched-only", action="store_true",
                        help="Start with the enriched-only filter on")
    parser.add_argument("--since", type=int, metavar="DAYS",
                        help="Only show meetings from the last N days")
    args = parser.parse_args()

    if args.slug:
        seg = Path(args.segment_dir)
        p = _find_meetings_file(args.slug, seg)
        if not p:
            print(f"Error: no meetings.json found for slug '{args.slug}' under {seg}",
                  file=sys.stderr)
            sys.exit(1)
    else:
        p = Path(args.file)
        if not p.exists():
            print(f"Error: file not found: {p}", file=sys.stderr)
            sys.exit(1)

    meetings = _load_meetings(p, since_days=args.since)
    if not meetings:
        print("No meetings found.", file=sys.stderr)
        sys.exit(0)

    def _main(stdscr):
        _run(stdscr, meetings)

    try:
        curses.wrapper(_main)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
