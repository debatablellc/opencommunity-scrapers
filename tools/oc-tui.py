#!/usr/bin/env python3
"""
oc-tui — OpenCommunity terminal dashboard

  python tools/oc-tui.py                          # auto-detect output/
  python tools/oc-tui.py --segment-dir output/mi  # explicit data directory
  python tools/oc-tui.py --db output/opencommunity.duckdb

Tabs  1-Home  2-Records  3-Pipeline  4-Reports  5-Help
"""
from __future__ import annotations

import argparse
import curses
import importlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

# ── Paths ──────────────────────────────────────────────────────────────────────

_ROOT = Path(__file__).resolve().parents[1]
_AI   = _ROOT / "ai" / "ai.sh"
_PY   = sys.executable

_SEGMENT_FALLBACKS = ["output/mi", "output/oh", "output/ca", "output"]
_REGISTRY_DIR      = _ROOT / "registry"

OLLAMA_URL   = os.environ.get("OLLAMA_API",   "http://localhost:11434")
LMSTUDIO_URL = os.environ.get("LMSTUDIO_API", "http://localhost:1234")

# ── Color pairs ───────────────────────────────────────────────────────────────

_HDR   = 1
_SEL   = 2
_DIM   = 3
_GREEN = 4
_GOLD  = 5
_CYAN  = 6
_RED   = 7

def _init_colors():
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(_HDR,   curses.COLOR_WHITE,  curses.COLOR_BLUE)
    curses.init_pair(_SEL,   curses.COLOR_BLACK,  curses.COLOR_WHITE)
    curses.init_pair(_DIM,   curses.COLOR_WHITE,  -1)
    curses.init_pair(_GREEN, curses.COLOR_GREEN,  -1)
    curses.init_pair(_GOLD,  curses.COLOR_YELLOW, -1)
    curses.init_pair(_CYAN,  curses.COLOR_CYAN,   -1)
    curses.init_pair(_RED,   curses.COLOR_RED,    -1)

# ── DuckDB ────────────────────────────────────────────────────────────────────

_con     = None
_db_path: Optional[Path] = None

def db_open(path: Path):
    global _con, _db_path
    import duckdb
    _db_path = path
    if _con:
        try: _con.close()
        except: pass
    # Read-only so subprocess rebuilds can write to the same file without blocking
    _con = duckdb.connect(str(path), read_only=True)

def db_close():
    global _con
    if _con:
        try: _con.close()
        except: pass
        _con = None

def db_reopen():
    if _db_path:
        db_open(_db_path)

def db_q(sql: str, params: list = []) -> list:
    if _con is None:
        return []
    try:
        return _con.execute(sql, params).fetchall()
    except Exception:
        return []

def db_one(sql: str, params: list = []):
    r = db_q(sql, params)
    return r[0] if r else None

# ── AI backend probe ──────────────────────────────────────────────────────────

def _probe_ai() -> tuple[Optional[str], str]:
    for name, base, path, pick in [
        ("ollama",   OLLAMA_URL,   "/api/tags",  lambda d: ((d.get("models") or [{}])[0].get("name", ""))),
        ("lmstudio", LMSTUDIO_URL, "/v1/models", lambda d: ((d.get("data")   or [{}])[0].get("id",   ""))),
    ]:
        try:
            with urllib.request.urlopen(base + path, timeout=2) as r:
                return name, pick(json.loads(r.read()))
        except Exception:
            continue
    return None, ""

# ── Task runner ───────────────────────────────────────────────────────────────

class TaskRunner:
    def __init__(self):
        self.lines:      list[str]     = []
        self.running:    bool          = False
        self.done:       bool          = False
        self.returncode: Optional[int] = None
        self._q: queue.Queue           = queue.Queue()

    def start(self, cmd: list, label: str = ""):
        self.lines      = [f"▸  {label or ' '.join(str(c) for c in cmd)}", ""]
        self.running    = True
        self.done       = False
        self.returncode = None
        threading.Thread(target=self._run, args=(cmd,), daemon=True).start()

    def start_fn(self, fn, label: str = "", **kwargs):
        """Run an arbitrary callable in a background thread.
        The callable must accept `runner` as its first keyword argument."""
        self.lines      = [f"▸  {label}", ""]
        self.running    = True
        self.done       = False
        self.returncode = None
        threading.Thread(target=fn, kwargs={"runner": self, **kwargs}, daemon=True).start()

    def start_url(self, task: str, url: str, label: str = ""):
        """Download url to a temp file, then run ai.sh on it.
        ai.sh only accepts local files, not remote URLs.
        """
        self.lines      = [f"▸  {label}", ""]
        self.running    = True
        self.done       = False
        self.returncode = None
        threading.Thread(target=self._run_url, args=(task, url), daemon=True).start()

    def _run_url(self, task: str, url: str):
        import tempfile, urllib.request, urllib.error
        tmp_path = None
        try:
            self._q.put(f"↓  Downloading {url[:70]}…")
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "opencommunity/0.1 (civic data project)"}
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                status = r.status
                ct     = r.headers.get("Content-Type", "")
                data   = r.read()

            if not data:
                self._q.put("✗  Empty response — document may have been removed")
                self._q.put(None); return

            # Pick extension from content-type or URL
            if "pdf" in ct.lower() or data[:4] == b"%PDF" or url.lower().endswith(".pdf"):
                suffix = ".pdf"
            elif "html" in ct.lower():
                suffix = ".html"
            else:
                suffix = ".txt"

            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
                f.write(data)
                tmp_path = f.name

            self._q.put(f"✓  Downloaded {len(data)//1024}KB  ({suffix[1:].upper()})")
            self._q.put("")
        except urllib.error.HTTPError as exc:
            self._q.put(f"✗  HTTP {exc.code} — document not found at this URL")
            if exc.code in (404, 410):
                self._q.put("   The government website may have moved or removed this document.")
                self._q.put("   Press s in Pipeline tab to re-scrape this body for a fresh URL.")
            self.returncode = 1
            self._q.put(None); return
        except Exception as exc:
            self._q.put(f"✗  Download failed: {exc}")
            self.returncode = 1
            self._q.put(None); return

        # Run ai.sh on the temp file
        try:
            proc = subprocess.Popen(
                ["bash", str(_AI), "-t", task, tmp_path],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, cwd=str(_ROOT),
            )
            for line in proc.stdout:
                self._q.put(line.rstrip())
            proc.wait()
            self.returncode = proc.returncode
        except Exception as exc:
            self._q.put(f"✗  ai.sh failed: {exc}")
        finally:
            if tmp_path:
                try: Path(tmp_path).unlink()
                except: pass
        self._q.put(None)

    def _run(self, cmd: list):
        try:
            proc = subprocess.Popen(
                [str(c) for c in cmd],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, cwd=str(_ROOT),
            )
            for line in proc.stdout:
                self._q.put(line.rstrip())
            proc.wait()
            self.returncode = proc.returncode
        except Exception as exc:
            self._q.put(f"✗  {exc}")
        self._q.put(None)

    def poll(self) -> bool:
        changed = False
        while True:
            try:
                item = self._q.get_nowait()
            except queue.Empty:
                break
            if item is None:
                self.running = False
                self.done    = True
                rc = self.returncode
                self.lines.append("")
                if rc == 0:
                    self.lines.append("✓  Complete")
                else:
                    self.lines.append(f"✗  Failed (exit {rc})")
            else:
                self.lines.append(item)
            changed = True
        return changed

    @property
    def status_line(self) -> str:
        if self.running: return f"⠿  Running…  ({len(self.lines)} lines)"
        if self.done:
            return f"{'✓' if self.returncode == 0 else '✗'}  Done  (exit {self.returncode})"
        return ""

# ── Registry ──────────────────────────────────────────────────────────────────

def load_registry() -> list[dict]:
    try:
        import yaml
    except ImportError:
        return []
    bodies = []
    for yf in sorted(_REGISTRY_DIR.glob("*.yaml")):
        try:
            entries = yaml.safe_load(yf.read_text()) or []
            for e in entries:
                if isinstance(e, dict) and e.get("org_slug"):
                    e.setdefault("_state", yf.stem)
                    bodies.append(e)
        except Exception:
            pass
    return sorted(bodies, key=lambda b: b.get("org_slug", ""))

# ── ScrollList ─────────────────────────────────────────────────────────────────

class ScrollList:
    def __init__(self):
        self.items:  list = []
        self.pos:    int  = 0
        self.offset: int  = 0

    def load(self, items: list):
        self.items  = items
        self.pos    = max(0, min(self.pos, len(items) - 1))
        self.offset = max(0, min(self.offset, self.pos))

    def move(self, delta: int, visible: int):
        if not self.items: return
        self.pos = max(0, min(len(self.items) - 1, self.pos + delta))
        if self.pos < self.offset:              self.offset = self.pos
        elif self.pos >= self.offset + visible: self.offset = self.pos - visible + 1

    def selected(self):
        return self.items[self.pos] if self.items and self.pos < len(self.items) else None

    def visible(self, n: int):
        for i in range(self.offset, min(self.offset + n, len(self.items))):
            yield i, i == self.pos, self.items[i]

# ── Drawing helpers ───────────────────────────────────────────────────────────

def _put(win, y: int, x: int, text: str, attr: int = 0):
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x < 0 or x >= w: return
    avail = w - x - 1
    if avail <= 0: return
    try:
        win.addstr(y, x, text[:avail], attr)
    except curses.error:
        pass

def _hline(win, y: int, w: int, attr: int = 0):
    _put(win, y, 0, "─" * (w - 1), attr)

def _ai_attr(line: str) -> int:
    if line.startswith("TIER 1"):           return curses.color_pair(_GREEN)
    if line.startswith("TIER 2"):           return curses.color_pair(_GOLD)
    if line[:1] in ('{', '}', '[', ']'):   return curses.color_pair(_CYAN)
    if line.startswith(("✗", "Error")):    return curses.color_pair(_RED)
    if line.startswith(("✓", "▸", "●")):  return curses.color_pair(_GREEN)
    return 0

# ── Status bar ────────────────────────────────────────────────────────────────

class StatusBar:
    def __init__(self):
        self.backend  = None
        self.model    = ""
        self.records  = 0
        self.segment  = ""
        self.updated  = "--:--"

    def refresh(self):
        self.backend, self.model = _probe_ai()
        r = db_one("SELECT COUNT(*) FROM meetings")
        self.records  = r[0] if r else 0
        self.updated  = time.strftime("%H:%M")

    def draw(self, win, y: int, w: int):
        ai = f" AI: {'●' if self.backend else '○'} {self.backend or 'not configured'}  {self.model} "
        ai_attr = curses.color_pair(_GREEN if self.backend else _GOLD)
        left  = f"  {self.records:,} records · {self.segment or 'no data'}"
        right = f" r:refresh  {self.updated} "
        _put(win, y, 0,              left,   curses.color_pair(_DIM))
        _put(win, y, len(left) + 1,  ai,     ai_attr)
        _put(win, y, w - len(right), right,  curses.color_pair(_DIM))

# ── Tab: Home ─────────────────────────────────────────────────────────────────

class HomeTab:
    label = "Home"
    key   = "1"

    def __init__(self):
        self._counts   = (0, 0, 0, 0)
        self._by_level = []
        self._top_tags = []
        self._recent   = []

    def refresh(self):
        r = db_one(
            "SELECT COUNT(DISTINCT org_slug), COUNT(*), "
            "SUM(CASE WHEN page_count IS NOT NULL THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN vote_records IS NOT NULL THEN 1 ELSE 0 END) "
            "FROM meetings"
        )
        self._counts = r if r else (0, 0, 0, 0)

        self._by_level = db_q(
            "SELECT coalesce(level,'other'), COUNT(*) "
            "FROM meetings GROUP BY 1 ORDER BY 2 DESC LIMIT 6"
        )
        self._top_tags = db_q(
            "SELECT tag, COUNT(*) AS n "
            "FROM (SELECT UNNEST(tags) AS tag FROM meetings) "
            "GROUP BY 1 ORDER BY 2 DESC LIMIT 10"
        )
        self._recent = db_q(
            "SELECT place, body_name, asset_type, meeting_date "
            "FROM meetings WHERE meeting_date IS NOT NULL "
            "ORDER BY meeting_date DESC LIMIT 10"
        )

    def draw(self, win, h, w):
        win.erase()
        y = 1

        # ── Summary numbers ──
        bodies, records, extracted, votes = self._counts
        nums = [
            (f"{bodies}",       "bodies"),
            (f"{records:,}",    "records"),
            (f"{extracted:,}",  "PDFs extracted"),
            (f"{votes:,}",      "with votes"),
        ]
        col_w = max(16, (w - 2) // len(nums))
        for i, (n, lbl) in enumerate(nums):
            cx = 1 + i * col_w
            _put(win, y,   cx, n,   curses.color_pair(_CYAN) | curses.A_BOLD)
            _put(win, y+1, cx, lbl, curses.color_pair(_DIM))
        y += 3
        _hline(win, y, w, curses.color_pair(_DIM)); y += 1

        # ── Two-column: coverage + topics ──
        half = max(20, (w - 2) // 2)
        _put(win, y, 1,        "Coverage by level",  curses.color_pair(_DIM))
        _put(win, y, half + 2, "Top topics",          curses.color_pair(_DIM))
        y += 1

        max_lv = self._by_level[0][1] if self._by_level else 1
        max_tg = self._top_tags[0][1] if self._top_tags  else 1
        rows   = max(len(self._by_level), len(self._top_tags))
        bar_w  = min(12, (half - 20))

        for i in range(rows):
            if y >= h - 7: break
            if i < len(self._by_level):
                lvl, cnt = self._by_level[i]
                bar = "█" * int(bar_w * cnt / max_lv)
                _put(win, y, 1, f"{lvl:<10} {cnt:>6}  {bar}", curses.color_pair(_CYAN))
            if i < len(self._top_tags):
                tag, tn = self._top_tags[i]
                tbar = "█" * int(bar_w * tn / max_tg)
                _put(win, y, half + 2, f"{tag:<18} {tn:>5}  {tbar}", curses.color_pair(_CYAN))
            y += 1

        _hline(win, y, w, curses.color_pair(_DIM)); y += 1

        # ── Recent records ──
        _put(win, y, 1, "Recent records", curses.color_pair(_DIM)); y += 1
        for place, body, atype, mdate in self._recent:
            if y >= h - 1: break
            _put(win, y, 1,
                 f"{str(mdate)[:10]}  {(place or '')[:18]:<18}  {(atype or ''):<8}  {body or ''}")
            y += 1

        win.noutrefresh()

    def handle_key(self, key: int, h: int): pass
    def poll(self) -> bool:                 return False

# ── Tab: Records ──────────────────────────────────────────────────────────────

_AI_TASKS = [
    ("gov-tag",             "t", "Classify: type, topics, priority"),
    ("gov-alert",           "a", "Story leads for residents"),
    ("gov-extract",         "e", "Motions, dollars, case numbers → JSON"),
    ("gov-meeting-summary", "s", "Full structured extract"),
    ("gov-citizen",         "c", "Plain-language citizen summary"),
]

class RecordsTab:
    label = "Records"
    key   = "2"
    _PREVIEW_H = 5

    def __init__(self):
        self._list      = ScrollList()
        self._search    = ""
        self._last_q    = "\x00"
        self._runner    = TaskRunner()
        self._ai_mode   = False
        self._searching = False
        self._ai_scroll = 0

    def refresh(self):
        self._last_q = "\x00"
        self._load()

    def _load(self):
        if self._search == self._last_q:
            return
        self._last_q = self._search
        if self._search:
            like = f"%{self._search.lower()}%"
            rows = db_q(
                "SELECT org_slug, place, body_name, asset_type, meeting_date, tags, url, vote_records "
                "FROM meetings "
                "WHERE lower(coalesce(place,'') || ' ' || coalesce(body_name,'') || ' ' "
                "      || list_aggregate(coalesce(tags,[]), 'string_agg', ' ')) LIKE ? "
                "ORDER BY meeting_date DESC NULLS LAST LIMIT 400",
                [like]
            )
        else:
            rows = db_q(
                "SELECT org_slug, place, body_name, asset_type, meeting_date, tags, url, vote_records "
                "FROM meetings ORDER BY meeting_date DESC NULLS LAST LIMIT 400"
            )
        self._list.load(rows)

    def draw(self, win, h, w):
        win.erase()
        self._load()

        # search bar — shows cursor only in search mode
        if self._searching:
            q_display = self._search + "█"
            hint = f"  {len(self._list.items)} records   Esc:exit search   j/k:move"
        else:
            q_display = self._search
            hint = f"  {len(self._list.items)} records — /:search   t a e s c:AI   Esc:clear"
        _put(win, 0, 0, f" Search: {q_display}", curses.color_pair(_HDR) | curses.A_BOLD)
        _put(win, 0, 9 + len(q_display), hint,    curses.color_pair(_HDR))

        # column headers
        _put(win, 1, 0,
             f" {'Date':<11} {'Place':<18} {'Body':<26} {'Type':<8} ●  Tags",
             curses.color_pair(_DIM) | curses.A_BOLD)
        _hline(win, 2, w, curses.color_pair(_DIM))

        list_h = h - self._PREVIEW_H - 4
        for row_i, selected, row in self._list.visible(list_h):
            y    = row_i - self._list.offset + 3
            org, place, body, atype, mdate, tags, url, votes = row
            has  = votes is not None
            attr = curses.color_pair(_SEL) if selected else 0
            line = f" {str(mdate)[:10]:<11} {(place or '')[:18]:<18} {(body or '')[:26]:<26} {(atype or ''):<8}"
            _put(win, y, 0, line, attr)
            bx = len(line)
            dot_attr = (curses.color_pair(_GREEN if has else _DIM)) if not selected else attr
            _put(win, y, bx,   f" {'●' if has else '○'} ", dot_attr)
            _put(win, y, bx+3, "  ".join((tags or [])[:4]), attr)

        # preview / AI panel
        div_y = h - self._PREVIEW_H - 1
        _hline(win, div_y, w, curses.color_pair(_DIM))
        row = self._list.selected()
        if self._ai_mode:
            self._draw_ai(win, div_y + 1, h, w)
        elif row:
            self._draw_preview(win, div_y + 1, row, w)

        if self._searching:
            footer = " [SEARCH MODE]  type to filter   Backspace:delete   Esc:exit search"
        else:
            footer = " j/k:move  Enter:open  /:search  t:tag  a:alert  e:extract  s:summary  c:citizen  Esc:clear"
        _put(win, h - 1, 0, footer[:w-1], curses.color_pair(_DIM))
        win.noutrefresh()

    def _draw_preview(self, win, y0: int, row, w: int):
        org, place, body, atype, mdate, tags, url, votes = row
        _put(win, y0,   1, f"{body or org}",         curses.A_BOLD)
        _put(win, y0,   2 + len(body or org),
                           f"  {place}  {mdate}  {atype}", curses.color_pair(_DIM))
        _put(win, y0+1, 1, "  ".join(tags or []),    curses.color_pair(_CYAN))
        _put(win, y0+2, 1, (url or "(no URL)")[:w-2], curses.color_pair(_CYAN))

    def _draw_ai(self, win, y0: int, h: int, w: int):
        area  = max(1, h - y0 - 2)   # -2: leave row h-1 for status
        out   = self._runner.lines
        max_s = max(0, len(out) - area)
        if self._runner.running:
            self._ai_scroll = max_s   # auto-scroll while running
        else:
            self._ai_scroll = min(self._ai_scroll, max_s)
        for i, line in enumerate(out[self._ai_scroll: self._ai_scroll + area]):
            _put(win, y0+i, 1, line[:w-2], _ai_attr(line))
        if max_s > 0:
            pct = int(100 * self._ai_scroll / max_s)
            _put(win, y0, w-12, f"{pct:3d}% J/K", curses.color_pair(_DIM))
        if self._runner.running:
            _put(win, h-1, 1, "⠿  Running…  J/K:scroll", curses.color_pair(_GOLD))
        elif self._runner.done:
            _put(win, h-1, 1, "✓  Done — J/K:scroll  Esc:clear", curses.color_pair(_GREEN))

    def handle_key(self, key: int, h: int):
        list_h = h - self._PREVIEW_H - 4

        # Navigation always active
        if key in (ord('j'), curses.KEY_DOWN):
            self._list.move(1, list_h); return
        if key in (ord('k'), curses.KEY_UP):
            self._list.move(-1, list_h); return
        if key == ord('g'):
            self._list.move(-9999, list_h); return
        if key == ord('G'):
            self._list.move(9999, list_h); return
        if key in (10, 13):
            row = self._list.selected()
            if row and row[6]:
                try: import webbrowser; webbrowser.open(row[6])
                except: pass
            return

        # Search mode — entered via /
        if self._searching:
            if key == 27:                              # Esc — exit search mode
                self._searching = False
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                self._search = self._search[:-1]
            elif 32 <= key <= 126:
                self._search += chr(key)
            return

        # Not in search mode
        if key == ord('/'):
            self._searching = True
            self._ai_mode   = False
            return

        if key == ord('J') and self._ai_mode:
            self._ai_scroll += 3; return
        if key == ord('K') and self._ai_mode:
            self._ai_scroll = max(0, self._ai_scroll - 3); return

        if key == 27:
            if self._ai_mode:
                self._ai_mode   = False
                self._ai_scroll = 0
            else:
                self._search = ""
                self._last_q = "\x00"
            return

        if key in (curses.KEY_BACKSPACE, 127, 8):
            self._search  = self._search[:-1]
            self._ai_mode = False
            return

        # AI tasks
        row = self._list.selected()
        if row and row[6] and not self._runner.running:
            for task, k, _ in _AI_TASKS:
                if key == ord(k):
                    self._runner    = TaskRunner()
                    self._ai_mode   = True
                    self._ai_scroll = 0
                    self._runner.start_url(
                        task, row[6],
                        label=f"{task}  {row[1] or row[0]}  {row[4]}"
                    )
                    return

    def poll(self) -> bool:
        return self._runner.poll()

# ── Tab: Pipeline ─────────────────────────────────────────────────────────────

class PipelineTab:
    label = "Pipeline"
    key   = "3"

    _MTG_VIS = 7    # meeting rows visible in right panel

    def __init__(self):
        self._bodies     = ScrollList()
        self._all_items  = []
        self._db_status  = {}
        self._runner     = TaskRunner()
        self._out_scroll = 0
        self._segment    = None
        self._search     = ""
        self._searching  = False
        self._last_op         = None
        self._needs_db_reload = False
        self._mtg_list  = []    # recent meetings for selected body
        self._mtg_sel   = 0     # selected meeting index
        self._mtg_off   = 0     # scroll offset
        self._last_slug = None  # slug we loaded _mtg_list for
        self._yt_count  = 0     # YouTube transcript count for selected body

    def set_segment(self, seg: Optional[Path]):
        self._segment = seg

    def refresh(self):
        self._last_slug = None   # force meeting list reload on next draw
        registry = load_registry()
        rows = db_q("SELECT org_slug, COUNT(*), MAX(meeting_date) FROM meetings GROUP BY 1")
        self._db_status = {r[0]: (r[1], str(r[2])[:10]) for r in rows}
        items = []
        for b in registry:
            slug  = b.get("org_slug", "")
            name  = b.get("name") or b.get("place") or slug
            state = b.get("_state", "")
            level = b.get("level", "")
            st    = self._db_status.get(slug)
            items.append((slug, name, state, level, st[0] if st else 0, st[1] if st else ""))
        self._all_items = items
        self._apply_filter()

    def _apply_filter(self):
        if self._search:
            q = self._search.lower()
            filtered = [it for it in self._all_items
                        if q in it[0].lower() or q in it[1].lower() or q in it[2].lower()]
        else:
            filtered = self._all_items
        self._bodies.load(filtered)

    def _load_mtg_list(self, slug: str):
        if slug == self._last_slug:
            return
        self._last_slug  = slug
        self._mtg_sel    = self._mtg_off = 0
        self._yt_count   = 0
        rows = db_q(
            "SELECT title, meeting_date, asset_type, url, page_count "
            "FROM meetings WHERE org_slug = ? "
            "ORDER BY meeting_date DESC NULLS LAST LIMIT 25",
            [slug]
        )
        self._mtg_list = list(rows)
        if self._segment:
            try:
                from tools.youtube_scraper import find_body_dir, count_transcripts
                bd = find_body_dir(slug, self._segment)
                self._yt_count = count_transcripts(bd) if bd else 0
            except Exception:
                self._yt_count = 0

    def _mtg_move(self, delta: int):
        if not self._mtg_list: return
        n = len(self._mtg_list)
        self._mtg_sel = max(0, min(n - 1, self._mtg_sel + delta))
        if self._mtg_sel < self._mtg_off:
            self._mtg_off = self._mtg_sel
        elif self._mtg_sel >= self._mtg_off + self._MTG_VIS:
            self._mtg_off = self._mtg_sel - self._MTG_VIS + 1

    def _sel_mtg_url(self) -> Optional[str]:
        if self._mtg_list and self._mtg_sel < len(self._mtg_list):
            return self._mtg_list[self._mtg_sel][3]
        return None

    def draw(self, win, h, w):
        win.erase()
        split = max(26, min(34, w // 3))

        # left panel header — search bar or column label
        if self._searching or self._search:
            q_display = self._search + ("█" if self._searching else "")
            n = len(self._bodies.items)
            hdr = f" /{q_display:<{split-8}} {n:>4}"
        else:
            hdr = f" {'Body':<{split-9}} {'Recs':>5}"
        _put(win, 0, 0, hdr, curses.color_pair(_HDR) | curses.A_BOLD)

        # body list
        visible = h - 2
        for row_i, selected, row in self._bodies.visible(visible):
            y     = row_i - self._bodies.offset + 1
            slug, name, state, level, cnt, last = row
            has   = cnt > 0
            attr  = curses.color_pair(_SEL) if selected else 0
            label = f" {'●' if has else '○'} {(name or slug)[:split-9]:<{split-9}} {cnt:>5}"
            _put(win, y, 0, label, attr)
            if not selected and has:
                _put(win, y, 1, "●", curses.color_pair(_GREEN))

        # divider
        for y in range(h):
            _put(win, y, split, "│", curses.color_pair(_DIM))

        # right panel
        self._draw_right(win, h, split + 1, w - split - 1)
        win.noutrefresh()

    def _draw_right(self, win, h: int, x: int, w: int):
        row = self._bodies.selected()
        if not row:
            _put(win, h//2,   x+2, "Select a body on the left", curses.color_pair(_DIM))
            _put(win, h//2+1, x+2, "j/k:move  g/G:top/bottom  /:search", curses.color_pair(_DIM))
            return

        slug, name, state, level, cnt, last = row
        self._load_mtg_list(slug)

        busy = self._runner.running
        ka   = lambda: curses.color_pair(_GOLD if not busy else _DIM) | curses.A_BOLD

        # ── Header ──────────────────────────────────────────────────────────────
        _put(win, 0, x, f" {name or slug}", curses.color_pair(_HDR) | curses.A_BOLD)
        yt_count = getattr(self, "_yt_count", 0)
        yt_hint = f"  ·  ▶ {yt_count} transcripts" if yt_count else "  ·  ▶ [y] YouTube"
        _put(win, 1, x+1,
             f"{slug}  ·  {state}  ·  {level}  ·  {cnt:,} records  ·  last: {last or 'never'}{yt_hint}",
             curses.color_pair(_DIM))

        y = 2
        _hline(win, y, x + w, curses.color_pair(_DIM)); y += 1

        # ── Meeting list ────────────────────────────────────────────────────────
        nav_hint = "J/K:scroll output" if busy else "↑↓:select  y:YouTube  b:body-brief"
        n_mtg = len(self._mtg_list)
        _put(win, y, x+1,
             f"Meetings ({n_mtg})   {nav_hint}",
             curses.color_pair(_DIM) | curses.A_BOLD)
        y += 1

        mtg_y0 = y
        if self._mtg_list:
            for mi in range(self._mtg_off, min(self._mtg_off + self._MTG_VIS, n_mtg)):
                title, mdate, atype, url, pages = self._mtg_list[mi]
                sel  = (mi == self._mtg_sel)
                attr = curses.color_pair(_SEL) if sel else 0
                dot  = "●" if pages else "○"
                # Draw row without dot (placeholder space), then dot separately with color
                label = f"  {str(mdate)[:10]}    {(title or atype or 'Meeting')[:w-17]}"
                _put(win, y, x, label[:w], attr)
                dot_attr = attr if sel else curses.color_pair(_GREEN if pages else _DIM)
                _put(win, y, x + 14, dot, dot_attr)
                y += 1
        else:
            _put(win, y, x+2, "No records yet — press [s] to scrape", curses.color_pair(_DIM))
            y += 1
        # Pad to consistent height
        while y < mtg_y0 + self._MTG_VIS:
            y += 1

        _hline(win, y, x + w, curses.color_pair(_DIM)); y += 1

        # ── Pipeline (condensed) ─────────────────────────────────────────────────
        _put(win, y, x+1, "Pipeline:", curses.color_pair(_DIM) | curses.A_BOLD)
        px = x + 11
        for k, lbl, tip in [
            ("s", "Scrape",    "fetch meeting list"),
            ("x", "Extract",   "parse PDFs → votes/items"),
            ("d", "Rebuild DB","update Records tab"),
        ]:
            _put(win, y, px, f"[{k}]", ka())
            _put(win, y, px+3, lbl, curses.A_BOLD if not busy else curses.color_pair(_DIM))
            px += 4 + len(lbl) + 2
        y += 1

        # ── AI tasks ─────────────────────────────────────────────────────────────
        _put(win, y, x+1, "Analyze:", curses.color_pair(_DIM) | curses.A_BOLD)
        px = x + 11
        for k, lbl in [("t","tag"), ("a","alert"), ("e","extract"),
                        ("m","summary"), ("c","citizen"), ("b","brief")]:
            _put(win, y, px, f"[{k}]", ka())
            _put(win, y, px+3, lbl, curses.A_BOLD if not busy else curses.color_pair(_DIM))
            px += 4 + len(lbl) + 1
        y += 1

        _hline(win, y, x + w, curses.color_pair(_DIM)); y += 1
        out_y0 = y

        # ── Output ───────────────────────────────────────────────────────────────
        _NEXT = {
            's': "→ x to extract PDFs   d to update Records",
            'x': "→ d to update the DuckDB index",
            'd': "→ DB reloaded automatically — Records tab is up to date",
        }
        if self._runner.lines:
            area  = max(1, h - out_y0 - 2)
            out   = self._runner.lines
            max_s = max(0, len(out) - area)
            if self._runner.running:
                self._out_scroll = max_s
            else:
                self._out_scroll = min(self._out_scroll, max_s)
            for i, line in enumerate(out[self._out_scroll: self._out_scroll + area]):
                _put(win, out_y0+i, x+1, line[:w-2], _ai_attr(line))
            if max_s > 0:
                pct = int(100 * self._out_scroll / max_s)
                _put(win, out_y0, x + max(2, w - 8), f" {pct:3d}%", curses.color_pair(_DIM))
            if self._runner.running:
                _put(win, h-2, x+1,
                     f"⠿  Running…  ({len(out)} lines)   J/K:scroll",
                     curses.color_pair(_GOLD))
            elif self._runner.done:
                ok   = self._runner.returncode == 0
                hint = ("   " + _NEXT[self._last_op]) if ok and self._last_op in _NEXT else ""
                _put(win, h-2, x+1,
                     f"{'✓' if ok else '✗'}  Done (exit {self._runner.returncode}){hint}"[:w-2],
                     curses.color_pair(_GREEN if ok else _RED))
        else:
            _put(win, out_y0, x+2,
                 "Select a meeting with ↑↓ then press an AI key",
                 curses.color_pair(_DIM))
            _put(win, out_y0+1, x+2,
                 "t:tag  a:alert  e:extract  m:summary  c:citizen  b:body-brief",
                 curses.color_pair(_GOLD))
            if not self._segment:
                _put(win, out_y0+3, x+2,
                     "Tip: launch with --segment-dir output/mi to enable x and d",
                     curses.color_pair(_GOLD))

        if self._searching:
            _put(win, h-1, 0,
                 " [SEARCH MODE]  type to filter bodies   Backspace:delete   Esc/Enter:exit",
                 curses.color_pair(_GOLD) | curses.A_BOLD)
        else:
            _put(win, h-1, 0,
                 " j/k:body  ↑↓:meeting  s/x/d:pipeline  t/a/e/m/c/b:analyze  y:YouTube  J/K:scroll  Esc:clear",
                 curses.color_pair(_DIM))

    def handle_key(self, key: int, h: int):
        visible = h - 2

        if key == ord('/'):
            self._searching = True
            return

        if self._searching:
            if key == 27 or key in (10, 13):
                self._searching = False
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                self._search = self._search[:-1]
                self._apply_filter()
            elif 32 <= key <= 126:
                self._search += chr(key)
                self._apply_filter()
            if key == ord('j'): self._bodies.move( 1, visible)
            elif key == ord('k'): self._bodies.move(-1, visible)
            return

        # ── j/k: body list  ↑↓: meeting list  J/K: output scroll ──
        if   key == ord('j'):         self._bodies.move( 1, visible)
        elif key == ord('k'):         self._bodies.move(-1, visible)
        elif key == ord('g'):         self._bodies.move(-9999, visible)
        elif key == ord('G'):         self._bodies.move( 9999, visible)
        elif key == curses.KEY_DOWN:  self._mtg_move(1)
        elif key == curses.KEY_UP:    self._mtg_move(-1)
        elif key == ord('J'):         self._out_scroll += 3
        elif key == ord('K'):         self._out_scroll = max(0, self._out_scroll - 3)
        elif key == 27:               # Esc — clear search or output
            if self._search:
                self._search = ""
                self._apply_filter()
            elif not self._runner.running:
                self._runner = TaskRunner(); self._out_scroll = 0
            return

        brow = self._bodies.selected()
        if not brow or self._runner.running:
            return

        slug, name, state, level, cnt, last = brow
        seg = self._segment

        if key == ord('s'):
            self._runner = TaskRunner(); self._out_scroll = 0; self._last_op = 's'
            self._last_slug = None   # force meeting list reload after scrape
            self._runner.start(
                [_PY, str(_ROOT / "run.py"), "--slug", slug],
                label=f"Scrape  {slug}"
            )

        elif key == ord('x') and seg:
            _, _, _, level, _, _ = brow
            body_json = seg / (level or "") / slug / "meetings.json"
            if not body_json.exists():
                found = list(seg.rglob(f"{slug}/meetings.json"))
                body_json = found[0] if found else None
            if not body_json:
                self._runner = TaskRunner()
                self._runner.lines = [
                    f"✗  No scraped data for {slug}",
                    "   Press [s] to scrape first",
                ]
                self._runner.done = True
            else:
                self._runner = TaskRunner(); self._out_scroll = 0; self._last_op = 'x'
                self._runner.start(
                    [_PY, "-m", "opencommunity.extract.pdf_extract",
                     "--input", str(body_json),
                     "--skip-existing", "--max-pages", "40"],
                    label=f"Extract PDFs  {slug}"
                )

        elif key == ord('d') and seg:
            out_path = seg.parent / "opencommunity.duckdb"
            for p in [out_path, Path(str(out_path) + ".wal"),
                      seg.parent / "_rebuild_tmp.duckdb",
                      Path(str(seg.parent / "_rebuild_tmp.duckdb") + ".wal")]:
                if p.exists():
                    try: p.unlink()
                    except OSError: pass
            db_close()
            self._runner = TaskRunner(); self._out_scroll = 0
            self._last_op = 'd'; self._needs_db_reload = False
            self._runner.start_fn(
                _rebuild_db_thread,
                label=f"Rebuild DuckDB → {out_path.name}",
                seg=seg, out=out_path,
            )

        elif key in (ord('t'), ord('a'), ord('e'), ord('m'), ord('c')):
            _ai_key_map = {
                ord('t'): "gov-tag",
                ord('a'): "gov-alert",
                ord('e'): "gov-extract",
                ord('m'): "gov-meeting-summary",
                ord('c'): "gov-citizen",
            }
            task = _ai_key_map[key]
            url  = self._sel_mtg_url()
            if url:
                mtg  = self._mtg_list[self._mtg_sel]
                label = f"{task}  {name or slug}  {str(mtg[1])[:10]}"
                self._runner = TaskRunner(); self._out_scroll = 0; self._last_op = chr(key)
                self._runner.start_url(task, url, label=label)
            else:
                self._runner = TaskRunner()
                self._runner.lines = [
                    "✗  No document URL for selected meeting",
                    "   Try [s] to scrape, or select a different meeting with ↑↓",
                ]
                self._runner.done = True

        elif key == ord('b'):
            # Body brief: synthesize from extracted data — no download needed
            # Read from filesystem (richest data) if segment available
            raw_records = []
            if seg:
                body_json = seg / (level or "") / slug / "meetings.json"
                if not body_json.exists():
                    found = list(seg.rglob(f"{slug}/meetings.json"))
                    body_json = found[0] if found else None
                if body_json and body_json.exists():
                    try:
                        all_r = json.loads(body_json.read_text())
                        raw_records = [
                            r for r in all_r if r.get("extracted")
                            and set((r.get("extracted") or {}).keys()) - {"ai_url_gone"}
                        ]
                    except Exception:
                        raw_records = []
            if not raw_records:
                self._runner = TaskRunner()
                self._runner.lines = [
                    "✗  No extracted data for this body yet",
                    "   Run [x] Extract PDFs first — that pulls votes, agenda items, dollar amounts",
                    "   Then [d] Rebuild DB to index the data",
                ]
                self._runner.done = True
            else:
                self._runner = TaskRunner(); self._out_scroll = 0; self._last_op = 'b'
                self._runner.start_fn(
                    _body_brief_thread,
                    label=f"Body brief  {name or slug}  ({len(raw_records)} meetings with data)",
                    name=name or slug, records=raw_records[-24:],
                )

        elif key == ord('y'):
            # Scrape YouTube transcripts (channel must be in registry; cookies needed for server IPs)
            import os as _os
            cmd = [_PY, "-m", "tools.youtube_scraper",
                   "--slug", slug,
                   "--segment-dir", str(seg) if seg else "output/mi",
                   "--since-days", "180"]
            # Pass cookies path if it exists
            default_ck = Path(_os.path.expanduser("~/.config/opencommunity/youtube-cookies.txt"))
            if default_ck.exists():
                cmd += ["--cookies", str(default_ck)]
            self._runner = TaskRunner(); self._out_scroll = 0; self._last_op = 'y'
            self._runner.start(cmd, label=f"YouTube transcripts  {name or slug}")

    def poll(self) -> bool:
        changed = self._runner.poll()
        if self._runner.done and self._last_op == 'd' and not self._needs_db_reload:
            self._needs_db_reload = True
            db_reopen()
            self._last_slug = None   # force meeting list reload after rebuild
            self.refresh()
            changed = True
        if self._runner.done and self._last_op == 'y':
            self._last_slug = None   # refresh transcript count display
        return changed

# ── Tab: Reports ──────────────────────────────────────────────────────────────

class ReportsTab:
    label = "Reports"
    key   = "4"

    _MENU = [
        ("t", "Transparency scorecard",
         "OMA compliance grades A–F: which bodies publish minutes on time",
         "tools.report_transparency"),
        ("a", "Anomaly detection",
         "Double meetings, long gaps, topic spikes",
         "tools.report_anomaly"),
        ("v", "Vote tracker",
         "Split votes and dissents across all bodies",
         "tools.report_votes"),
        ("m", "Money report",
         "Dollar amounts approved — contracts, grants, appropriations",
         "tools.report_money"),
        ("c", "Calendar",
         "Upcoming meetings with agenda availability status",
         "tools.report_calendar"),
        ("f", "FOIA letters",
         "Records request letters for bodies with missing minutes",
         "tools.foia"),
        ("o", "Coverage overview",
         "Records count, platform breakdown, body-level activity",
         "tools.report_coverage"),
    ]

    def __init__(self):
        self._sel        = 0
        self._runner     = TaskRunner()
        self._out_scroll = 0
        self._segment    = None

    def set_segment(self, seg: Optional[Path]):
        self._segment = seg

    def refresh(self): pass

    def draw(self, win, h, w):
        win.erase()
        split = min(42, w // 2)

        # left: menu
        _put(win, 0, 0, " Reports — press key to run", curses.color_pair(_HDR) | curses.A_BOLD)
        for i, (k, name, desc, _) in enumerate(self._MENU):
            y    = i * 2 + 2
            if y + 1 >= h - 2: break
            sel  = i == self._sel
            attr = curses.color_pair(_SEL) if sel else 0
            _put(win, y,   0, f"  [{k}] {name}",   attr or curses.A_BOLD)
            _put(win, y+1, 6, desc[:split-8],       curses.color_pair(_DIM) if not sel else attr)

        # divider
        for y in range(h):
            _put(win, y, split, "│", curses.color_pair(_DIM))

        # right: output
        rx = split + 1
        rw = w - split - 1
        _put(win, 0, rx, " Output", curses.color_pair(_HDR) | curses.A_BOLD)

        if not self._segment:
            _put(win, 2, rx+2, "No data directory configured.",  curses.color_pair(_GOLD))
            _put(win, 3, rx+2, "Launch with: --segment-dir output/mi", curses.color_pair(_DIM))
            win.noutrefresh()
            return

        area  = h - 4   # rows 2…h-3; leaves h-2 for status, h-1 for footer
        out   = self._runner.lines
        max_s = max(0, len(out) - area)
        # Auto-scroll to bottom while running; J/K lets you scroll back when done
        if self._runner.running:
            self._out_scroll = max_s
        else:
            self._out_scroll = min(self._out_scroll, max_s)
        for i, line in enumerate(out[self._out_scroll: self._out_scroll + area]):
            _put(win, 2+i, rx+1, line[:rw-2], _ai_attr(line))
        # Scroll position indicator when output overflows
        if max_s > 0:
            pct = int(100 * self._out_scroll / max_s)
            _put(win, 1, rx+1, f"({len(out)} lines  {pct}%  J/K:scroll)", curses.color_pair(_DIM))

        if self._runner.running:
            _put(win, h-2, rx+1,
                 f"⠿  Running…  ({len(out)} lines output so far)",
                 curses.color_pair(_GOLD))
        elif self._runner.done:
            ok = (self._runner.returncode or 0) == 0
            _put(win, h-2, rx+1,
                 f"{'✓' if ok else '✗'}  Done (exit {self._runner.returncode})   Esc:clear output",
                 curses.color_pair(_GREEN if ok else _RED))

        _put(win, h-1, 0,
             " j/k:select  Enter or key:run  J/K:scroll output  Esc:clear",
             curses.color_pair(_DIM))
        win.noutrefresh()

    def handle_key(self, key: int, h: int):
        n = len(self._MENU)
        if key in (ord('j'), curses.KEY_DOWN): self._sel = (self._sel + 1) % n
        elif key in (ord('k'), curses.KEY_UP): self._sel = (self._sel - 1) % n
        elif key == ord('J'):                   self._out_scroll += 3
        elif key == ord('K'):                   self._out_scroll  = max(0, self._out_scroll - 3)
        elif key == 27:
            self._runner = TaskRunner(); self._out_scroll = 0; return

        if self._runner.running or not self._segment:
            return

        for i, (k, name, desc, module) in enumerate(self._MENU):
            if key == ord(k) or (key in (10, 13) and i == self._sel):
                self._sel        = i
                self._runner     = TaskRunner()
                self._out_scroll = 0
                self._runner.start(
                    [_PY, "-m", module, "--segment-dir", str(self._segment), "--format", "text"],
                    label=f"{name}  →  {self._segment.name}"
                )
                return

    def poll(self) -> bool:
        return self._runner.poll()

# ── Tab: Help ─────────────────────────────────────────────────────────────────

class HelpTab:
    label = "Help"
    key   = "5"

    _CONTENT = [
        ("Navigation",          True),
        ("  1 2 3 4 5 / Tab    Switch tabs",                           False),
        ("  r                  Refresh all data",                      False),
        ("  q                  Quit",                                  False),
        ("",                   False),
        ("Records  [2]",        True),
        ("  /                  Enter search mode — type to filter",    False),
        ("  Esc                Exit search mode (or clear AI output)", False),
        ("  Backspace          Delete last search character",          False),
        ("  j / k              Move up and down through results",      False),
        ("  g / G              Jump to top / bottom",                  False),
        ("  Enter              Open document URL in browser",          False),
        ("  t  (not searching) Tag: classify document type and topics",False),
        ("  a  (not searching) Alert: what residents should know",     False),
        ("  e  (not searching) Extract motions, dollars, case numbers",False),
        ("  s  (not searching) Full meeting summary",                  False),
        ("  c  (not searching) Plain-language citizen summary",        False),
        ("  ● green            Document has extracted vote data",      False),
        ("  ○ dim              Not yet extracted",                     False),
        ("",                   False),
        ("Pipeline  [3]",       True),
        ("  /                  Enter search mode — type to filter bodies", False),
        ("  j / k              Select a body from the registry",       False),
        ("  ↑ / ↓              Select a meeting in the right panel",   False),
        ("  g / G              Jump to top / bottom of body list",     False),
        ("  s                  Scrape new records from the website",   False),
        ("  x                  Extract PDF data (votes, agenda items)",False),
        ("  d                  Rebuild DuckDB index",                  False),
        ("  t/a/e/m/c          AI analysis on selected meeting",       False),
        ("  b                  Body brief — synthesize from local data (no download)", False),
        ("  y                  YouTube search for selected meeting",   False),
        ("  J / K              Scroll output  (Esc clears)",           False),
        ("",                   False),
        ("Reports  [4]",        True),
        ("  j / k              Select a report",                       False),
        ("  Enter  or key      Run selected report",                   False),
        ("  J / K              Scroll output",                         False),
        ("  Esc                Clear output",                          False),
        ("",                   False),
        ("AI setup",            True),
        ("  ./ai/ai.sh --setup",                                       False),
        ("  No API key needed. Works with Ollama or LMStudio.",        False),
        ("",                   False),
        ("Data",                True),
        ("  DuckDB is built from output/ on first launch.",            False),
        ("  Press r to refresh after scraping new records.",           False),
        ("  OC_SEGMENT_DIR env var sets the default output directory.",False),
    ]

    def __init__(self):
        self._scroll = 0

    def draw(self, win, h, w):
        win.erase()
        _put(win, 0, 0, " Help  — j/k to scroll", curses.color_pair(_HDR) | curses.A_BOLD)
        visible = self._CONTENT[self._scroll: self._scroll + h - 2]
        for i, (text, bold) in enumerate(visible):
            _put(win, i + 1, 2, text, curses.A_BOLD if bold else 0)
        total = len(self._CONTENT)
        if total > h - 2:
            pct = int(100 * self._scroll / max(1, total - (h - 2)))
            _put(win, h-1, w-8, f"{pct:3d}%", curses.color_pair(_DIM))
        win.noutrefresh()

    def refresh(self): pass

    def handle_key(self, key: int, h: int):
        n = len(self._CONTENT)
        if key in (ord('j'), curses.KEY_DOWN):
            self._scroll = min(self._scroll + 1, max(0, n - h + 2))
        elif key in (ord('k'), curses.KEY_UP):
            self._scroll = max(0, self._scroll - 1)
        elif key == ord('g'): self._scroll = 0
        elif key == ord('G'): self._scroll = max(0, n - h + 2)

    def poll(self) -> bool: return False

# ── App ───────────────────────────────────────────────────────────────────────

class App:
    def __init__(self, segment: Optional[Path]):
        self._tabs   = [HomeTab(), RecordsTab(), PipelineTab(), ReportsTab(), HelpTab()]
        self._tab_i  = 0
        self._status = StatusBar()
        self._status.segment = segment.name if segment else ""
        self._tabs[2].set_segment(segment)
        self._tabs[3].set_segment(segment)

    @property
    def _tab(self): return self._tabs[self._tab_i]

    def run(self, stdscr):
        _init_colors()
        curses.curs_set(0)
        stdscr.nodelay(True)
        stdscr.timeout(120)

        for tab in self._tabs:
            tab.refresh()
        self._status.refresh()

        while True:
            h, w = stdscr.getmaxyx()
            self._draw(stdscr, h, w)
            curses.doupdate()

            if self._tab.poll():
                continue

            key = stdscr.getch()
            if key == -1:
                continue
            if key == ord('q'):
                break
            elif key == ord('r'):
                db_reopen()   # pick up any DB written by a rebuild subprocess
                for tab in self._tabs:
                    tab.refresh()
                self._status.refresh()
            elif key == ord('\t'):
                self._tab_i = (self._tab_i + 1) % len(self._tabs)
            elif ord('1') <= key <= ord('5'):
                self._tab_i = key - ord('1')
            elif hasattr(self._tab, 'handle_key'):
                self._tab.handle_key(key, h - 3)

    def _draw(self, stdscr, h, w):
        stdscr.erase()

        # tab bar
        x = 0
        for i, tab in enumerate(self._tabs):
            label = f" [{tab.key}] {tab.label} "
            attr  = (curses.color_pair(_SEL) | curses.A_BOLD) if i == self._tab_i \
                    else curses.color_pair(_DIM)
            _put(stdscr, 0, x, label, attr)
            x += len(label)

        # content
        if h > 3 and w > 10:
            try:
                content = stdscr.derwin(h - 3, w, 1, 0)
                self._tab.draw(content, h - 3, w)
            except curses.error:
                pass

        # status bar
        _hline(stdscr, h - 2, w, curses.color_pair(_DIM))
        self._status.draw(stdscr, h - 1, w)
        stdscr.noutrefresh()

# ── Bootstrap ─────────────────────────────────────────────────────────────────

def _find_segment() -> Optional[Path]:
    env = os.environ.get("OC_SEGMENT_DIR")
    if env:
        p = Path(env)
        if p.exists(): return p
    for c in _SEGMENT_FALLBACKS:
        p = _ROOT / c
        if p.exists() and any(p.rglob("meetings.json")):
            return p
    return None

def _find_db(seg: Optional[Path]) -> Optional[Path]:
    if seg:
        for name in ["opencommunity.duckdb", "oc.duckdb"]:
            p = seg.parent / name
            if p.exists(): return p
    for c in ["output/opencommunity.duckdb", "output/oc.duckdb"]:
        p = _ROOT / c
        if p.exists(): return p
    return None

def _build_db(seg: Path, out: Path) -> bool:
    try:
        sys.path.insert(0, str(_ROOT))
        import logging; logging.disable(logging.CRITICAL)
        from tools.export import _load_records, _to_rows, export_duckdb
        records = _load_records(seg)
        if not records: return False
        export_duckdb(_to_rows(records), out)
        return True
    except Exception as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        return False

def _rebuild_db_thread(*, runner: "TaskRunner", seg: Path, out: Path):
    """Rebuild DuckDB in a background thread using pandas fast-path (~1s for 33k rows)."""
    try:
        import duckdb
        import pandas as pd

        # ── Step 1: scan ──────────────────────────────────────────────────────
        runner._q.put("Scanning for meetings.json files…")
        files = sorted(seg.rglob("meetings.json"))
        runner._q.put(f"Found {len(files)} body files")

        # ── Step 2: load with per-file progress ───────────────────────────────
        records: list[dict] = []
        for i, f in enumerate(files):
            try:
                data = json.loads(f.read_text())
                level = f.parts[-3] if len(f.parts) >= 3 else "unknown"
                for r in data:
                    r.setdefault("level", level)
                records.extend(data)
            except Exception as exc:
                runner._q.put(f"  ⚠  {f.parent.name}: {exc}")
            if (i + 1) % 25 == 0:
                runner._q.put(f"  {i+1}/{len(files)} files · {len(records):,} records")
        runner._q.put(f"Loaded {len(records):,} records from {len(files)} files")

        # ── Step 3: build DataFrame (fast, ~0.4s) ─────────────────────────────
        runner._q.put("Building DataFrame…")
        rows = []
        for r in records:
            ex = r.get("extracted") or {}
            md = r.get("meeting_date")
            md = md[:10] if isinstance(md, str) and md else None
            rows.append({
                "org_slug":    r.get("org_slug"),   "body_name": r.get("body_name"),
                "place":       r.get("place"),       "state":     r.get("state", "mi"),
                "level":       r.get("level"),       "county":    r.get("county", ""),
                "asset_type":  r.get("asset_type"),  "meeting_date": md,
                "title":       r.get("title"),       "url":       r.get("url"),
                "source_url":  r.get("source_url"),  "scraped_at":r.get("scraped_at"),
                "tags":        r.get("tags", []),
                "page_count":  ex.get("page_count"), "virtual_url": ex.get("virtual_url"),
                "cases":       json.dumps(ex["cases"])           if ex.get("cases")           else None,
                "vote_records":json.dumps(ex["vote_records"])    if ex.get("vote_records")    else None,
                "public_comments": json.dumps(ex["public_comments"]) if ex.get("public_comments") else None,
                "attendees":   json.dumps(ex["attendees"])       if ex.get("attendees")       else None,
                "agenda_items":json.dumps(ex["agenda_items"])    if ex.get("agenda_items")    else None,
            })
        df = pd.DataFrame(rows)
        df["meeting_date"] = pd.to_datetime(df["meeting_date"], errors="coerce")
        df["scraped_at"]   = pd.to_datetime(df["scraped_at"],   errors="coerce")
        runner._q.put(f"DataFrame ready: {len(df):,} rows")

        # ── Step 4: write DuckDB via pandas fast-path (~0.7s) ─────────────────
        tmp = out.parent / "_rebuild_tmp.duckdb"
        for p in [tmp, Path(str(tmp) + ".wal"), out, Path(str(out) + ".wal")]:
            if p.exists():
                try: p.unlink()
                except OSError: pass
        runner._q.put(f"Writing DuckDB (pandas fast-path)…")
        con = duckdb.connect(str(tmp))
        con.execute("CREATE TABLE meetings AS SELECT * FROM df")
        con.execute("CREATE VIEW planning_records AS SELECT * FROM meetings WHERE list_contains(tags,'planning-commission') OR list_contains(tags,'zba')")
        con.execute("CREATE VIEW dc_activity AS SELECT * FROM meetings WHERE list_contains(tags,'data-center') OR list_contains(tags,'moratorium')")
        con.execute("CREATE VIEW extracted_records AS SELECT * FROM meetings WHERE page_count IS NOT NULL")
        con.close()
        if out.exists(): out.unlink()
        tmp.rename(out)
        runner._q.put(f"→ {out.name} ready")
        runner.returncode = 0
    except Exception as exc:
        runner._q.put(f"✗  {exc}")
        import traceback; runner._q.put(traceback.format_exc())
        runner.returncode = 1
    runner._q.put(None)

def _call_ollama(runner: "TaskRunner", prompt: str):
    """Call Ollama (or LMStudio) streaming API; emits output lines to runner._q."""
    import urllib.request as _ur, urllib.error as _ue

    # Pick backend + model
    for name, base, tags_path, model_pick in [
        ("ollama",   OLLAMA_URL,   "/api/tags",  lambda d: ((d.get("models") or [{}])[0].get("name", "gemma3:4b"))),
        ("lmstudio", LMSTUDIO_URL, "/v1/models", lambda d: ((d.get("data")   or [{}])[0].get("id",   ""))),
    ]:
        try:
            with _ur.urlopen(base + tags_path, timeout=3) as r:
                model = model_pick(json.loads(r.read()))
            backend, api_base = name, base
            break
        except Exception:
            continue
    else:
        runner._q.put("✗  No AI backend reachable (Ollama or LMStudio)")
        runner._q.put("   Run  ./ai/ai.sh --setup  to configure")
        return

    if backend == "ollama":
        url     = api_base + "/api/generate"
        payload = json.dumps({"model": model, "prompt": prompt, "stream": True}).encode()
        token_key = "response"
        done_key  = "done"
    else:
        url     = api_base + "/v1/completions"
        payload = json.dumps({"model": model, "prompt": prompt, "stream": True,
                               "max_tokens": 600}).encode()
        token_key = None  # parsed differently
        done_key  = None

    runner._q.put(f"▸  {model}  ({backend})")
    runner._q.put("")

    req = _ur.Request(url, data=payload, headers={"Content-Type": "application/json"})
    buf = ""
    try:
        with _ur.urlopen(req, timeout=180) as resp:
            for raw in resp:
                try:
                    chunk = json.loads(raw)
                except Exception:
                    continue
                if backend == "ollama":
                    token = chunk.get("response", "")
                    done  = chunk.get("done", False)
                else:
                    token = (chunk.get("choices") or [{}])[0].get("text", "")
                    done  = (chunk.get("choices") or [{}])[0].get("finish_reason") == "stop"
                buf += token
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    runner._q.put(line)
                if done:
                    if buf.strip():
                        runner._q.put(buf)
                    break
    except _ue.URLError as exc:
        runner._q.put(f"✗  Connection failed: {exc}")
    except Exception as exc:
        runner._q.put(f"✗  {exc}")


def _body_brief_thread(*, runner: "TaskRunner", name: str, records: list):
    """Synthesize a body's activity from locally-extracted meeting records — no download needed."""
    try:
        runner._q.put(f"Building context from {len(records)} meetings with extracted data…")
        runner._q.put("")

        parts = []
        for r in records:
            ex    = r.get("extracted") or {}
            mdate = str(r.get("meeting_date") or "")[:10]
            title = r.get("title") or r.get("asset_type") or "Meeting"
            section = [f"── {mdate}  {title}"]

            # AI-generated summary (most concise, already processed)
            summ = ex.get("summary") or ""
            if summ:
                section.append(f"  {summ[:220]}")

            # AI alerts (highlights what matters to residents)
            alerts_md = ex.get("ai_alerts_md") or ""
            for line in (alerts_md.split("\n") if alerts_md else []):
                ls = line.strip()
                if ls.startswith("•") and len(ls) > 3:
                    section.append(f"  ALERT: {ls[1:].strip()[:110]}")

            # Agenda items
            for it in (ex.get("agenda_items") or [])[:8]:
                txt = (it.get("item") or it.get("title") or it.get("description") or "")
                if txt: section.append(f"  • {txt[:90]}")

            # Dollar amounts approved
            for da in (ex.get("dollar_amounts") or [])[:4]:
                raw = da.get("amount") or da.get("value") or 0
                ctx = (da.get("context") or da.get("description") or "")[:60]
                try:
                    amt = float(str(raw).replace("$", "").replace(",", "").strip())
                except (ValueError, TypeError):
                    amt = 0
                if amt: section.append(f"  $ {amt:,.0f}  {ctx}")

            # Resolutions / action items
            for res in (ex.get("resolutions") or ex.get("action_items") or [])[:4]:
                txt = (res.get("text") or res.get("description") or "") if isinstance(res, dict) else str(res)
                if txt: section.append(f"  Resolution: {txt[:90]}")

            parts.append("\n".join(section))

        context = "\n\n".join(parts[:20])

        prompt = f"""You are analyzing government meeting records for: {name}

Here is extracted and AI-processed data from their {len(records)} most recent meetings:

{context}

Provide a concise, factual analysis in these sections:

TOPICS: What subjects does this body primarily deal with? (4-6 specific topics with examples)

RECENT DECISIONS: What significant votes, approvals, or contracts have they made recently? Include dollar amounts and dates.

PATTERNS: Are there recurring issues, ongoing debates, or multi-meeting projects?

PUBLIC VOICE: What concerns are residents raising? Any recurring themes?

Be specific. Use dates and dollar figures when available. 300-400 words total."""

        runner._q.put("Synthesizing with AI (this takes 15-30 seconds)…")
        runner._q.put("")
        _call_ollama(runner, prompt)
        runner.returncode = 0

    except Exception as exc:
        runner._q.put(f"✗  {exc}")
        import traceback; runner._q.put(traceback.format_exc())
        runner.returncode = 1
    runner._q.put(None)


def main():
    p = argparse.ArgumentParser(description="OpenCommunity terminal dashboard")
    p.add_argument("--db",          help="DuckDB file path")
    p.add_argument("--segment-dir", dest="segment_dir", help="Output directory with meetings.json")
    p.add_argument("--rebuild",     action="store_true", help="Force rebuild DuckDB")
    args = p.parse_args()

    segment = Path(args.segment_dir) if args.segment_dir else _find_segment()
    db_path = Path(args.db)          if args.db          else _find_db(segment)

    if db_path and db_path.exists() and not args.rebuild:
        db_open(db_path)
    elif segment and segment.exists():
        if not db_path:
            db_path = segment.parent / "opencommunity.duckdb"
        print(f"Building {db_path.name} from {segment} …", end=" ", flush=True)
        if _build_db(segment, db_path):
            print("done")
            db_open(db_path)
        else:
            print("\nNo records found.")
            print("  Scrape first:  python run.py --slug cascade-township-mi")
            sys.exit(1)
    else:
        print("\nNo data found.\n")
        print("  Step 1:  python run.py --slug cascade-township-mi")
        print("  Step 2:  python tools/oc-tui.py --segment-dir output/mi")
        sys.exit(1)

    try:
        curses.wrapper(App(segment).run)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
