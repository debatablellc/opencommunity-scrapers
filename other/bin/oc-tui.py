#!/usr/bin/env python3
"""
oc-tui.py — OpenCommunity / Debatable pipeline dashboard + operations TUI.

Tabs:
  [1] Dashboard  — AI backend status, meeting activity, feed summary, topic charts
  [2] Orgs       — All gov_org rows with meeting/feed counts and coverage status
  [3] Meetings   — Browse meetings for any org (with AI tags and enrichment status)
  [4] Feed       — Browse published gov_feed_item rows across all orgs
  [5] Pipeline   — Run scrape / extract / AI tag / ingest / sync operations live
  [6] Help       — Key bindings and usage

Navigation:
  1-6 / Tab        Switch tabs
  j / ↓            Move down
  k / ↑            Move up
  g / Home         Jump to top
  G / End          Jump to bottom
  Enter            Select / drill in
  Esc / Backspace  Go back
  /                Filter (current tab)
  r                Refresh data
  q                Quit

Usage:
  python3 oc-tui.py
  python3 oc-tui.py --org cascade-township-mi    # open Meetings tab for this org
  python3 oc-tui.py --feed                       # open Feed tab directly
  python3 oc-tui.py --pipeline                   # open Pipeline tab directly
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
import threading
import time
import urllib.request
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

# ── Config ────────────────────────────────────────────────────────────────────

SCRAPERS_DIR = Path(os.environ.get("SCRAPERS_DIR", "/home/trent/opencommunity-scrapers"))
PIPELINE_DIR = Path(__file__).parent
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_USER = os.environ.get("DB_USER", "trent")
DB_PASS = os.environ.get("DB_PASS", "linux2dat")
DB_NAME = os.environ.get("DB_NAME", "dev_dbt")

OLLAMA_URL = "http://192.168.8.30:11434"
LMSTUDIO_URL = "http://192.168.8.30:1234"

LEVEL_LABELS = {2: "state", 3: "chamber", 4: "state", 5: "county",
                6: "city", 7: "township", 8: "village", 9: "school", 10: "district"}
STATUS_ORDER = {"full": 0, "partial": 1, "stub": 2}

PIPELINE_OPS = [
    ("scrape",   "Scrape new records from government websites"),
    ("extract",  "Extract text/signals from PDFs (slow)"),
    ("ai-tag",   "Run AI tagging + alert generation (Ollama)"),
    ("ingest",   "Upsert meetings + feed items into dev DB"),
    ("sync",     "Push dev DB → prod (cascade-sync.sh)"),
    ("youtube",  "Analyze YouTube recordings for this org"),
    ("wake-ai",  "Wake the AI box (WoL)"),
    ("full",     "Full pipeline: scrape → extract → AI → ingest → sync"),
]

# ── Color pairs (initialized in init_colors) ─────────────────────────────────
C_GREEN = C_RED = C_YELLOW = C_CYAN = C_MAGENTA = C_WHITE = None
C_SELECTED = C_TAB_ACTIVE = C_TAB_NORM = C_STATUSBAR = C_DIM = C_BOLD = None


def init_colors():
    global C_GREEN, C_RED, C_YELLOW, C_CYAN, C_MAGENTA, C_WHITE
    global C_SELECTED, C_TAB_ACTIVE, C_TAB_NORM, C_STATUSBAR, C_DIM, C_BOLD
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_GREEN,   -1)
    curses.init_pair(2, curses.COLOR_RED,     -1)
    curses.init_pair(3, curses.COLOR_YELLOW,  -1)
    curses.init_pair(4, curses.COLOR_CYAN,    -1)
    curses.init_pair(5, curses.COLOR_MAGENTA, -1)
    curses.init_pair(6, curses.COLOR_WHITE,   -1)
    curses.init_pair(7, curses.COLOR_BLACK,   curses.COLOR_WHITE)
    curses.init_pair(8, curses.COLOR_BLACK,   curses.COLOR_CYAN)   # active tab
    curses.init_pair(9, curses.COLOR_CYAN,    -1)                  # inactive tab
    curses.init_pair(10, curses.COLOR_BLACK,  curses.COLOR_GREEN)  # status bar
    C_GREEN    = curses.color_pair(1)
    C_RED      = curses.color_pair(2)
    C_YELLOW   = curses.color_pair(3)
    C_CYAN     = curses.color_pair(4)
    C_MAGENTA  = curses.color_pair(5)
    C_WHITE    = curses.color_pair(6)
    C_SELECTED = curses.color_pair(7)
    C_TAB_ACTIVE = curses.color_pair(8) | curses.A_BOLD
    C_TAB_NORM   = curses.color_pair(9)
    C_STATUSBAR  = curses.color_pair(10)
    C_DIM      = curses.A_DIM
    C_BOLD     = curses.A_BOLD


def feed_status_color(status_class: str):
    return {
        "positive": C_GREEN,
        "negative": C_RED,
        "pending":  C_YELLOW,
        "neutral":  C_WHITE,
    }.get(status_class, C_WHITE)


def coverage_color(status: str):
    return {"full": C_GREEN, "partial": C_YELLOW, "stub": C_DIM}.get(status, C_WHITE)


# ── DB layer ──────────────────────────────────────────────────────────────────

_db_conn = None


def _db():
    global _db_conn
    if _db_conn is None:
        try:
            import pymysql
            _db_conn = pymysql.connect(
                host=DB_HOST, user=DB_USER, password=DB_PASS,
                database=DB_NAME, charset="utf8mb4", autocommit=True,
            )
        except Exception:
            return None
    return _db_conn


def db_query(sql: str, args=()) -> list[tuple]:
    conn = _db()
    if not conn:
        return []
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall() or []
    except Exception:
        return []


def load_orgs() -> list[dict]:
    rows = db_query("""
        SELECT o.org_id, o.org_slug, o.org_name, o.org_lvl_id, o.org_coverage_status,
               COUNT(DISTINCT m.mtg_id) AS meetings,
               COUNT(DISTINCT f.gfi_id) AS feed_items,
               MAX(m.src_date) AS last_date
        FROM gov_org o
        LEFT JOIN gov_meeting m ON m.mtg_org_id = o.org_id
        LEFT JOIN gov_feed_item f ON f.gfi_org_id = o.org_id
        WHERE o.org_is_active = 1
        GROUP BY o.org_id
        ORDER BY meetings DESC, o.org_slug
    """)
    return [
        {
            "org_id": r[0], "slug": r[1], "name": r[2] or r[1],
            "lvl_id": r[3] or 7, "status": r[4] or "stub",
            "meetings": r[5] or 0, "feed_items": r[6] or 0,
            "last_date": str(r[7])[:10] if r[7] else "—",
        }
        for r in rows
    ]


def load_meetings(org_id: Optional[int] = None, limit: int = 300) -> list[dict]:
    where = "WHERE m.mtg_org_id = %s" if org_id else ""
    args = (org_id,) if org_id else ()
    rows = db_query(f"""
        SELECT m.mtg_id, o.org_slug, m.src_date, m.src_title,
               m.mtg_status, m.mtg_ai_summary,
               m.src_agenda_url, m.src_minutes_url
        FROM gov_meeting m
        JOIN gov_org o ON o.org_id = m.mtg_org_id
        {where}
        ORDER BY m.src_date DESC
        LIMIT {limit}
    """, args)
    return [
        {
            "mtg_id": r[0], "slug": r[1],
            "date": str(r[2])[:10] if r[2] else "—",
            "title": r[3] or "",
            "status": r[4] or "",
            "summary": r[5] or "",
            "agenda_url": r[6] or "",
            "minutes_url": r[7] or "",
        }
        for r in rows
    ]


def load_feed(limit: int = 200) -> list[dict]:
    rows = db_query("""
        SELECT f.gfi_id, o.org_slug, f.gfi_headline, f.gfi_body,
               f.gfi_status_label, f.gfi_status_class, f.gfi_event_date
        FROM gov_feed_item f
        JOIN gov_org o ON o.org_id = f.gfi_org_id
        WHERE f.gfi_is_published = 1
        ORDER BY f.gfi_event_date DESC
        LIMIT %s
    """, (limit,))
    return [
        {
            "id": r[0], "slug": r[1], "headline": r[2] or "",
            "body": r[3] or "", "label": r[4] or "",
            "status_class": r[5] or "neutral",
            "date": str(r[6])[:10] if r[6] else "—",
        }
        for r in rows
    ]


def load_dashboard_data() -> dict:
    months = db_query("""
        SELECT DATE_FORMAT(src_date, '%%Y-%%m'), COUNT(*)
        FROM gov_meeting
        WHERE src_date >= DATE_SUB(CURDATE(), INTERVAL 8 MONTH)
        GROUP BY 1 ORDER BY 1 DESC LIMIT 8
    """)
    feed_status = db_query("""
        SELECT gfi_status_class, COUNT(*)
        FROM gov_feed_item WHERE gfi_is_published = 1
        GROUP BY 1 ORDER BY 2 DESC
    """)
    totals = db_query("""
        SELECT
          (SELECT COUNT(*) FROM gov_org WHERE org_is_active=1) AS orgs,
          (SELECT COUNT(*) FROM gov_meeting) AS meetings,
          (SELECT COUNT(*) FROM gov_feed_item WHERE gfi_is_published=1) AS feed
    """)
    recent_feed = db_query("""
        SELECT o.org_slug, f.gfi_headline, f.gfi_status_class, f.gfi_event_date
        FROM gov_feed_item f JOIN gov_org o ON o.org_id = f.gfi_org_id
        WHERE f.gfi_is_published = 1
        ORDER BY f.gfi_event_date DESC LIMIT 5
    """)
    return {
        "months": [(r[0], r[1]) for r in months],
        "feed_status": [(r[0], r[1]) for r in feed_status],
        "totals": totals[0] if totals else (0, 0, 0),
        "recent_feed": [(r[0], r[1], r[2], str(r[3])[:10] if r[3] else "—")
                        for r in recent_feed],
    }


# ── AI backend check ──────────────────────────────────────────────────────────

def check_backend(url: str, path: str = "/api/tags", timeout: float = 2.0) -> bool:
    try:
        req = urllib.request.urlopen(url + path, timeout=timeout)
        return req.status == 200
    except Exception:
        return False


# ── ASCII bar chart helper ────────────────────────────────────────────────────

def bar_chart(items: list[tuple[str, int]], width: int = 30, max_label: int = 22) -> list[str]:
    if not items:
        return ["  (no data)"]
    max_val = max(v for _, v in items) or 1
    lines = []
    for label, val in items:
        bar_len = int((val / max_val) * width)
        bar = "█" * bar_len
        label_s = (label[:max_label]).ljust(max_label)
        lines.append(f"  {label_s} {bar} {val}")
    return lines


# ── Scrollable list helper ────────────────────────────────────────────────────

class ScrollList:
    """Manages cursor + scroll offset for a vertical list."""
    def __init__(self):
        self.cursor = 0
        self.offset = 0

    def clamp(self, n_items: int, visible: int):
        if n_items == 0:
            self.cursor = self.offset = 0
            return
        self.cursor = max(0, min(self.cursor, n_items - 1))
        if self.cursor < self.offset:
            self.offset = self.cursor
        elif self.cursor >= self.offset + visible:
            self.offset = self.cursor - visible + 1

    def move(self, delta: int, n_items: int, visible: int):
        self.cursor = max(0, min(self.cursor + delta, n_items - 1))
        self.clamp(n_items, visible)

    def jump(self, pos: int, n_items: int, visible: int):
        self.cursor = max(0, min(pos, n_items - 1))
        self.clamp(n_items, visible)


# ── Detail overlay ────────────────────────────────────────────────────────────

def show_detail(stdscr, title: str, lines: list[str]):
    """Show a scrollable detail overlay until q/Esc/Backspace."""
    h, w = stdscr.getmaxyx()
    offset = 0
    visible = h - 4

    while True:
        stdscr.clear()
        # Border
        try:
            stdscr.attron(C_CYAN)
            stdscr.box()
            stdscr.attroff(C_CYAN)
        except Exception:
            pass
        # Title
        title_s = f" {title[:w-4]} "
        try:
            stdscr.addstr(0, 2, title_s, C_CYAN | C_BOLD)
        except Exception:
            pass
        # Content
        for i, line in enumerate(lines[offset:offset + visible]):
            if i + 1 >= h - 2:
                break
            safe = line[:w - 2]
            try:
                stdscr.addstr(i + 1, 1, safe)
            except Exception:
                pass
        # Footer
        footer = " j/↓:down  k/↑:up  q/Esc:close "
        try:
            stdscr.addstr(h - 1, 1, footer[:w - 2], C_STATUSBAR)
        except Exception:
            pass
        stdscr.refresh()

        key = stdscr.getch()
        if key in (ord('q'), 27, curses.KEY_BACKSPACE, 263):
            break
        elif key in (ord('j'), curses.KEY_DOWN):
            offset = min(offset + 1, max(0, len(lines) - visible))
        elif key in (ord('k'), curses.KEY_UP):
            offset = max(offset - 1, 0)
        elif key in (ord('g'), curses.KEY_HOME):
            offset = 0
        elif key in (ord('G'), curses.KEY_END):
            offset = max(0, len(lines) - visible)
        elif key == curses.KEY_NPAGE:
            offset = min(offset + visible, max(0, len(lines) - visible))
        elif key == curses.KEY_PPAGE:
            offset = max(offset - visible, 0)


# ── Filter prompt ─────────────────────────────────────────────────────────────

def prompt_filter(stdscr, h: int, w: int, current: str) -> str:
    """Inline filter input at bottom. Returns new filter string."""
    prompt = " Filter: "
    query = list(current)
    curses.curs_set(1)
    while True:
        try:
            stdscr.addstr(h - 1, 0, (prompt + "".join(query))[:w - 1], C_STATUSBAR)
            stdscr.clrtoeol()
        except Exception:
            pass
        stdscr.refresh()
        key = stdscr.getch()
        if key in (10, 13):  # Enter
            break
        elif key in (27,):   # Esc
            query = list(current)
            break
        elif key in (curses.KEY_BACKSPACE, 263, 8, 127):
            if query:
                query.pop()
        elif 32 <= key < 127:
            query.append(chr(key))
    curses.curs_set(0)
    return "".join(query)


# ── Tab: Dashboard ────────────────────────────────────────────────────────────

class DashboardTab:
    NAME = "Dashboard"
    KEY = '1'

    def __init__(self):
        self.data: dict = {}
        self.ollama_ok = False
        self.lmstudio_ok = False
        self.loaded = False
        self._load_thread: Optional[threading.Thread] = None

    def refresh(self):
        self.loaded = False
        t = threading.Thread(target=self._load, daemon=True)
        t.start()
        self._load_thread = t

    def _load(self):
        self.data = load_dashboard_data()
        self.ollama_ok = check_backend(OLLAMA_URL)
        self.lmstudio_ok = check_backend(LMSTUDIO_URL, "/v1/models")
        self.loaded = True

    def draw(self, win, h: int, w: int):
        if not self.loaded:
            try:
                win.addstr(2, 2, "Loading...", C_DIM)
            except Exception:
                pass
            return

        row = 1
        d = self.data
        totals = d.get("totals", (0, 0, 0))

        # ── AI Backend status ──────────────────────────────────────
        try:
            win.addstr(row, 2, "AI Backends", C_CYAN | C_BOLD)
        except Exception:
            pass
        row += 1

        def backend_line(name, ok, url):
            status = ("● ONLINE " if ok else "○ OFFLINE")
            attr = C_GREEN if ok else C_RED
            try:
                win.addstr(row, 4, f"{name:<12}", C_WHITE)
                win.addstr(row, 16, status, attr)
                win.addstr(row, 26, url, C_DIM)
            except Exception:
                pass

        backend_line("Ollama",   self.ollama_ok,   OLLAMA_URL)
        row += 1
        backend_line("LMStudio", self.lmstudio_ok, LMSTUDIO_URL)
        row += 2

        # ── Summary totals ─────────────────────────────────────────
        try:
            win.addstr(row, 2, "Corpus", C_CYAN | C_BOLD)
        except Exception:
            pass
        row += 1
        for label, val in [
            ("Active orgs", totals[0]),
            ("Meetings",    totals[1]),
            ("Feed items",  totals[2]),
        ]:
            try:
                win.addstr(row, 4, f"{label:<16}", C_WHITE)
                win.addstr(row, 20, str(val), C_YELLOW | C_BOLD)
            except Exception:
                pass
            row += 1
        row += 1

        # Split remaining into two columns
        col2 = w // 2

        # ── Meeting activity chart (left) ──────────────────────────
        left_row = row
        try:
            win.addstr(left_row, 2, "Meetings / Month (last 8)", C_CYAN | C_BOLD)
        except Exception:
            pass
        left_row += 1
        months = list(reversed(d.get("months", [])))
        chart = bar_chart(months, width=min(25, col2 - 30), max_label=7)
        for line in chart:
            if left_row >= h - 2:
                break
            try:
                win.addstr(left_row, 2, line[:col2 - 4], C_WHITE)
            except Exception:
                pass
            left_row += 1

        # ── Feed status chart (right) ──────────────────────────────
        right_row = row
        try:
            win.addstr(right_row, col2, "Feed Items by Status", C_CYAN | C_BOLD)
        except Exception:
            pass
        right_row += 1
        for sc, cnt in d.get("feed_status", []):
            if right_row >= h - 2:
                break
            bar = "█" * min(cnt, 20)
            attr = feed_status_color(sc)
            try:
                win.addstr(right_row, col2, f"  {sc:<10}", C_WHITE)
                win.addstr(right_row, col2 + 14, f"{bar} {cnt}", attr)
            except Exception:
                pass
            right_row += 1

        # ── Recent feed items ──────────────────────────────────────
        bottom_row = max(left_row, right_row) + 1
        if bottom_row < h - 3:
            try:
                win.addstr(bottom_row, 2, "Recent Feed Items", C_CYAN | C_BOLD)
            except Exception:
                pass
            bottom_row += 1
            for slug, headline, sc, dt in d.get("recent_feed", []):
                if bottom_row >= h - 2:
                    break
                attr = feed_status_color(sc)
                line = f"  {dt}  {slug:<28}  {headline}"
                try:
                    win.addstr(bottom_row, 2, line[:w - 4], attr)
                except Exception:
                    pass
                bottom_row += 1

    def handle_key(self, key: int) -> Optional[str]:
        if key == ord('r'):
            self.refresh()
        return None


# ── Tab: Orgs ─────────────────────────────────────────────────────────────────

class OrgsTab:
    NAME = "Orgs"
    KEY = '2'

    def __init__(self):
        self.orgs: list[dict] = []
        self.filtered: list[dict] = []
        self.scroll = ScrollList()
        self.filter_str = ""
        self.loaded = False

    def refresh(self):
        self.orgs = load_orgs()
        self._apply_filter()
        self.loaded = True

    def _apply_filter(self):
        f = self.filter_str.lower()
        self.filtered = [o for o in self.orgs
                         if not f or f in o["slug"] or f in (o["name"] or "").lower()
                         or f in (o["status"] or "")]

    def draw(self, win, h: int, w: int):
        if not self.loaded:
            try:
                win.addstr(2, 2, "Loading...", C_DIM)
            except Exception:
                pass
            return

        visible = h - 4
        self.scroll.clamp(len(self.filtered), visible)

        # Header
        hdr = f"  {'Org Slug':<32} {'Level':<10} {'Status':<9} {'Meetings':>8} {'Feed':>5} {'Last Meeting':<12}"
        try:
            win.addstr(1, 0, hdr[:w], C_CYAN | C_BOLD)
        except Exception:
            pass

        for i, org in enumerate(self.filtered[self.scroll.offset:self.scroll.offset + visible]):
            y = i + 2
            if y >= h - 1:
                break
            idx = i + self.scroll.offset
            is_sel = (idx == self.scroll.cursor)
            slug  = org["slug"][:30]
            level = LEVEL_LABELS.get(org["lvl_id"], "?")[:8]
            status = org["status"][:7]
            mtgs  = str(org["meetings"])
            feed  = str(org["feed_items"])
            last  = org["last_date"][:10]

            line = f"  {slug:<32} {level:<10} {status:<9} {mtgs:>8} {feed:>5} {last:<12}"
            attr = C_SELECTED if is_sel else coverage_color(org["status"])
            if is_sel:
                attr = C_SELECTED
            try:
                win.addstr(y, 0, line[:w], attr)
            except Exception:
                pass

        # Footer filter hint
        if self.filter_str:
            try:
                win.addstr(h - 1, 2, f"Filter: {self.filter_str}  (Esc to clear)", C_YELLOW)
            except Exception:
                pass

    def handle_key(self, key: int) -> Optional[str]:
        n = len(self.filtered)
        visible = 20  # approximate; updated in draw
        if key in (ord('j'), curses.KEY_DOWN):
            self.scroll.move(1, n, 30)
        elif key in (ord('k'), curses.KEY_UP):
            self.scroll.move(-1, n, 30)
        elif key in (ord('g'), curses.KEY_HOME):
            self.scroll.jump(0, n, 30)
        elif key in (ord('G'), curses.KEY_END):
            self.scroll.jump(n - 1, n, 30)
        elif key == curses.KEY_NPAGE:
            self.scroll.move(15, n, 30)
        elif key == curses.KEY_PPAGE:
            self.scroll.move(-15, n, 30)
        elif key == ord('r'):
            self.refresh()
        elif key == 27:
            self.filter_str = ""
            self._apply_filter()
        elif key == 10:
            return "open_org"
        return None

    def selected_org(self) -> Optional[dict]:
        if self.filtered and 0 <= self.scroll.cursor < len(self.filtered):
            return self.filtered[self.scroll.cursor]
        return None


# ── Tab: Meetings ─────────────────────────────────────────────────────────────

class MeetingsTab:
    NAME = "Meetings"
    KEY = '3'

    def __init__(self):
        self.meetings: list[dict] = []
        self.filtered: list[dict] = []
        self.scroll = ScrollList()
        self.filter_str = ""
        self.current_org: Optional[dict] = None
        self.loaded = False

    def refresh(self, org: Optional[dict] = None):
        if org:
            self.current_org = org
        org_id = self.current_org["org_id"] if self.current_org else None
        self.meetings = load_meetings(org_id)
        self._apply_filter()
        self.loaded = True

    def _apply_filter(self):
        f = self.filter_str.lower()
        self.filtered = [m for m in self.meetings
                         if not f or f in m["title"].lower()
                         or f in m["date"] or f in m["slug"]]

    def draw(self, win, h: int, w: int):
        if not self.loaded:
            try:
                win.addstr(2, 2, "Loading...", C_DIM)
            except Exception:
                pass
            return

        visible = h - 4
        self.scroll.clamp(len(self.filtered), visible)

        # Header
        org_label = self.current_org["slug"] if self.current_org else "all orgs"
        hdr = f"  {'Date':<12} {'Org':<26} {'Status':<12} {'Title'}"
        try:
            win.addstr(0, 0, f" Meetings — {org_label}  ({len(self.filtered)} shown)"[:w], C_CYAN | C_BOLD)
            win.addstr(1, 0, hdr[:w], C_CYAN)
        except Exception:
            pass

        for i, mtg in enumerate(self.filtered[self.scroll.offset:self.scroll.offset + visible]):
            y = i + 2
            if y >= h - 1:
                break
            idx = i + self.scroll.offset
            is_sel = (idx == self.scroll.cursor)
            has_summary = bool(mtg["summary"])
            ai_mark = "✓" if has_summary else " "
            title = mtg["title"][:w - 56] if w > 60 else mtg["title"][:20]
            line = f"  {mtg['date']:<12} {mtg['slug']:<26} {mtg['status']:<12} {ai_mark} {title}"
            if is_sel:
                attr = C_SELECTED
            elif has_summary:
                attr = C_GREEN | C_DIM
            else:
                attr = C_WHITE
            try:
                win.addstr(y, 0, line[:w], attr)
            except Exception:
                pass

        if self.filter_str:
            try:
                win.addstr(h - 1, 2, f"Filter: {self.filter_str}  (Esc to clear)", C_YELLOW)
            except Exception:
                pass

    def handle_key(self, key: int) -> Optional[str]:
        n = len(self.filtered)
        if key in (ord('j'), curses.KEY_DOWN):
            self.scroll.move(1, n, 30)
        elif key in (ord('k'), curses.KEY_UP):
            self.scroll.move(-1, n, 30)
        elif key in (ord('g'), curses.KEY_HOME):
            self.scroll.jump(0, n, 30)
        elif key in (ord('G'), curses.KEY_END):
            self.scroll.jump(n - 1, n, 30)
        elif key == curses.KEY_NPAGE:
            self.scroll.move(15, n, 30)
        elif key == curses.KEY_PPAGE:
            self.scroll.move(-15, n, 30)
        elif key == ord('r'):
            self.refresh()
        elif key == 27:
            self.filter_str = ""
            self._apply_filter()
        elif key == 10:
            return "open_meeting"
        return None

    def selected_meeting(self) -> Optional[dict]:
        if self.filtered and 0 <= self.scroll.cursor < len(self.filtered):
            return self.filtered[self.scroll.cursor]
        return None

    def meeting_detail_lines(self, mtg: dict) -> list[str]:
        lines = [
            f"Date:    {mtg['date']}",
            f"Org:     {mtg['slug']}",
            f"Title:   {mtg['title']}",
            f"Status:  {mtg['status']}",
            "",
        ]
        if mtg["agenda_url"]:
            lines.append(f"Agenda:  {mtg['agenda_url']}")
        if mtg["minutes_url"]:
            lines.append(f"Minutes: {mtg['minutes_url']}")
        if mtg["summary"]:
            lines += ["", "── AI Summary ──────────────────────────────────────────────", ""]
            for para in mtg["summary"].split("\n"):
                lines += textwrap.wrap(para, 76) or [""]
        return lines


# ── Tab: Feed ─────────────────────────────────────────────────────────────────

class FeedTab:
    NAME = "Feed"
    KEY = '4'

    def __init__(self):
        self.items: list[dict] = []
        self.filtered: list[dict] = []
        self.scroll = ScrollList()
        self.filter_str = ""
        self.loaded = False

    def refresh(self):
        self.items = load_feed()
        self._apply_filter()
        self.loaded = True

    def _apply_filter(self):
        f = self.filter_str.lower()
        self.filtered = [item for item in self.items
                         if not f or f in item["headline"].lower()
                         or f in item["slug"] or f in item["date"]
                         or f in (item["status_class"] or "")]

    def draw(self, win, h: int, w: int):
        if not self.loaded:
            try:
                win.addstr(2, 2, "Loading...", C_DIM)
            except Exception:
                pass
            return

        visible = h - 4
        self.scroll.clamp(len(self.filtered), visible)

        hdr = f"  {'Date':<12} {'Org':<26} {'Status':<10} {'Headline'}"
        try:
            win.addstr(0, 0, f" Feed Items ({len(self.filtered)} shown)"[:w], C_CYAN | C_BOLD)
            win.addstr(1, 0, hdr[:w], C_CYAN)
        except Exception:
            pass

        for i, item in enumerate(self.filtered[self.scroll.offset:self.scroll.offset + visible]):
            y = i + 2
            if y >= h - 1:
                break
            idx = i + self.scroll.offset
            is_sel = (idx == self.scroll.cursor)
            headline = item["headline"][:w - 52] if w > 56 else item["headline"][:20]
            line = f"  {item['date']:<12} {item['slug']:<26} {item['label']:<10} {headline}"
            if is_sel:
                attr = C_SELECTED
            else:
                attr = feed_status_color(item["status_class"])
            try:
                win.addstr(y, 0, line[:w], attr)
            except Exception:
                pass

        if self.filter_str:
            try:
                win.addstr(h - 1, 2, f"Filter: {self.filter_str}  (Esc to clear)", C_YELLOW)
            except Exception:
                pass

    def handle_key(self, key: int) -> Optional[str]:
        n = len(self.filtered)
        if key in (ord('j'), curses.KEY_DOWN):
            self.scroll.move(1, n, 30)
        elif key in (ord('k'), curses.KEY_UP):
            self.scroll.move(-1, n, 30)
        elif key in (ord('g'), curses.KEY_HOME):
            self.scroll.jump(0, n, 30)
        elif key in (ord('G'), curses.KEY_END):
            self.scroll.jump(n - 1, n, 30)
        elif key == curses.KEY_NPAGE:
            self.scroll.move(15, n, 30)
        elif key == curses.KEY_PPAGE:
            self.scroll.move(-15, n, 30)
        elif key == ord('r'):
            self.refresh()
        elif key == 27:
            self.filter_str = ""
            self._apply_filter()
        elif key == 10:
            return "open_feed"
        return None

    def selected_item(self) -> Optional[dict]:
        if self.filtered and 0 <= self.scroll.cursor < len(self.filtered):
            return self.filtered[self.scroll.cursor]
        return None

    def item_detail_lines(self, item: dict) -> list[str]:
        lines = [
            f"Date:    {item['date']}",
            f"Org:     {item['slug']}",
            f"Status:  {item['label']} ({item['status_class']})",
            "",
            "── Headline ──────────────────────────────────────────────────────",
            "",
        ]
        lines += textwrap.wrap(item["headline"], 76) or ["(no headline)"]
        if item["body"]:
            lines += ["", "── Body ──────────────────────────────────────────────────────────", ""]
            for para in item["body"].split("\n"):
                lines += textwrap.wrap(para, 76) or [""]
        return lines


# ── Tab: Pipeline ─────────────────────────────────────────────────────────────

class PipelineTab:
    NAME = "Pipeline"
    KEY = '5'

    def __init__(self):
        self.orgs: list[dict] = []
        self.org_scroll = ScrollList()
        self.op_cursor = 0
        self.focus = "orgs"   # "orgs" | "ops" | "output"
        self.output_lines: list[str] = []
        self.output_scroll = 0
        self.running = False
        self.proc: Optional[subprocess.Popen] = None
        self.loaded = False
        self.since_days = 30

    def refresh(self):
        self.orgs = load_orgs()
        self.loaded = True

    def _selected_org(self) -> Optional[dict]:
        if self.orgs and 0 <= self.org_scroll.cursor < len(self.orgs):
            return self.orgs[self.org_scroll.cursor]
        return None

    def _selected_op(self) -> Optional[tuple[str, str]]:
        if 0 <= self.op_cursor < len(PIPELINE_OPS):
            return PIPELINE_OPS[self.op_cursor]
        return None

    def _build_cmd(self, org_slug: str, op: str) -> list[str]:
        pd = str(PIPELINE_DIR)
        if op == "scrape":
            return ["python3", str(SCRAPERS_DIR / "run.py"),
                    "--slug", org_slug, "--start",
                    (date.today() - timedelta(days=self.since_days)).isoformat()]
        elif op == "extract":
            state = org_slug.rsplit("-", 1)[-1]
            return ["python3", "-m", "opencommunity.extract.pdf_extract",
                    "--segment-dir", str(SCRAPERS_DIR / "output" / state),
                    "--slug", org_slug, "--since-days", str(self.since_days),
                    "--skip-existing", "--max-pages", "40"]
        elif op == "ai-tag":
            return [str(PIPELINE_DIR / "oc-ai-tag.py"),
                    "--org", org_slug, "--since-days", str(self.since_days)]
        elif op == "ingest":
            return ["python3", str(PIPELINE_DIR / "oc-ingest.py"),
                    "--org", org_slug, "--since-days", str(self.since_days)]
        elif op == "sync":
            return ["bash", str(PIPELINE_DIR / "cascade-sync.sh")]
        elif op == "youtube":
            return ["python3", str(PIPELINE_DIR / "oc-youtube-analyze.py"),
                    "--org", org_slug]
        elif op == "wake-ai":
            return ["bash", str(PIPELINE_DIR / "wake-ai.sh")]
        elif op == "full":
            return ["bash", str(PIPELINE_DIR / "oc-pipeline.sh"),
                    "--org", org_slug, "--since-days", str(self.since_days)]
        return []

    def start_op(self):
        if self.running:
            return
        org = self._selected_org()
        op_pair = self._selected_op()
        if not op_pair:
            return
        op, _ = op_pair
        org_slug = org["slug"] if org else "cascade-township-mi"
        cmd = self._build_cmd(org_slug, op)
        if not cmd:
            return
        self.output_lines = [f"$ {' '.join(cmd)}", ""]
        self.output_scroll = 0
        self.running = True

        def run():
            try:
                env = os.environ.copy()
                env["SCRAPERS_DIR"] = str(SCRAPERS_DIR)
                self.proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, bufsize=1, env=env,
                    cwd=str(PIPELINE_DIR),
                )
                for line in self.proc.stdout:
                    self.output_lines.append(line.rstrip())
                    self.output_scroll = max(0, len(self.output_lines) - 20)
                self.proc.wait()
                rc = self.proc.returncode
                self.output_lines += ["", f"── Exit code: {rc} ──"]
            except Exception as e:
                self.output_lines += [f"Error: {e}"]
            finally:
                self.running = False
                self.proc = None

        threading.Thread(target=run, daemon=True).start()

    def stop_op(self):
        if self.proc:
            try:
                self.proc.terminate()
            except Exception:
                pass
        self.running = False

    def draw(self, win, h: int, w: int):
        if not self.loaded:
            try:
                win.addstr(2, 2, "Loading...", C_DIM)
            except Exception:
                pass
            return

        col1_w = 30
        col2_w = 36
        col3_start = col1_w + col2_w
        col3_w = max(1, w - col3_start)

        # ── Column 1: Org list ─────────────────────────────────────
        try:
            hdr_attr = C_TAB_ACTIVE if self.focus == "orgs" else C_CYAN
            win.addstr(0, 0, " Org "[:col1_w], hdr_attr)
        except Exception:
            pass

        visible_orgs = h - 3
        self.org_scroll.clamp(len(self.orgs), visible_orgs)
        for i, org in enumerate(self.orgs[self.org_scroll.offset:self.org_scroll.offset + visible_orgs]):
            y = i + 1
            if y >= h - 1:
                break
            idx = i + self.org_scroll.offset
            is_sel = (idx == self.org_scroll.cursor)
            line = f" {org['slug'][:col1_w - 3]}"
            if is_sel and self.focus == "orgs":
                attr = C_SELECTED
            elif is_sel:
                attr = C_YELLOW
            else:
                attr = coverage_color(org["status"])
            try:
                win.addstr(y, 0, line.ljust(col1_w)[:col1_w], attr)
            except Exception:
                pass

        # ── Column 2: Operation list ───────────────────────────────
        try:
            hdr_attr = C_TAB_ACTIVE if self.focus == "ops" else C_CYAN
            win.addstr(0, col1_w, " Operation "[:col2_w], hdr_attr)
        except Exception:
            pass

        for i, (op_key, op_desc) in enumerate(PIPELINE_OPS):
            y = i + 1
            if y >= h - 1:
                break
            is_sel = (i == self.op_cursor)
            line = f" {op_key:<12} {op_desc[:col2_w - 16]}"
            if is_sel and self.focus == "ops":
                attr = C_SELECTED
            elif is_sel:
                attr = C_YELLOW
            else:
                attr = C_WHITE
            try:
                win.addstr(y, col1_w, line.ljust(col2_w)[:col2_w], attr)
            except Exception:
                pass

        # ── Column 3: Output ───────────────────────────────────────
        try:
            status_s = " [RUNNING] " if self.running else " [idle] "
            hdr_attr = C_TAB_ACTIVE if self.focus == "output" else C_CYAN
            win.addstr(0, col3_start, (" Output" + status_s)[:col3_w], hdr_attr)
        except Exception:
            pass

        visible_out = h - 3
        total_out = len(self.output_lines)
        # Auto-scroll to bottom while running
        if self.running:
            self.output_scroll = max(0, total_out - visible_out)
        for i, line in enumerate(self.output_lines[self.output_scroll:self.output_scroll + visible_out]):
            y = i + 1
            if y >= h - 1:
                break
            attr = C_GREEN if self.running else C_WHITE
            if "error" in line.lower() or "Exit code: 1" in line:
                attr = C_RED
            elif "warning" in line.lower():
                attr = C_YELLOW
            try:
                win.addstr(y, col3_start, (" " + line)[:col3_w], attr)
            except Exception:
                pass

        # Hints at bottom
        org = self._selected_org()
        op_pair = self._selected_op()
        hint = ""
        if org and op_pair:
            hint = f"  Ready: {op_pair[0]} on {org['slug']}  | Enter:run  s:stop  Tab:switch focus"
        try:
            win.addstr(h - 1, 0, hint[:w], C_STATUSBAR)
        except Exception:
            pass

    def handle_key(self, key: int) -> Optional[str]:
        n_orgs = len(self.orgs)
        n_ops = len(PIPELINE_OPS)
        visible = 25

        if key == 9:  # Tab — cycle focus
            self.focus = {"orgs": "ops", "ops": "output", "output": "orgs"}[self.focus]
        elif key == ord('r'):
            self.refresh()

        elif self.focus == "orgs":
            if key in (ord('j'), curses.KEY_DOWN):
                self.org_scroll.move(1, n_orgs, visible)
            elif key in (ord('k'), curses.KEY_UP):
                self.org_scroll.move(-1, n_orgs, visible)
            elif key in (ord('g'), curses.KEY_HOME):
                self.org_scroll.jump(0, n_orgs, visible)
            elif key in (ord('G'), curses.KEY_END):
                self.org_scroll.jump(n_orgs - 1, n_orgs, visible)
            elif key == 10:
                self.focus = "ops"

        elif self.focus == "ops":
            if key in (ord('j'), curses.KEY_DOWN):
                self.op_cursor = min(self.op_cursor + 1, n_ops - 1)
            elif key in (ord('k'), curses.KEY_UP):
                self.op_cursor = max(self.op_cursor - 1, 0)
            elif key == 10:
                self.start_op()
                self.focus = "output"

        elif self.focus == "output":
            visible_out = 20
            total_out = len(self.output_lines)
            if key in (ord('j'), curses.KEY_DOWN):
                self.output_scroll = min(self.output_scroll + 1, max(0, total_out - visible_out))
            elif key in (ord('k'), curses.KEY_UP):
                self.output_scroll = max(self.output_scroll - 1, 0)
            elif key in (ord('g'), curses.KEY_HOME):
                self.output_scroll = 0
            elif key in (ord('G'), curses.KEY_END):
                self.output_scroll = max(0, total_out - visible_out)
            elif key == ord('s'):
                self.stop_op()

        return None


# ── Tab: Help ─────────────────────────────────────────────────────────────────

HELP_LINES = """
OpenCommunity TUI — oc-tui.py
══════════════════════════════════════════════════════════════════════════════════

GLOBAL KEYS
  1-6         Switch tabs (Dashboard / Orgs / Meetings / Feed / Pipeline / Help)
  Tab         In Pipeline tab: cycle focus between Org list → Ops → Output
  q           Quit (from any tab)
  r           Refresh data for the current tab
  /           Open filter prompt (Orgs / Meetings / Feed tabs)
  Esc         Clear filter / go back from detail view

NAVIGATION (all list tabs)
  j / ↓       Move down one row
  k / ↑       Move up one row
  PgDn / PgUp Scroll one page
  g / Home    Jump to top
  G / End     Jump to bottom
  Enter       Open detail view (Meetings / Feed) or drill into org (Orgs)

DASHBOARD TAB [1]
  Shows: AI backend status, corpus totals, meeting activity per month (bar chart),
  feed item status distribution, recent feed items.
  r — refresh all data (re-pings backends)

ORGS TAB [2]
  Lists all active gov_org rows with: level, coverage status, meeting count,
  feed item count, last meeting date.
  Enter — drill into Meetings tab for the selected org.
  Color coding:  green = full  |  yellow = partial  |  dim = stub

MEETINGS TAB [3]
  Browses gov_meeting rows for the selected org (or all orgs).
  ✓ mark = meeting has an AI summary.
  Enter — show full detail: dates, URLs, AI summary.
  / — filter by keyword in title, date, or org slug.

FEED TAB [4]
  Browses published gov_feed_item rows, newest first.
  Enter — show full headline + body text.
  Color coding:  green = positive decision  |  red = negative/denial
                 yellow = pending           |  white = neutral

PIPELINE TAB [5]
  Left panel: select org. Middle panel: select operation. Right panel: live output.
  Tab — cycle focus between the three panels.
  Enter — when focus is on Ops panel: start the selected operation.
  s — stop a running operation (sends SIGTERM to subprocess).

  Operations:
    scrape    Pull new records from gov website via opencommunity-scrapers run.py
    extract   Download + extract text/signals from PDFs
    ai-tag    Run gov-tag and gov-alert via ai.sh on extracted docs
    ingest    Upsert meetings + feed items into dev_dbt (oc-ingest.py)
    sync      Push dev_dbt rows → prod_dbt (cascade-sync.sh)
    youtube   Analyze YouTube recordings for this org (oc-youtube-analyze.py)
    wake-ai   Send Wake-on-LAN magic packet to the AI box (192.168.8.30)
    full      End-to-end: scrape → extract → AI tag → ingest → sync

DATABASE
  Connects to dev_dbt on localhost.
  Env overrides: DB_HOST, DB_USER, DB_PASS, DB_NAME

AI BACKENDS
  Ollama   http://192.168.8.30:11434   (primary, gemma3:4b / qwen2.5:7b)
  LMStudio http://192.168.8.30:1234    (fallback, OpenAI-compatible API)
  Dashboard tab pings both on load and on 'r'.

SCRAPERS DIR
  Default: /home/trent/opencommunity-scrapers
  Override: SCRAPERS_DIR env var
""".strip().split("\n")


class HelpTab:
    NAME = "Help"
    KEY = '6'

    def __init__(self):
        self.offset = 0

    def draw(self, win, h: int, w: int):
        visible = h - 3
        for i, line in enumerate(HELP_LINES[self.offset:self.offset + visible]):
            if i + 1 >= h - 1:
                break
            try:
                if line.startswith("══") or (line and line == line.upper() and line.strip()):
                    attr = C_CYAN | C_BOLD
                elif line.startswith("  ") and "—" in line:
                    attr = C_WHITE
                else:
                    attr = C_WHITE
                win.addstr(i + 1, 1, line[:w - 2], attr)
            except Exception:
                pass

    def handle_key(self, key: int) -> Optional[str]:
        visible = 20
        n = len(HELP_LINES)
        if key in (ord('j'), curses.KEY_DOWN):
            self.offset = min(self.offset + 1, max(0, n - visible))
        elif key in (ord('k'), curses.KEY_UP):
            self.offset = max(self.offset - 1, 0)
        elif key in (ord('g'), curses.KEY_HOME):
            self.offset = 0
        elif key in (ord('G'), curses.KEY_END):
            self.offset = max(0, n - visible)
        return None


# ── Main TUI controller ───────────────────────────────────────────────────────

TABS = ["Dashboard", "Orgs", "Meetings", "Feed", "Pipeline", "Help"]
TAB_KEYS = {'1': 0, '2': 1, '3': 2, '4': 3, '5': 4, '6': 5}


class App:
    def __init__(self, start_tab: int = 0, start_org: Optional[str] = None):
        self.tab_idx = start_tab
        self.start_org = start_org
        self.dashboard = DashboardTab()
        self.orgs_tab = OrgsTab()
        self.meetings_tab = MeetingsTab()
        self.feed_tab = FeedTab()
        self.pipeline_tab = PipelineTab()
        self.help_tab = HelpTab()
        self._tabs = [self.dashboard, self.orgs_tab, self.meetings_tab,
                      self.feed_tab, self.pipeline_tab, self.help_tab]
        self.status_msg = ""
        self.status_until = 0.0

    def set_status(self, msg: str, secs: float = 3.0):
        self.status_msg = msg
        self.status_until = time.time() + secs

    def current_tab(self):
        return self._tabs[self.tab_idx]

    def run(self, stdscr):
        init_colors()
        curses.curs_set(0)
        stdscr.nodelay(False)
        stdscr.timeout(500)

        # Initial data load
        self.dashboard.refresh()
        self.orgs_tab.refresh()
        self.feed_tab.refresh()
        self.pipeline_tab.refresh()

        if self.start_org:
            orgs = load_orgs()
            target = next((o for o in orgs if o["slug"] == self.start_org), None)
            if target:
                self.meetings_tab.refresh(target)
            else:
                self.meetings_tab.refresh()
        else:
            self.meetings_tab.refresh()

        while True:
            h, w = stdscr.getmaxyx()
            stdscr.erase()

            # ── Tab bar ─────────────────────────────────────────────
            tab_row = ""
            for i, name in enumerate(TABS):
                label = f" {i+1}:{name} "
                tab_row += label
            try:
                stdscr.addstr(0, 0, " " * w, C_TAB_NORM)
                x = 0
                for i, name in enumerate(TABS):
                    label = f" {i+1}:{name} "
                    attr = C_TAB_ACTIVE if i == self.tab_idx else C_TAB_NORM
                    stdscr.addstr(0, x, label, attr)
                    x += len(label)
                title = "  oc-tui  OpenCommunity Pipeline Dashboard"
                if x + len(title) < w:
                    stdscr.addstr(0, x, title, C_TAB_NORM)
            except Exception:
                pass

            # ── Content area ─────────────────────────────────────────
            content_h = h - 2
            try:
                content_win = stdscr.derwin(content_h, w, 1, 0)
            except Exception:
                content_win = stdscr
            try:
                self.current_tab().draw(content_win, content_h, w)
            except Exception as e:
                try:
                    content_win.addstr(2, 2, f"Draw error: {e}", C_RED)
                except Exception:
                    pass

            # ── Status bar ───────────────────────────────────────────
            if time.time() < self.status_until and self.status_msg:
                bar = self.status_msg
            else:
                ct = self.current_tab()
                tab_name = ct.NAME
                hints = {
                    "Dashboard": "r:refresh  1-6:tabs  q:quit",
                    "Orgs":      "j/k:nav  Enter:drill  /:filter  r:refresh",
                    "Meetings":  "j/k:nav  Enter:detail  /:filter  Esc:clear  r:refresh",
                    "Feed":      "j/k:nav  Enter:detail  /:filter  Esc:clear  r:refresh",
                    "Pipeline":  "Tab:focus  Enter:run  s:stop  r:refresh",
                    "Help":      "j/k:scroll  g/G:top/bottom",
                }.get(tab_name, "q:quit")
                bar = f"  {tab_name}  |  {hints}"
            try:
                stdscr.addstr(h - 1, 0, bar.ljust(w)[:w], C_STATUSBAR)
            except Exception:
                pass

            stdscr.refresh()

            key = stdscr.getch()
            if key == -1:  # timeout
                continue

            # ── Global key handling ──────────────────────────────────
            if key == ord('q'):
                if self.pipeline_tab.running:
                    self.pipeline_tab.stop_op()
                break

            if key in map(ord, TAB_KEYS.keys()):
                new_idx = TAB_KEYS[chr(key)]
                if new_idx != self.tab_idx:
                    self.tab_idx = new_idx
                    # Lazy load pipeline orgs when first opened
                    if new_idx == 4 and not self.pipeline_tab.loaded:
                        self.pipeline_tab.refresh()
                continue

            if key == ord('/'):
                ct = self.current_tab()
                if hasattr(ct, 'filter_str'):
                    ct.filter_str = prompt_filter(stdscr, h, w, ct.filter_str)
                    ct._apply_filter()
                    ct.scroll.cursor = 0
                    ct.scroll.offset = 0
                continue

            # ── Per-tab key handling ─────────────────────────────────
            ct = self.current_tab()
            action = ct.handle_key(key)

            if action == "open_org":
                org = self.orgs_tab.selected_org()
                if org:
                    self.set_status(f"Loading meetings for {org['slug']}…")
                    self.meetings_tab.refresh(org)
                    self.tab_idx = 2

            elif action == "open_meeting":
                mtg = self.meetings_tab.selected_meeting()
                if mtg:
                    lines = self.meetings_tab.meeting_detail_lines(mtg)
                    title = f"{mtg['date']} — {mtg['title'][:60]}"
                    show_detail(stdscr, title, lines)

            elif action == "open_feed":
                item = self.feed_tab.selected_item()
                if item:
                    lines = self.feed_tab.item_detail_lines(item)
                    title = f"{item['date']} — {item['headline'][:60]}"
                    show_detail(stdscr, title, lines)


# ── Entrypoint ────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="OpenCommunity pipeline TUI")
    ap.add_argument("--org",       metavar="SLUG", help="Open Meetings tab for this org")
    ap.add_argument("--feed",      action="store_true", help="Open Feed tab")
    ap.add_argument("--pipeline",  action="store_true", help="Open Pipeline tab")
    ap.add_argument("--dashboard", action="store_true", help="Open Dashboard tab (default)")
    args = ap.parse_args()

    start_tab = 0
    if args.feed:
        start_tab = 3
    elif args.pipeline:
        start_tab = 4
    elif args.org:
        start_tab = 2

    app = App(start_tab=start_tab, start_org=args.org)

    try:
        curses.wrapper(app.run)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
