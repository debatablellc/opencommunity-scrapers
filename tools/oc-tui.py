#!/usr/bin/env python3
"""
oc — OpenCommunity civic intelligence terminal.

One tool for scraping, analyzing, and chatting with local government records.

Modes (press key):
  d  DIGEST    Cross-org AI alert feed — newest TIER 1/2 alerts first
  b  BROWSE    Explore orgs → meetings → full AI analysis
  /  ASK       Natural language civic AI chat (Qdrant RAG + local inference)
  p  PIPELINE  Per-org operations: scrape → extract → tag → vectorize
  5  REPORTS   Transparency, money, anomaly, calendar reports

Navigation (all modes):
  j/k ↑↓   navigate    Enter  open/drill-in    Esc  back
  Space     fullscreen  r      refresh          q    quit

This is the ONE canonical oc-tui. Also in this repo:
  other/bin/oc-tui.py  → MySQL/Debatable-platform view (different data source)

Deprecated (use this file instead):
  ~/debatable-rag-pipeline/oc-tui.py
"""
from __future__ import annotations

import argparse
import curses
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import textwrap
import threading
import time
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Optional

# ── Paths ──────────────────────────────────────────────────────────────────────

_ROOT        = Path(__file__).resolve().parents[1]
_AI_SH       = _ROOT / "ai" / "ai.sh"
_AI_TAG      = Path.home() / "debatable-rag-pipeline" / "oc-ai-tag.py"
_ANALYSIS_DB = Path.home() / "debatable-rag-pipeline" / "oc-analysis.duckdb"
_VECTOR_DIR  = _ROOT / "output" / "oc-vectors.qdrant"
_VECTORIZE   = _ROOT / "tools" / "oc-vectorize.py"
_CACHE_DIR   = Path("/tmp/oc-tui-cache")
_COLLECTION  = "opencommunity"
_CUTOFF      = "2025-01-01"

OLLAMA_URL   = os.environ.get("OLLAMA_API",   "http://192.168.8.30:11434")
LMSTUDIO_URL = os.environ.get("LMSTUDIO_API", "http://192.168.8.30:1234")
_PY          = sys.executable

# ── Color pairs ────────────────────────────────────────────────────────────────

_HDR   = 1   # white on blue   — headers
_SEL   = 2   # black on white  — selected row
_DIM   = 3   # dim white       — labels, hints
_GREEN = 4   # green           — done, TIER 1 ok
_GOLD  = 5   # yellow          — warnings, TIER 2, in-progress
_CYAN  = 6   # cyan            — info, topics, links
_RED   = 7   # red             — errors, critical TIER 1
_MAG   = 8   # magenta         — AI backend label

def _init_colors():
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(_HDR,   curses.COLOR_WHITE,   curses.COLOR_BLUE)
    curses.init_pair(_SEL,   curses.COLOR_BLACK,   curses.COLOR_WHITE)
    curses.init_pair(_DIM,   curses.COLOR_WHITE,   -1)
    curses.init_pair(_GREEN, curses.COLOR_GREEN,   -1)
    curses.init_pair(_GOLD,  curses.COLOR_YELLOW,  -1)
    curses.init_pair(_CYAN,  curses.COLOR_CYAN,    -1)
    curses.init_pair(_RED,   curses.COLOR_RED,     -1)
    curses.init_pair(_MAG,   curses.COLOR_MAGENTA, -1)

# ── Draw utilities ─────────────────────────────────────────────────────────────

def _put(win, y: int, x: int, text: str, attr: int = 0):
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x < 0 or x >= w:
        return
    avail = w - x - 1
    if avail <= 0:
        return
    try:
        win.addstr(y, x, text[:avail], attr)
    except curses.error:
        pass

def _hline(win, y: int, w: int, attr: int = 0):
    _put(win, y, 0, "─" * (w - 1), attr)

def _ai_attr(line: str) -> int:
    if "TIER 1" in line:                       return curses.color_pair(_RED)   | curses.A_BOLD
    if "TIER 2" in line:                       return curses.color_pair(_GOLD)  | curses.A_BOLD
    if line[:1] in ('{', '}', '[', ']'):       return curses.color_pair(_CYAN)
    if line.startswith(("✗", "Error")):        return curses.color_pair(_RED)
    if line.startswith(("✓", "▸", "●", "✔")): return curses.color_pair(_GREEN)
    if line.startswith("$"):                   return curses.color_pair(_GOLD)
    return 0

# ── Analysis DuckDB (oc-analysis.duckdb — AI-tagged docs for DIGEST) ──────────

_adb_lock = threading.Lock()

def _adb_query(sql: str, params=None) -> list[dict]:
    if not _ANALYSIS_DB.exists():
        return []
    with _adb_lock:
        try:
            import duckdb
            con = duckdb.connect(str(_ANALYSIS_DB), read_only=True)
            cur = con.execute(sql, params or [])
            cols = [d[0] for d in cur.description]
            rows = [{cols[i]: v for i, v in enumerate(r)} for r in cur.fetchall()]
            con.close()
            return rows
        except Exception:
            return []

def _parse_tier_counts(alerts_md: str) -> tuple[int, int]:
    t1 = len(re.findall(r"\[TIER 1", alerts_md or "", re.I))
    t2 = len(re.findall(r"\[TIER 2", alerts_md or "", re.I))
    return t1, t2

def _is_clean_alert(alerts_md: str) -> bool:
    if not alerts_md:
        return False
    s = alerts_md.strip()
    return s.startswith(("[TIER", "## TIER", "TIER 1", "TIER 2", "**TIER"))

# ── Meetings DuckDB (opencommunity.duckdb — flat records for BROWSE search) ────

_mdb_con     = None
_mdb_path: Optional[Path] = None

def mdb_open(path: Path):
    global _mdb_con, _mdb_path
    _mdb_path = path
    if _mdb_con:
        try: _mdb_con.close()
        except: pass
    import duckdb
    _mdb_con = duckdb.connect(str(path), read_only=True)

def mdb_reopen():
    if _mdb_path:
        mdb_open(_mdb_path)

def mdb_close():
    global _mdb_con
    if _mdb_con:
        try: _mdb_con.close()
        except: pass
        _mdb_con = None

def mdb_q(sql: str, params: list = []) -> list:
    if _mdb_con is None:
        return []
    try:
        return _mdb_con.execute(sql, params).fetchall()
    except Exception:
        return []

def mdb_one(sql: str, params: list = []):
    r = mdb_q(sql, params)
    return r[0] if r else None

# ── JSON scan helpers (from filesystem — always available) ─────────────────────

def _seg_dir() -> Optional[Path]:
    env = os.environ.get("OC_SEGMENT_DIR")
    if env:
        p = Path(env)
        if p.exists():
            return p
    for c in ["output/mi", "output/oh", "output/ca", "output"]:
        p = _ROOT / c
        if p.exists() and any(p.rglob("meetings.json")):
            return p
    return None

def scan_orgs(seg: Optional[Path] = None) -> list[dict]:
    """Scan filesystem for all orgs — always works without DuckDB."""
    base = seg or _seg_dir()
    if not base:
        return []
    orgs = []
    for mj in sorted(base.rglob("meetings.json")):
        slug  = mj.parent.name
        level = mj.parent.parent.name if len(mj.parts) >= 3 else "unknown"
        try:
            data = json.loads(mj.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not data:
            continue
        dates = [r.get("meeting_date") or "" for r in data if r.get("meeting_date")]
        last  = max(dates)[:10] if dates else ""
        recent = [r for r in data if (r.get("meeting_date") or "") >= _CUTOFF]
        tagged = sum(1 for r in data
                     if (r.get("extracted") or {}).get("ai_gov_tag", {}).get("topics"))
        alerted = sum(1 for r in data
                      if (r.get("extracted") or {}).get("ai_alerts_md"))
        unproc = sum(1 for r in recent
                     if not (r.get("extracted") or {}).get("ai_gov_tag", {}).get("topics"))
        extracted = sum(1 for r in data
                        if (r.get("extracted") or {}).get("page_count"))
        orgs.append({
            "slug":       slug,
            "level":      level,
            "total":      len(data),
            "recent":     len(recent),
            "last":       last,
            "tagged":     tagged,
            "alerted":    alerted,
            "extracted":  extracted,
            "unproc":     unproc,
            "path":       mj,
        })
    orgs.sort(key=lambda o: o["last"] or "0000", reverse=True)
    return orgs

def load_meetings(path: Path, since: str = _CUTOFF) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = []
    for r in data:
        dt   = (r.get("meeting_date") or "")[:10]
        ex   = r.get("extracted") or {}
        tag  = ex.get("ai_gov_tag") or {}
        almd = ex.get("ai_alerts_md") or ""
        t1, t2 = _parse_tier_counts(almd)
        rows.append({
            "date":      dt,
            "title":     r.get("title", ""),
            "body":      r.get("body_name", ""),
            "atype":     r.get("asset_type", ""),
            "url":       r.get("url", ""),
            "tags":      r.get("tags") or [],
            "priority":  tag.get("priority") or "",
            "topics":    tag.get("topics") or [],
            "summary":   tag.get("summary") or "",
            "votes":     len(ex.get("vote_records") or []),
            "dollars":   len(ex.get("dollar_amounts") or []),
            "tier1":     t1,
            "tier2":     t2,
            "has_ai":    bool(tag.get("topics") or tag.get("summary")),
            "has_ext":   bool(ex.get("page_count")),
            "clean_alert": _is_clean_alert(almd),
            "_ext":      ex,
            "_raw":      r,
        })
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows

# ── Pipeline status for an org ─────────────────────────────────────────────────

def _qdrant_mtime() -> float:
    """Return mtime of the newest file in the Qdrant index directory, or 0."""
    if not _VECTOR_DIR.exists():
        return 0.0
    try:
        return max((f.stat().st_mtime for f in _VECTOR_DIR.rglob("*") if f.is_file()), default=0.0)
    except Exception:
        return 0.0


def get_org_status(slug: str, seg: Optional[Path] = None) -> dict:
    """Return scraped/extracted/tagged/vectorized counts + index staleness for display."""
    base = seg or _seg_dir()
    if not base:
        return {}
    found = list(base.rglob(f"{slug}/meetings.json"))
    if not found:
        return {}
    try:
        data = json.loads(found[0].read_text())
    except Exception:
        return {}
    total     = len(data)
    extracted = sum(1 for r in data if (r.get("extracted") or {}).get("page_count"))
    tagged    = sum(1 for r in data if (r.get("extracted") or {}).get("ai_gov_tag", {}).get("topics"))
    alerted   = sum(1 for r in data if (r.get("extracted") or {}).get("ai_alerts_md"))

    # Index staleness: only stale if meetings.json was modified in the last 7 days AND after the index
    import time as _time
    mj_mtime  = found[0].stat().st_mtime
    vec_mtime = _qdrant_mtime()
    week_ago  = _time.time() - 7 * 86400
    stale_idx = tagged > 0 and vec_mtime == 0  # stale if no index at all
    if tagged > 0 and vec_mtime > 0 and mj_mtime > vec_mtime and mj_mtime > week_ago:
        stale_idx = True

    return {"total": total, "extracted": extracted, "tagged": tagged, "alerted": alerted,
            "stale_idx": stale_idx, "vec_mtime": vec_mtime}

# ── Qdrant vector search helpers ───────────────────────────────────────────────

def qdrant_available() -> bool:
    return _VECTOR_DIR.exists()

def qdrant_count() -> int:
    if not qdrant_available():
        return 0
    try:
        from qdrant_client import QdrantClient
        qc = QdrantClient(path=str(_VECTOR_DIR))
        result = qc.scroll(_COLLECTION, limit=1, with_payload=False, with_vectors=False)
        # Use scroll to count (count() method unreliable in some versions)
        _, next_off = result[0], result[1]
        # Quick: try scroll-based estimate
        count = qc.count(_COLLECTION).count
        return count
    except Exception:
        return 0

def qdrant_search(query: str, org_slug: str = "", limit: int = 8) -> list[dict]:
    if not qdrant_available():
        return []
    try:
        from qdrant_client import QdrantClient
        from fastembed import TextEmbedding
        model = TextEmbedding("BAAI/bge-small-en-v1.5")
        vec   = list(model.embed([query]))[0].tolist()
        qc    = QdrantClient(path=str(_VECTOR_DIR))
        filt  = None
        if org_slug:
            from qdrant_client.models import Filter, FieldCondition, MatchValue
            filt = Filter(must=[FieldCondition(key="org_slug",
                                               match=MatchValue(value=org_slug))])
        resp = qc.query_points(_COLLECTION, query=vec, limit=limit,
                               query_filter=filt, with_payload=True)
        results = []
        for r in resp.points:
            p = r.payload or {}
            results.append({
                "score":     r.score,
                "org_slug":  p.get("org_slug", ""),
                "date":      p.get("meeting_date", ""),
                "title":     p.get("title", ""),
                "url":       p.get("url", ""),
                "text":      p.get("text", ""),
                "chunk_type": p.get("chunk_type", ""),
            })
        return results
    except Exception:
        return []

# ── Keyword fallback search over raw meetings.json ─────────────────────────────

_KW_STOP = frozenset({
    "the","and","for","are","but","not","you","all","can","was","one","had",
    "has","its","how","who","did","get","let","see","may","way","now","new",
    "any","too","use","say","how","about","that","this","they","when","talk",
    "tell","what","with","from","have","will","been","were","some","than",
    "into","more","would","could","should","there","their","them","here",
    "said","also","just","like","then","time","well","back","come","need",
    "know","take","make","look","give","find","very","much","want","going",
    "these","those","been","each","both","does","such","than","only","most",
    "over","same","long","even","much","most","many","area","city","twp",
    "talk","discuss","discussed","about","please","shall","will",
})


def _enrich_chunk_from_meetings(chunk: dict, seg: Optional[Path]) -> dict:
    """Load the full extracted record from meetings.json and attach rich content to a chunk.

    Qdrant chunk 'text' is just the title metadata string. This function looks up the
    actual record by org_slug + date and builds a real context blob with summary,
    agenda items, public comments, dollar amounts, and AI analysis.
    """
    seg = seg or _seg_dir()
    if not seg:
        return chunk
    org = chunk.get("org_slug", "")
    date = chunk.get("date", "")
    if not org or not date:
        return chunk
    mf = seg.rglob(f"{org}/meetings.json")
    try:
        mf_path = next(mf)
    except StopIteration:
        return chunk
    try:
        records = json.loads(mf_path.read_text())
    except Exception:
        return chunk

    # Find the record matching this date (match on date prefix)
    matched = None
    for r in records:
        rd = str(r.get("meeting_date") or "")[:10]
        if rd == date and chunk.get("title", "") in (r.get("title") or ""):
            matched = r
            break
    if matched is None:
        # Fallback: just match by date
        for r in records:
            if str(r.get("meeting_date") or "")[:10] == date:
                matched = r
                break
    if matched is None:
        return chunk

    ex = matched.get("extracted") or {}
    tag = ex.get("ai_gov_tag") or {}

    parts: list[str] = []

    # AI summary (most information-dense)
    ai_summary = (tag.get("summary") if isinstance(tag, dict) else "") or ex.get("summary", "")
    if ai_summary:
        parts.append(f"SUMMARY: {ai_summary[:1200]}")

    # Public comments indicator
    if isinstance(tag, dict) and tag.get("has_public_comment"):
        parts.append("NOTE: This meeting included public comments.")

    # AI alerts (resident concerns)
    alerts = ex.get("ai_alerts_md", "")
    if alerts:
        parts.append(f"ALERTS:\n{alerts[:800]}")

    # Agenda items
    agenda = ex.get("agenda_items") or []
    if agenda:
        items_text = "; ".join(
            (i.get("item") or i.get("title") or "")
            for i in agenda[:15] if isinstance(i, dict)
        )
        parts.append(f"AGENDA ITEMS: {items_text[:600]}")

    # Dollar amounts
    dollars = ex.get("dollar_amounts") or []
    if dollars:
        parts.append(f"DOLLAR AMOUNTS: {', '.join(str(d) for d in dollars[:10])}")

    # Key phrases
    kp = ex.get("key_phrases")
    if kp and isinstance(kp, str):
        parts.append(f"KEY PHRASES: {kp[:300]}")
    elif kp and isinstance(kp, list):
        parts.append(f"KEY PHRASES: {', '.join(str(k) for k in kp[:15])}")

    if parts:
        enriched = dict(chunk)
        enriched["text"] = "\n\n".join(parts)
        return enriched
    return chunk


def keyword_search(query: str, seg: Optional[Path], org_slug: str = "",
                   limit: int = 8) -> list[dict]:
    """Keyword search over raw meetings.json structured fields.

    Searches: title, ai_alerts_md, agenda_items[*].item, ai_gov_tag.summary.
    Filters stopwords so common filler words don't drown out entity matches.
    Returns results in the same shape as qdrant_search().
    """
    if not seg:
        seg = _seg_dir()
    if not seg:
        return []
    # Use significant words only — filter stopwords and very short tokens
    words = [w.lower() for w in re.split(r'\W+', query)
             if len(w) >= 3 and w.lower() not in _KW_STOP]
    if not words:
        return []

    scored: list[tuple[float, dict]] = []

    pattern = f"*/{org_slug}/meetings.json" if org_slug else "*/meetings.json"
    for mf in seg.rglob("meetings.json"):
        slug = mf.parent.name
        if org_slug and slug != org_slug:
            continue
        try:
            records = json.loads(mf.read_text())
        except Exception:
            continue
        for r in records:
            ex  = r.get("extracted") or {}
            tag = ex.get("ai_gov_tag") or {}
            summary    = (tag.get("summary") or "") if isinstance(tag, dict) else ""
            alerts     = ex.get("ai_alerts_md") or ""
            title      = r.get("title") or ""
            items_text = " ".join(
                (i.get("item") or i.get("title") or "")
                for i in (ex.get("agenda_items") or [])
                if isinstance(i, dict)
            )
            haystack = f"{title} {summary} {alerts} {items_text}".lower()

            hits = sum(haystack.count(w) for w in words)
            if hits == 0:
                continue

            # Boost: all words present
            if all(w in haystack for w in words):
                hits += 5
            # Normalize to a 0–1-ish score capped at 1
            score = min(1.0, hits / (10 + len(words)))

            # Build a representative text snippet from alerts or agenda items
            snippet = ""
            for w in words:
                for field in (alerts, items_text, summary, title):
                    idx = field.lower().find(w)
                    if idx >= 0:
                        snippet = field[max(0, idx-40): idx+120].strip()
                        break
                if snippet:
                    break
            if not snippet:
                snippet = title

            # Build richer text for keyword chunks (same fields as _enrich_chunk_from_meetings)
            tag_obj = tag if isinstance(tag, dict) else {}
            ai_sum = (tag_obj.get("summary") or "") or ex.get("summary", "")
            kw_text_parts = []
            if ai_sum: kw_text_parts.append(f"SUMMARY: {ai_sum[:1200]}")
            if tag_obj.get("has_public_comment"): kw_text_parts.append("NOTE: This meeting included public comments.")
            if alerts: kw_text_parts.append(f"ALERTS:\n{alerts[:800]}")
            if items_text: kw_text_parts.append(f"AGENDA ITEMS: {items_text[:600]}")
            kw_text = "\n\n".join(kw_text_parts) if kw_text_parts else snippet[:300]

            scored.append((score, {
                "score":      score,
                "org_slug":   slug,
                "date":       str(r.get("meeting_date") or "")[:10],
                "title":      title,
                "url":        r.get("url") or "",
                "text":       kw_text,
                "chunk_type": "keyword",
            }))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:limit]]


# ── GDELT news enrichment ───────────────────────────────────────────────────────

def gdelt_headlines(query: str, max_records: int = 5, timeout: int = 3) -> list[dict]:
    """Query GDELT v2 for national news context. Returns list of {title, url, date, source}."""
    try:
        enc = urllib.parse.quote(query)
        url = (f"https://api.gdeltproject.org/api/v2/doc/doc"
               f"?query={enc}&mode=artlist&maxrecords={max_records}"
               f"&format=json&sourcelang=english")
        req = urllib.request.Request(url, headers={"User-Agent": "OpenCommunity/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
        arts = data.get("articles") or []
        return [{"title": a.get("title", ""), "url": a.get("url", ""),
                 "date":  a.get("seendate", "")[:8],
                 "source": a.get("domain", "")} for a in arts]
    except Exception:
        return []

# ── AI backend probe ───────────────────────────────────────────────────────────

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
        if not self.items:
            return
        self.pos = max(0, min(len(self.items) - 1, self.pos + delta))
        if self.pos < self.offset:
            self.offset = self.pos
        elif self.pos >= self.offset + visible:
            self.offset = self.pos - visible + 1

    def jump(self, pos: int, visible: int):
        self.pos = max(0, min(len(self.items) - 1, pos))
        if self.pos < self.offset:
            self.offset = self.pos
        elif self.pos >= self.offset + visible:
            self.offset = self.pos - visible + 1

    def selected(self):
        return self.items[self.pos] if self.items and self.pos < len(self.items) else None

    def visible(self, n: int):
        for i in range(self.offset, min(self.offset + n, len(self.items))):
            yield i, i == self.pos, self.items[i]

# ── TaskRunner ─────────────────────────────────────────────────────────────────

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
        self.lines      = [f"▸  {label}", ""]
        self.running    = True
        self.done       = False
        self.returncode = None
        threading.Thread(target=fn, kwargs={"runner": self, **kwargs}, daemon=True).start()

    def start_url(self, task: str, url: str, label: str = "", metadata: dict | None = None):
        self.lines      = [f"▸  {label}", ""]
        self.running    = True
        self.done       = False
        self.returncode = None
        threading.Thread(target=self._run_url, args=(task, url, metadata), daemon=True).start()

    def _run_url(self, task: str, url: str, metadata: dict | None = None):
        import tempfile as _tf
        tmp_path = None
        try:
            self._q.put(f"↓  Downloading {url[:70]}…")
            req = urllib.request.Request(url, headers={"User-Agent": "opencommunity/0.1"})
            with urllib.request.urlopen(req, timeout=30) as r:
                ct   = r.headers.get("Content-Type", "")
                data = r.read()
            if not data:
                self._q.put("✗  Empty response"); self._q.put(None); return
            if "pdf" in ct.lower() or data[:4] == b"%PDF" or url.lower().endswith(".pdf"):
                suffix = ".pdf"
            elif "html" in ct.lower():
                suffix = ".html"
            else:
                suffix = ".txt"
            with _tf.NamedTemporaryFile(suffix=suffix, delete=False) as f:
                f.write(data)
                tmp_path = f.name
            self._q.put(f"✓  {len(data)//1024}KB  ({suffix[1:].upper()})")
            self._q.put("")
        except urllib.error.HTTPError as exc:
            self._q.put(f"✗  HTTP {exc.code}")
            self.returncode = 1; self._q.put(None); return
        except Exception as exc:
            self._q.put(f"✗  Download failed: {exc}")
            self.returncode = 1; self._q.put(None); return

        # Metadata injection for garbled PDF font encoding (e.g. "tAk TOWNSHIP" → "Ada Township")
        tmp_injected = None
        if metadata and suffix == ".pdf":
            try:
                r = subprocess.run(["pdftotext", "-layout", "-nopgbrk", tmp_path, "-"],
                                   capture_output=True, text=True, timeout=60)
                if r.stdout.strip():
                    body_name = metadata.get("body_name") or metadata.get("org", "")
                    meta_block = "\n".join([
                        "[AUTHORITATIVE DOCUMENT METADATA — use these values if document text"
                        " contains garbled or misspelled names]",
                        f"Organization: {body_name}",
                        f"Org Slug: {metadata.get('org_slug', '')}",
                        f"Known Meeting Date: {metadata.get('date', '')}",
                        f"Document Type: {metadata.get('doc_type', '')}",
                        "[END METADATA]\n",
                    ])
                    import tempfile as _tf2
                    with _tf2.NamedTemporaryFile(suffix=".txt", delete=False, mode="w") as tf:
                        tf.write(meta_block + r.stdout)
                        tmp_injected = tf.name
                    self._q.put(f"▸  Context: {body_name}")
            except Exception:
                pass

        run_file = tmp_injected or tmp_path
        try:
            proc = subprocess.Popen(
                ["bash", str(_AI_SH), "-t", task, run_file],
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
            for p in [tmp_path, tmp_injected]:
                if p:
                    try: Path(p).unlink()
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
                self.lines.append("✓  Complete" if rc == 0 else f"✗  Failed (exit {rc})")
            else:
                self.lines.append(item)
            changed = True
        return changed

# ── Streaming AI call (Ollama or LMStudio with SSE fix) ───────────────────────

# ── Demo mode ──────────────────────────────────────────────────────────────────
# Set OC_DEMO_MODE=1 to run scripted responses at realistic typing speed.
# This lets demo_record.py capture a perfect GIF without a live AI backend.

_DEMO_SOURCES: list[dict] = [
    {"score": 0.91, "org_slug": "cascade-township-mi", "date": "2026-03-11",
     "title": "Board of Trustees Packet 2026-03-11",
     "url": "https://www.cascadetwp.com/media/Board-Packet-2026-03-11.pdf",
     "text": "TIER 1 — Data center moratorium approved 5-2. Resolution 010-2026.", "chunk_type": "qdrant"},
    {"score": 0.87, "org_slug": "cascade-township-mi", "date": "2026-05-13",
     "title": "Board of Trustees Packet 2026-05-13",
     "url": "https://www.cascadetwp.com/media/Board-Packet-2026-05-13.pdf",
     "text": "Ordinance 006-2026 — Waterfall Shoppes PUD amendment. Resolution 022-2026 passed 4/22.", "chunk_type": "qdrant"},
    {"score": 0.82, "org_slug": "cascade-township-mi", "date": "2026-05-04",
     "title": "Planning Commission Minutes 2026-05-04",
     "url": "https://www.cascadetwp.com/media/PC-Minutes-2026-05-04.pdf",
     "text": "Type I Special Use Permit — Cherry Lane accessory building. Public comment included.", "chunk_type": "qdrant"},
    {"score": 0.76, "org_slug": "cascade-township-mi", "date": "2025-09-24",
     "title": "Board of Trustees Packet 2025-09-24",
     "url": "https://www.cascadetwp.com/media/Board-Packet-2025-09-24.pdf",
     "text": "Kent County opioid settlement $20M — $855K/yr to prevention through 2038.", "chunk_type": "qdrant"},
    {"score": 0.71, "org_slug": "cascade-township-mi", "date": "2026-01-28",
     "title": "Board of Trustees Minutes 2026-01-28",
     "url": "https://www.cascadetwp.com/media/Board-Minutes-2026-01-28.pdf",
     "text": "Sentinel Pointe PUD amendment discussed. Zoning ordinance time limits debated.", "chunk_type": "qdrant"},
    {"score": 0.0,  "org_slug": "cascade-township-mi", "date": "2026-03-11",
     "title": "Board of Trustees Packet 2026-03-11",
     "url": "https://www.cascadetwp.com/media/Board-Packet-2026-03-11.pdf",
     "text": "moratorium data center resolution 010-2026 applicants pending", "chunk_type": "keyword"},
]

# One scripted response per question (matched by index in _DEMO_Q_COUNT)
_DEMO_Q_COUNT = 0
_DEMO_RESPONSES: list[str] = [
    # Q1 — "what did cascade township vote on recently?"
    """\
The Cascade Township Board of Trustees has taken several significant votes in 2026:

**Data Center Moratorium — March 11, 2026**
Resolution 010-2026 passed 5-2, enacting a 6-month moratorium on new data center \
applications. Three applications were already pending at the time of the vote. \
Trustees Spayde and De Boer dissented, citing economic development concerns.

**Waterfall Shoppes PUD — April 22, 2026**
Resolution 022-2026 adopted Ordinance 006-2026 amending the Waterfall Shoppes \
Planned Unit Development (originally Ordinance #8 of 2004). Vote was unanimous.

**Sentinel Pointe PUD — March 2026**
Planning Commission reviewed a proposed amendment. The board debated whether new \
zoning ordinance provisions allow time limits on special use permits — a question \
with broad implications for pending applications across the township.

Source: Cascade Twp Board Packets, cascadetwp.com""",

    # Q2 — follow-up: "who opposed the moratorium and what was their argument?"
    """\
Two trustees voted no on Resolution 010-2026:

**Trustee Spayde** — the moratorium sends a negative signal to commercial \
investment; existing zoning is sufficient to evaluate each application on \
its individual merits.

**Trustee De Boer** — economic concerns during a period when the township's \
commercial tax base is under pressure; questioned legal defensibility if an \
applicant can demonstrate compliance with existing zoning.

The split was 5-2. Moratorium expires approximately September 2026 unless \
the board votes to extend.

Source: Board Packet 2026-03-11, cascadetwp.com""",

    # Q3 — follow-up: "were there public comments, and what were residents saying?"
    """\
Yes — public comment was on record at several hearings this cycle.

**March 11 moratorium:** Residents appeared before the 5-2 vote. The narrow \
margin suggests the board felt genuine constituency pressure, not consensus.

**Cherry Lane SUP (May 4):** The permit was referred back directly because \
of public comment — unresolved concerns about time limits and conditional \
standards. Legal counsel (Foster Swift) was asked for a written opinion. \
Still pending as of the last packet.

**Waterfall Shoppes (April 22):** Comment focused on traffic and density \
along Cascade Road. The unanimous vote suggests design issues were addressed \
before the hearing.

The pattern: residents consistently show up when land use is on the table.

Source: Board + Planning Commission packets, cascadetwp.com""",
]

_DEMO_CHAR_DELAY = 0.018   # seconds per character (≈55 chars/sec — readable streaming speed)
_DEMO_PAUSE_DELAY = 0.06   # pause at sentence ends

_DEMO_BRIEF_RESPONSE = """\
TOPICS: Zoning & PUD amendments; data center policy; fiscal oversight; \
special use permits.

RECENT DECISIONS:
  Mar 11 — Resolution 010-2026: data center moratorium, passed 5-2. \
Three applications were pending.
  Apr 22 — Ordinance 006-2026: Waterfall Shoppes PUD amended, unanimous.
  May  4 — Cherry Lane Special Use Permit referred back; time-limit \
policy left unresolved.
  Sep 25 — Kent County opioid settlement: $855,000/yr through 2038.

PATTERNS: A wave of PUD amendments across Cascade Road commercial sites. \
Recurring tension between development pressure and residential character.

PUBLIC VOICE: Public comment recorded at the moratorium, Waterfall \
Shoppes, and Cherry Lane hearings. The 5-2 moratorium vote reflects \
genuine disagreement that tracks resident sentiment.

24 meetings · cascadetwp.com · 2025-2026\
"""


def _demo_stream(runner: "TaskRunner", text: str):
    """Stream a pre-written response at realistic typing speed."""
    import time as _t
    runner._q.put("▸  OpenCommunity AI  (demo)")
    _t.sleep(0.3)
    buf = ""
    for ch in text:
        buf += ch
        if ch == "\n":
            runner._q.put(buf.rstrip())
            buf = ""
            _t.sleep(_DEMO_PAUSE_DELAY)
        elif ch in ".!?":
            _t.sleep(_DEMO_PAUSE_DELAY * 1.5)
        else:
            _t.sleep(_DEMO_CHAR_DELAY)
    if buf.strip():
        runner._q.put(buf.rstrip())


def _call_ai(runner: "TaskRunner", messages: list[dict]):
    """Call AI backend using chat completions (proper role-based prompting)."""
    for name, base, tags_path, model_pick in [
        ("ollama",   OLLAMA_URL,   "/api/tags",  lambda d: ((d.get("models") or [{}])[0].get("name", "gemma3:4b"))),
        ("lmstudio", LMSTUDIO_URL, "/v1/models", lambda d: ((d.get("data")   or [{}])[0].get("id",   ""))),
    ]:
        try:
            with urllib.request.urlopen(base + tags_path, timeout=3) as r:
                model = model_pick(json.loads(r.read()))
            backend, api_base = name, base
            break
        except Exception:
            continue
    else:
        runner._q.put("✗  No AI backend reachable (Ollama or LMStudio)")
        return

    # Both backends support OpenAI-style chat completions — use it everywhere
    # Ollama: /api/chat   LMStudio: /v1/chat/completions
    if backend == "ollama":
        url     = api_base + "/api/chat"
        payload = json.dumps({"model": model, "messages": messages, "stream": True,
                               "options": {"num_predict": 4000}}).encode()
    else:
        url     = api_base + "/v1/chat/completions"
        payload = json.dumps({"model": model, "messages": messages, "stream": True,
                               "max_tokens": 4000}).encode()

    runner._q.put(f"▸  {model}  ({backend})")
    runner._q.put("")

    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    buf = ""
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            for raw in resp:
                raw_str = raw.decode("utf-8", errors="replace").strip()
                if raw_str.startswith("data: "):
                    raw_str = raw_str[6:]
                if not raw_str or raw_str == "[DONE]":
                    if raw_str == "[DONE]" and buf.strip():
                        runner._q.put(buf); buf = ""
                    continue
                try:
                    chunk = json.loads(raw_str)
                except Exception:
                    continue
                if backend == "ollama":
                    # /api/chat format
                    token = (chunk.get("message") or {}).get("content", "")
                    done  = chunk.get("done", False)
                else:
                    # /v1/chat/completions SSE delta format
                    choice = (chunk.get("choices") or [{}])[0]
                    token  = (choice.get("delta") or {}).get("content", "")
                    done   = choice.get("finish_reason") == "stop"
                buf += token
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    runner._q.put(line)
                if done:
                    if buf.strip():
                        runner._q.put(buf)
                    break
    except urllib.error.URLError as exc:
        runner._q.put(f"✗  Connection failed: {exc}")
    except Exception as exc:
        runner._q.put(f"✗  {exc}")


def _call_ollama(runner: "TaskRunner", prompt: str):
    """Legacy single-prompt wrapper — builds a simple user message and calls _call_ai."""
    _call_ai(runner, [{"role": "user", "content": prompt}])

# ── AI threads ─────────────────────────────────────────────────────────────────

_CIVIC_SYSTEM = """You are a civic intelligence assistant for OpenCommunity, helping residents and journalists understand West Michigan local government. Analyze the provided meeting records and answer directly. Cite specific dates, body names, ordinance numbers, and dollar amounts. If the records don't contain what was asked, say so in one sentence and summarize what related information is available."""


def _body_brief_thread(*, runner: "TaskRunner", name: str, records: list):
    if os.environ.get("OC_DEMO_MODE"):
        import time as _t
        runner._q.put(f"Building context from {len(records)} meetings with extracted data…")
        _t.sleep(0.6)
        runner._q.put("")
        runner._q.put("Synthesizing with AI…")
        _t.sleep(0.8)
        runner._q.put("")
        _demo_stream(runner, _DEMO_BRIEF_RESPONSE)
        runner.returncode = 0
        return
    try:
        runner._q.put(f"Building context from {len(records)} meetings with extracted data…")
        runner._q.put("")
        parts = []
        for r in records:
            ex    = r.get("extracted") or {}
            mdate = str(r.get("meeting_date") or "")[:10]
            title = r.get("title") or r.get("asset_type") or "Meeting"
            sec   = [f"── {mdate}  {title}"]
            summ  = ex.get("summary") or ""
            if summ: sec.append(f"  {summ[:220]}")
            for line in (ex.get("ai_alerts_md") or "").split("\n"):
                ls = line.strip()
                if ls.startswith("•") and len(ls) > 3:
                    sec.append(f"  ALERT: {ls[1:].strip()[:110]}")
            for it in (ex.get("agenda_items") or [])[:8]:
                txt = it.get("item") or it.get("title") or it.get("description") or ""
                if txt: sec.append(f"  • {txt[:90]}")
            for da in (ex.get("dollar_amounts") or [])[:4]:
                raw = da.get("amount") or da.get("value") or 0
                ctx = (da.get("context") or da.get("description") or "")[:60]
                try:
                    amt = float(str(raw).replace("$", "").replace(",", "").strip())
                except (ValueError, TypeError):
                    amt = 0
                if amt: sec.append(f"  $ {amt:,.0f}  {ctx}")
            for res in (ex.get("resolutions") or ex.get("action_items") or [])[:4]:
                txt = (res.get("text") or res.get("description") or "") if isinstance(res, dict) else str(res)
                if txt: sec.append(f"  Resolution: {txt[:90]}")
            parts.append("\n".join(sec))

        context = "\n\n".join(parts[:20])
        prompt  = f"""{_CIVIC_SYSTEM}

You are analyzing government meeting records for: {name}

Extracted data from {len(records)} most recent meetings:

{context}

Provide a factual analysis:

TOPICS: What subjects does this body primarily deal with? (4-6 specific topics)

RECENT DECISIONS: Significant votes, approvals, or contracts (include dates and dollar amounts)

PATTERNS: Recurring issues or ongoing multi-meeting projects

PUBLIC VOICE: What concerns are residents raising?

Be specific. Use dates and dollar figures. 300-400 words total."""

        runner._q.put("Synthesizing with AI (15-30 seconds)…")
        runner._q.put("")
        _call_ollama(runner, prompt)
        runner.returncode = 0
    except Exception as exc:
        runner._q.put(f"✗  {exc}")
        runner.returncode = 1
    runner._q.put(None)


def _follow_up_thread(*, runner: "TaskRunner", name: str, records: list,
                      prev_response: str, question: str):
    try:
        runner._q.put(f"Question: {question}")
        runner._q.put("")

        # Qdrant semantic search (if index available)
        qdrant_hits = []
        if qdrant_available():
            try:
                runner._q.put("Semantic search across indexed documents…")
                org_slug = (records[0] if records else {}).get("org_slug", "")
                qdrant_hits = qdrant_search(question, org_slug=org_slug, limit=8)
                if qdrant_hits:
                    runner._q.put(f"Found {len(qdrant_hits)} relevant chunk(s):")
                    runner._q.put("")
                    for h in qdrant_hits:
                        runner._q.put(f"  ● {h['date']}  [{h['chunk_type']}]  {h['title']}  (score {h['score']:.2f})")
                        if h['url']:  runner._q.put(f"    {h['url']}")
                        runner._q.put(f"    {h['text'][:200]}")
                        runner._q.put("")
            except Exception as e:
                runner._q.put(f"  (Qdrant unavailable: {e})")

        if not qdrant_hits:
            # Keyword fallback
            terms = [t.lower() for t in question.split() if len(t) > 3]
            runner._q.put(f"Keyword search in {len(records)} loaded records…")
            hits = []
            for r in records:
                ex    = r.get("extracted") or {}
                mdate = str(r.get("meeting_date") or "")[:10]
                title = r.get("title") or r.get("asset_type") or "Meeting"
                url   = r.get("url") or ""
                full  = json.dumps(ex).lower()
                for t in terms:
                    if t in full:
                        snippets = []
                        for field in ("agenda_items", "summary", "ai_alerts_md", "dollar_amounts"):
                            fval = json.dumps(ex.get(field) or "").lower()
                            fi   = fval.find(t)
                            if fi >= 0:
                                raw = json.dumps(ex.get(field) or "")
                                snippets.append(raw[max(0,fi-50):fi+120])
                        hits.append((mdate, title, url, snippets))
                        break
            if hits:
                runner._q.put(f"Found in {len(hits)} meeting(s):")
                for mdate, title, url, snippets in hits[:6]:
                    runner._q.put(f"  ● {mdate}  {title}")
                    if url: runner._q.put(f"    {url}")
                    for snip in snippets[:2]:
                        runner._q.put(f"    …{snip[:140]}…")
                runner._q.put("")

        # Build context from records
        parts = []
        for r in records:
            ex    = r.get("extracted") or {}
            mdate = str(r.get("meeting_date") or "")[:10]
            title = r.get("title") or r.get("asset_type") or "Meeting"
            sec   = [f"── {mdate}  {title}"]
            for it in (ex.get("agenda_items") or [])[:8]:
                txt = it.get("item") or it.get("title") or it.get("description") or ""
                if txt: sec.append(f"  • {txt[:120]}")
            for da in (ex.get("dollar_amounts") or [])[:3]:
                amt = da.get("amount") or da.get("value") or 0
                ctx = (da.get("context") or da.get("description") or "")[:80]
                sec.append(f"  $ {amt}  {ctx}")
            summ = ex.get("summary") or ""
            if summ: sec.append(f"  Summary: {summ[:200]}")
            alerts = ex.get("ai_alerts_md") or ""
            for line in (alerts.split("\n") if alerts else []):
                if line.strip().startswith("•"):
                    sec.append(f"  ALERT: {line.strip()[1:].strip()[:120]}")
            parts.append("\n".join(sec))

        context = "\n\n".join(parts[:20])
        prompt  = f"""{_CIVIC_SYSTEM}

You are analyzing government meeting records for: {name}

Raw meeting data:
{context}

Your previous analysis:
{prev_response[-3000:]}

The user asks: {question}

Answer specifically using evidence from the records above. Cite meeting dates and agenda items.
If you can't find evidence, say so clearly."""

        runner._q.put("Asking AI…")
        runner._q.put("")
        _call_ollama(runner, prompt)
        runner.returncode = 0
    except Exception as exc:
        runner._q.put(f"✗  {exc}")
        import traceback; runner._q.put(traceback.format_exc())
    runner._q.put(None)


def _ask_thread(*, runner: "TaskRunner", question: str, org_filter: str = "",
                seg: Optional[Path] = None, mode_ref=None,
                history: Optional[list] = None):
    """RAG search + civic AI answer. Runs in background. history = prior turns."""
    # Demo mode: skip network/AI, stream scripted responses
    if os.environ.get("OC_DEMO_MODE"):
        global _DEMO_Q_COUNT
        import time as _t
        runner._q.put("▸  Searching…")
        _t.sleep(0.4)
        # Inject scripted EVIDENCE sources
        if mode_ref is not None:
            mode_ref._chunks = _DEMO_SOURCES[:5]
            mode_ref._keyword_chunks = _DEMO_SOURCES[5:]
            mode_ref._gdelt = []
        runner._q.put(f"▸  {len(_DEMO_SOURCES)} sources found")
        _t.sleep(0.2)
        response_idx = min(_DEMO_Q_COUNT, len(_DEMO_RESPONSES) - 1)
        _DEMO_Q_COUNT += 1
        response = _DEMO_RESPONSES[response_idx]
        _demo_stream(runner, response)
        # Accumulate history
        if mode_ref is not None and hasattr(mode_ref, "_last_user_content"):
            mode_ref._last_user_content = question
        return

    try:
        # Phase 1 — semantic search (Qdrant)
        runner._q.put("▸  Searching…")
        chunks: list[dict] = []
        if qdrant_available():
            try:
                chunks = qdrant_search(question, org_slug=org_filter, limit=8)
            except Exception:
                pass

        # Phase 2 — keyword fallback (always runs; catches recent unindexed content)
        seg_dir = seg or _seg_dir()
        keyword_chunks: list[dict] = []
        if seg_dir:
            try:
                kw = keyword_search(question, seg_dir, org_slug=org_filter, limit=6)
                existing_keys = {(c.get("org_slug"), c.get("date")) for c in chunks}
                keyword_chunks = [k for k in kw
                                  if (k.get("org_slug"), k.get("date")) not in existing_keys]
            except Exception as kw_exc:
                runner._q.put(f"▸  keyword search: {kw_exc}")

        # Phase 3 — GDELT national news
        gdelt_articles: list[dict] = []
        try:
            terms = " ".join(question.split()[:6]) + " michigan"
            gdelt_articles = gdelt_headlines(terms, max_records=5, timeout=3)
        except Exception:
            pass

        # Signal results back to AskMode instance so SOURCES panel updates
        if mode_ref is not None:
            mode_ref._chunks         = chunks
            mode_ref._keyword_chunks = keyword_chunks
            mode_ref._gdelt          = gdelt_articles

        all_chunks = chunks + keyword_chunks

        # Enrich Qdrant chunks with actual extracted content from meetings.json
        # (Qdrant chunk 'text' is just title metadata — real content is in extracted fields)
        enriched_chunks = []
        for c in all_chunks:
            if c.get("chunk_type") != "keyword":
                c = _enrich_chunk_from_meetings(c, seg_dir)
            enriched_chunks.append(c)

        # Build context — up to 6 sources, richer text per source
        ctx_parts = []
        for c in enriched_chunks[:6]:
            text_excerpt = c.get("text", "")[:1800]
            if not text_excerpt.strip():
                text_excerpt = c.get("title", "(no content)")
            ctx_parts.append(
                f"[{c.get('org_slug','')} · {c.get('date','')}]\n"
                f"Source: {c.get('title','')}\n{text_excerpt}"
            )
        ctx_text = "\n\n---\n\n".join(ctx_parts) if ctx_parts else "(no relevant documents found)"

        if gdelt_articles:
            news = "\n".join(f"  • {a['date']} — {a['title']}" for a in gdelt_articles[:3])
            ctx_text += f"\n\nRELATED NEWS:\n{news}"

        # Build messages with proper roles (prevents model from echoing instructions)
        user_content = (
            f"GOVERNMENT RECORDS:\n{ctx_text}\n\n"
            f"QUESTION: {question}"
        )

        messages: list[dict] = [{"role": "system", "content": _CIVIC_SYSTEM}]
        if history:
            # Multi-turn: include all prior turns, then new question with fresh context
            messages.extend(history)
            messages.append({"role": "user",
                             "content": f"UPDATED RECORDS:\n{ctx_text}\n\nFOLLOW-UP: {question}"})
        else:
            # First turn
            messages.append({"role": "user", "content": user_content})

        # Store user content on mode_ref before calling AI so poll() can build history
        if mode_ref is not None:
            mode_ref._last_user_content = user_content

        _call_ai(runner, messages)
        runner.returncode = 0

    except Exception as exc:
        runner._q.put(f"✗  {exc}")
        runner.returncode = 1
    runner._q.put(None)


def _rebuild_db_thread(*, runner: "TaskRunner", seg: Path, out: Path):
    try:
        import duckdb
        import pandas as pd
        runner._q.put("Scanning for meetings.json files…")
        files = sorted(seg.rglob("meetings.json"))
        runner._q.put(f"Found {len(files)} body files")
        records: list[dict] = []
        for i, f in enumerate(files):
            try:
                data  = json.loads(f.read_text())
                level = f.parts[-3] if len(f.parts) >= 3 else "unknown"
                for r in data:
                    r.setdefault("level", level)
                records.extend(data)
            except Exception as exc:
                runner._q.put(f"  ⚠  {f.parent.name}: {exc}")
            if (i + 1) % 25 == 0:
                runner._q.put(f"  {i+1}/{len(files)} files · {len(records):,} records")
        runner._q.put(f"Loaded {len(records):,} records from {len(files)} files")
        runner._q.put("Building DataFrame…")
        rows = []
        for r in records:
            ex = r.get("extracted") or {}
            md = r.get("meeting_date")
            md = md[:10] if isinstance(md, str) and md else None
            rows.append({
                "org_slug":   r.get("org_slug"),    "body_name":  r.get("body_name"),
                "place":      r.get("place"),        "state":      r.get("state", "mi"),
                "level":      r.get("level"),        "county":     r.get("county", ""),
                "asset_type": r.get("asset_type"),   "meeting_date": md,
                "title":      r.get("title"),        "url":        r.get("url"),
                "tags":       r.get("tags", []),
                "page_count": ex.get("page_count"),
                "vote_records":    json.dumps(ex["vote_records"])    if ex.get("vote_records")    else None,
                "agenda_items":    json.dumps(ex["agenda_items"])    if ex.get("agenda_items")    else None,
                "dollar_amounts":  json.dumps(ex["dollar_amounts"])  if ex.get("dollar_amounts")  else None,
                "attendees":       json.dumps(ex["attendees"])       if ex.get("attendees")       else None,
            })
        df = pd.DataFrame(rows)
        df["meeting_date"] = pd.to_datetime(df["meeting_date"], errors="coerce")
        runner._q.put(f"DataFrame ready: {len(df):,} rows")
        tmp = out.parent / "_rebuild_tmp.duckdb"
        for p in [tmp, Path(str(tmp) + ".wal"), out, Path(str(out) + ".wal")]:
            if p.exists():
                try: p.unlink()
                except OSError: pass
        runner._q.put("Writing DuckDB…")
        con = duckdb.connect(str(tmp))
        con.execute("CREATE TABLE meetings AS SELECT * FROM df")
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

# ── Full-document reader ────────────────────────────────────────────────────────

def build_reader_lines(row: dict, w: int) -> list[tuple[str, int]]:
    """Build (text, attr) lines for the formatted document reader."""
    wrap_w = max(40, w - 6)
    lines: list[tuple[str, int]] = []

    def L(text: str, attr: int = 0):
        lines.append((text, attr))

    def section(title: str):
        L("", 0)
        L("  " + "─" * min(wrap_w, w - 4), curses.color_pair(_CYAN))
        L(f"  {title}", curses.color_pair(_CYAN) | curses.A_BOLD)
        L("", 0)

    def wrap_block(text: str, attr: int = 0, indent: int = 4):
        if not text or not text.strip():
            return
        for para in text.strip().split("\n"):
            para = para.strip()
            if not para:
                L("", 0); continue
            for line in textwrap.wrap(para, wrap_w - indent) or [para]:
                L(" " * indent + line, attr)

    # Header
    L(f"  {row.get('date','')}  {(row.get('atype','') or '').upper()}  —  {row.get('title','')}", curses.A_BOLD)
    if row.get("body"):
        L(f"  {row['body']}", curses.color_pair(_DIM))
    if row.get("url"):
        L(f"  {row['url']}", curses.color_pair(_CYAN))

    # Priority + topics
    pri = row.get("priority") or ""
    if pri:
        pa = curses.color_pair(_RED) if pri == "high" else (curses.color_pair(_GOLD) if pri == "medium" else curses.color_pair(_GREEN))
        L(f"  Priority: {pri.upper()}", pa | curses.A_BOLD)
    if row.get("topics"):
        L(f"  Topics:  {', '.join(row['topics'])}", curses.color_pair(_CYAN))

    sigs = []
    if row.get("votes"):   sigs.append(f"{row['votes']} vote record(s)")
    if row.get("dollars"): sigs.append(f"{row['dollars']} dollar amount(s)")
    if row.get("tier1"):   sigs.append(f"{row['tier1']} TIER 1 alert(s)")
    if row.get("tier2"):   sigs.append(f"{row['tier2']} TIER 2 alert(s)")
    if sigs:
        L(f"  Signals: {', '.join(sigs)}", curses.color_pair(_GOLD))

    # Summary
    summary = row.get("summary") or ""
    if summary.strip():
        section("AI SUMMARY")
        wrap_block(summary, 0, 4)

    # Alerts
    ext    = row.get("_ext") or {}
    alerts = ext.get("ai_alerts_md") or row.get("alerts_md") or ""
    if alerts and "NO ALERTS" not in alerts.upper():
        section("ALERTS" + ("" if _is_clean_alert(alerts) else " (raw)"))
        for line in alerts.strip().split("\n"):
            s = line.strip()
            if not s:
                L("", 0); continue
            if "[TIER 1" in s or s.startswith("TIER 1"):
                attr = curses.color_pair(_RED) | curses.A_BOLD
            elif "[TIER 2" in s or s.startswith("TIER 2"):
                attr = curses.color_pair(_GOLD) | curses.A_BOLD
            else:
                attr = 0
            for wl in textwrap.wrap(line, wrap_w - 4) or [line]:
                L("    " + wl, attr)

    # Vote records
    votes = ext.get("vote_records") or []
    if votes:
        section(f"VOTE RECORDS  ({len(votes)})")
        for v in votes:
            motion = v.get("motion") or v.get("description") or ""
            result = (v.get("result") or "").upper()
            mover  = v.get("mover") or ""
            ra = curses.color_pair(_GREEN) if any(x in result for x in ("PASS", "APPROV")) else (
                 curses.color_pair(_RED)   if any(x in result for x in ("FAIL", "DENY", "REJECT")) else 0)
            L(f"  {result:<12}", ra | curses.A_BOLD)
            for wl in textwrap.wrap(motion, wrap_w - 4) or ["(no description)"]:
                L("    " + wl, 0)
            if mover: L(f"    Moved by: {mover}", curses.color_pair(_DIM))
            L("", 0)

    # Dollar amounts
    dollars = ext.get("dollar_amounts") or []
    if dollars:
        section(f"DOLLAR AMOUNTS  ({len(dollars)})")
        for d in dollars:
            amt = d.get("amount") or d.get("raw") or ""
            ctx = d.get("context") or d.get("description") or ""
            try:
                amt_s = f"${float(str(amt).replace(',','').replace('$','')):,.0f}"
            except Exception:
                amt_s = str(amt)
            L(f"  {amt_s:<18}", curses.color_pair(_GOLD))
            if ctx:
                for wl in textwrap.wrap(ctx, wrap_w - 6):
                    L("      " + wl, 0)

    # Attendees
    attendees = ext.get("attendees") or []
    if attendees:
        section(f"ATTENDEES  ({len(attendees)})")
        for a in attendees:
            name = a.get("name") or str(a)
            role = a.get("role") or ""
            L(f"  {name:<32} {role}", 0)

    # Public comments
    comments = ext.get("public_comments") or []
    if comments:
        section(f"PUBLIC COMMENTS  ({len(comments)})")
        for c in comments:
            sp  = c.get("speaker") or "?"
            txt = c.get("text") or ""
            L(f"  {sp}:", curses.A_BOLD)
            wrap_block(txt, 0, 6)
            L("", 0)

    # Key phrases
    phrases = ext.get("key_phrases") or []
    if phrases:
        section("KEY PHRASES")
        for i in range(0, len(phrases), 4):
            L("  " + "  ·  ".join(f"[{p}]" for p in phrases[i:i+4]), curses.color_pair(_CYAN))

    L("", 0)
    L("  " + "─" * min(wrap_w, w - 4), curses.color_pair(_DIM))
    return lines

# ── Mode: DIGEST ───────────────────────────────────────────────────────────────

class DigestMode:
    """Cross-org intelligence feed. Reads oc-analysis.duckdb; falls back to JSON scan."""

    def __init__(self):
        self._list     = ScrollList()
        self._items    = []          # list of row dicts
        self._filter   = "tier1"     # "tier1" | "all_ai" | "recent"
        self._days     = 30
        self._reader   = []          # build_reader_lines output for selected item
        self._seg: Optional[Path] = None

    def set_segment(self, seg: Optional[Path]):
        self._seg = seg

    def refresh(self):
        self._items = self._load()
        self._list.load(self._items)
        self._reader = []

    def _load(self) -> list[dict]:
        # Try oc-analysis.duckdb first
        rows = _adb_query("""
            SELECT org_slug, doc_date, doc_type, doc_title, doc_url,
                   priority, summary, alerts_md, tier1_count, tier2_count,
                   vote_count, dollar_count
            FROM doc_analysis
            WHERE doc_date >= ?
            ORDER BY tier1_count DESC, doc_date DESC
            LIMIT 200
        """, [f"{(2025 if self._days < 0 else __import__('datetime').date.today() - __import__('datetime').timedelta(days=self._days)).isoformat() if False else ((__import__('datetime').date.today() - __import__('datetime').timedelta(days=self._days)).isoformat())}"])

        if rows:
            items = []
            for r in rows:
                t1, t2 = r.get("tier1_count", 0) or 0, r.get("tier2_count", 0) or 0
                if self._filter == "tier1" and t1 == 0:
                    continue
                items.append({
                    "org_slug":  r.get("org_slug", ""),
                    "date":      (r.get("doc_date") or "")[:10],
                    "atype":     r.get("doc_type", ""),
                    "title":     r.get("doc_title", ""),
                    "url":       r.get("doc_url", ""),
                    "priority":  r.get("priority", ""),
                    "summary":   r.get("summary", ""),
                    "alerts_md": r.get("alerts_md", ""),
                    "tier1":     t1,
                    "tier2":     t2,
                    "votes":     r.get("vote_count", 0) or 0,
                    "dollars":   r.get("dollar_count", 0) or 0,
                    "_ext":      {"ai_alerts_md": r.get("alerts_md", "")},
                    "_source":   "duckdb",
                })
            if items:
                return items

        # Fallback: scan JSON for most recent meetings with any AI data
        orgs  = scan_orgs(self._seg)
        items = []
        for org in orgs[:50]:
            try:
                meetings = load_meetings(org["path"])
                for m in meetings[:10]:
                    if not m.get("has_ai") and not m.get("tier1"):
                        continue
                    if self._filter == "tier1" and m["tier1"] == 0:
                        continue
                    items.append({
                        **m,
                        "org_slug": org["slug"],
                        "_source":  "json",
                    })
            except Exception:
                continue
        items.sort(key=lambda x: (-(x.get("tier1") or 0), x.get("date", "")), reverse=False)
        items.sort(key=lambda x: (-(x.get("tier1") or 0)))
        return items[:200]

    def draw(self, win, h: int, w: int):
        win.erase()
        split = max(30, min(40, w // 3))

        # Header
        filter_lbl = {"tier1": "TIER 1 only", "all_ai": "all AI-tagged", "recent": "recent meetings"}[self._filter]
        has_db = _ANALYSIS_DB.exists()
        src    = "oc-analysis.duckdb" if has_db else "JSON scan"
        _put(win, 0, 0,
             f" DIGEST  [{len(self._items)} items · {filter_lbl} · {self._days}d · {src}]",
             curses.color_pair(_HDR) | curses.A_BOLD)
        _put(win, 0, w - 30,
             "1:TIER1  2:all-AI  3:recent  /=Ask",
             curses.color_pair(_HDR))

        # Left: alert list
        list_h = h - 2
        for row_i, selected, item in self._list.visible(list_h):
            y    = row_i - self._list.offset + 1
            t1   = item.get("tier1", 0)
            t2   = item.get("tier2", 0)
            slug = (item.get("org_slug") or "")[:18]
            date = (item.get("date") or "")[:10]

            if selected:
                attr = curses.color_pair(_SEL) | curses.A_BOLD
            elif t1:
                attr = curses.color_pair(_RED)
            elif t2:
                attr = curses.color_pair(_GOLD)
            else:
                attr = 0

            tier_s = f"T{t1}" if t1 else (f"t{t2}" if t2 else "  ")
            _put(win, y, 0,
                 f" {tier_s} {date}  {slug:<18}"[:split-1],
                 attr)

        # Divider
        for y in range(h):
            _put(win, y, split, "│", curses.color_pair(_DIM))

        # Right: reader for selected item
        rx = split + 1
        rw = w - split - 1
        item = self._list.selected()
        if not item:
            _put(win, h // 2, rx + 2, "Select an alert on the left", curses.color_pair(_DIM))
        else:
            if not self._reader:
                self._reader = build_reader_lines(item, rw)
            area = h - 2
            for i, (text, attr) in enumerate(self._reader[:area]):
                _put(win, 1 + i, rx, text[:rw - 1], attr)

        _put(win, h - 1, 0,
             " j/k:navigate  Enter:fullscreen  d:digest  b:browse  /:ask  p:pipeline  r:refresh",
             curses.color_pair(_DIM))
        win.noutrefresh()

    def handle_key(self, key: int, h: int) -> Optional[str]:
        visible = h - 2
        if key in (ord('j'), curses.KEY_DOWN): self._list.move(1, visible);  self._reader = []
        elif key in (ord('k'), curses.KEY_UP): self._list.move(-1, visible); self._reader = []
        elif key == ord('g'):                  self._list.jump(0, visible);   self._reader = []
        elif key == ord('G'):                  self._list.jump(9999, visible); self._reader = []
        elif key == ord('1'): self._filter = "tier1";   self.refresh()
        elif key == ord('2'): self._filter = "all_ai";  self.refresh()
        elif key == ord('3'): self._filter = "recent";  self.refresh()
        return None

    def poll(self) -> bool:
        return False

# ── Mode: BROWSE ───────────────────────────────────────────────────────────────

_BROWSE_ORGS     = "orgs"
_BROWSE_MEETINGS = "meetings"
_BROWSE_READER   = "reader"

class BrowseMode:
    """Org list → meetings → view-only reader. AI ops live in PIPELINE."""

    _MTG_VIS = 8

    def __init__(self, seg: Optional[Path]):
        self._seg       = seg
        self._state     = _BROWSE_ORGS
        self._orgs      = ScrollList()
        self._mtg       = ScrollList()
        self._orgs_data: list[dict] = []
        self._mtg_data:  list[dict] = []
        self._reader:    list[tuple[str,int]] = []
        self._r_scroll   = 0
        self._runner     = TaskRunner()
        self._out_scroll = 0
        self._out_focus  = False
        self._out_done   = True
        self._follow_up  = False
        self._fu_text    = ""
        self._brief_recs: list = []
        self._brief_name = ""
        self._last_op    = None
        self._search     = ""
        self._searching  = False

    def refresh(self):
        self._orgs_data = scan_orgs(self._seg)
        self._apply_filter()

    def _apply_filter(self):
        if self._search:
            q = self._search.lower()
            self._orgs.load([o for o in self._orgs_data
                             if q in o["slug"].lower()])
        else:
            self._orgs.load(self._orgs_data)

    def _load_meetings(self, org: dict):
        try:
            self._mtg_data = load_meetings(org["path"])
        except Exception:
            self._mtg_data = []
        self._mtg.load(self._mtg_data)

    def draw(self, win, h: int, w: int):
        win.erase()
        split = max(26, min(36, w // 3))

        # Left panel: org list
        slug_w = split - 7
        if self._searching or self._search:
            q_d = self._search + ("█" if self._searching else "")
            _put(win, 0, 1, f"/{q_d:<{split-4}}", curses.color_pair(_HDR) | curses.A_BOLD)
        else:
            _put(win, 0, 1, f"  {'Body':<{slug_w}} {'Recs':>4}", curses.color_pair(_HDR) | curses.A_BOLD)

        list_h = h - 2
        for row_i, sel, org in self._orgs.visible(list_h):
            y    = row_i - self._orgs.offset + 1
            attr = curses.color_pair(_SEL) if sel else 0
            # Use narrow ASCII-safe bullet to avoid wide-char shift on Windows Terminal
            ai_chr = "+" if org["tagged"] > 0 else " "
            ai_attr = curses.color_pair(_GREEN) if (org["tagged"] and not sel) else attr
            slug_w  = split - 7           # slug field width (space for bullet + count)
            slug_s  = org['slug'][:slug_w]
            _put(win, y, 1, ai_chr, ai_attr)
            _put(win, y, 3, f"{slug_s:<{slug_w}} {org['total']:>4}", attr)

        # Divider
        for y in range(h):
            _put(win, y, split, "│", curses.color_pair(_DIM))

        # Right panel
        rx = split + 1
        rw = w - split - 1
        self._draw_right(win, h, rx, rw)

        # Footer
        if self._searching:
            _put(win, h-1, 0, " [SEARCH] type to filter  Esc:exit", curses.color_pair(_GOLD) | curses.A_BOLD)
        elif self._out_focus and self._runner.lines:
            if self._follow_up:
                _put(win, h-1, 0,
                     f" Ask AI › {self._fu_text}_  (Enter=send  Esc=cancel)",
                     curses.color_pair(_SEL) | curses.A_BOLD)
            else:
                _put(win, h-1, 0,
                     " [OUTPUT] j/k:scroll  ?:follow-up  Space:fullscreen  Esc:exit",
                     curses.color_pair(_GOLD))
        else:
            _put(win, h-1, 0,
                 " j/k:orgs  ↑↓:meetings  Enter:reader  b:body-brief  /:filter",
                 curses.color_pair(_DIM))
        win.noutrefresh()

    def _draw_right(self, win, h: int, x: int, w: int):
        org = self._orgs.selected()
        if not org:
            _put(win, h//2, x+2,
                 "j/k:select org  ↑↓:select meeting  Enter:reader  b:body-brief",
                 curses.color_pair(_DIM))
            return

        # Header
        tagged_pct = int(100 * org["tagged"] / org["total"]) if org["total"] else 0
        _put(win, 0, x, f" {org['slug']}", curses.color_pair(_HDR) | curses.A_BOLD)
        _put(win, 1, x+1,
             f"{org['total']} records · {org['extracted']} PDFs · {org['tagged']} tagged ({tagged_pct}%) · last: {org['last']}",
             curses.color_pair(_DIM))

        y = 2
        _hline(win, y, x + w, curses.color_pair(_DIM)); y += 1

        # Meeting list
        _put(win, y, x+1, f"Meetings ({len(self._mtg_data)})  ↑↓:select  Enter:reader",
             curses.color_pair(_DIM) | curses.A_BOLD)
        y += 1
        mtg_y0 = y
        for mi, sel, m in self._mtg.visible(self._MTG_VIS):
            attr = curses.color_pair(_SEL) if sel else 0
            t1   = m.get("tier1", 0)
            has  = m.get("has_ext") or m.get("has_ai")
            ind  = "!" if t1 else ("●" if has else "○")
            ind_a = (curses.color_pair(_RED) if t1 else
                     (curses.color_pair(_GREEN) if has else curses.color_pair(_DIM))) if not sel else attr
            label = f"  {m['date'][:10]}  {(m['title'] or m['atype'] or 'Meeting')[:w-18]}"
            _put(win, y, x, label[:w], attr)
            _put(win, y, x+14, ind, ind_a)
            y += 1
        while y < mtg_y0 + self._MTG_VIS + 1:
            y += 1

        _hline(win, y, x + w, curses.color_pair(_DIM)); y += 1
        out_y0 = y

        # Output panel — body-brief output OR rich saved data for selected meeting
        m_sel = self._mtg.selected()
        if self._runner.lines:
            area  = max(1, h - out_y0 - 2)
            out   = self._runner.lines
            total = len(out)
            max_s = max(0, total - area)
            if self._runner.running:
                self._out_scroll = max_s
                self._out_done   = False
            elif not self._out_done:
                self._out_scroll = 0
                self._out_done   = True
                if total > 8:
                    self._out_focus = True
            else:
                self._out_scroll = min(self._out_scroll, max_s)
            for i, line in enumerate(out[self._out_scroll: self._out_scroll + area]):
                _put(win, out_y0+i, x+1, line[:w-2], _ai_attr(line))
            if max_s > 0:
                pct = int(100 * self._out_scroll / max_s)
                _put(win, out_y0, x + max(2, w-18), f"{pct}%  {self._out_scroll+1}/{total}",
                     curses.color_pair(_DIM))
            if self._runner.running:
                _put(win, h-2, x+1, "⠿ Running…  J/K:scroll  Space:fullscreen",
                     curses.color_pair(_GOLD))
            elif self._runner.done and not self._out_focus:
                remaining = max(0, total - (self._out_scroll + area))
                msg = (f"▼ {remaining} more  J:scroll  Space:fullscreen  Esc:clear" if remaining
                       else "✓ Done  J/K:scroll  Space:fullscreen  Esc:clear")
                _put(win, h-2, x+1, msg[:w-2],
                     curses.color_pair(_GOLD) if remaining else curses.color_pair(_GREEN))
        elif m_sel:
            # Rich saved-data view for the selected meeting
            ry = out_y0
            pri    = m_sel.get("priority") or ""
            topics = m_sel.get("topics") or []
            t1c    = m_sel.get("tier1", 0)
            t2c    = m_sel.get("tier2", 0)
            votes  = m_sel.get("votes", 0)
            dolls  = m_sel.get("dollars", 0)

            if pri:
                pa = (curses.color_pair(_RED)   if pri == "high"   else
                      curses.color_pair(_GOLD)  if pri == "medium" else
                      curses.color_pair(_GREEN))
                _put(win, ry, x+1, f"Priority: {pri.upper()}", pa | curses.A_BOLD)
                ry += 1
            if topics:
                _put(win, ry, x+1, f"Topics:  {', '.join(topics[:5])}", curses.color_pair(_CYAN))
                ry += 1

            # TIER summary
            tier_parts = []
            if t1c: tier_parts.append(f"TIER 1: {t1c}")
            if t2c: tier_parts.append(f"TIER 2: {t2c}")
            if votes: tier_parts.append(f"{votes} vote(s)")
            if dolls: tier_parts.append(f"{dolls} $amount(s)")
            if tier_parts:
                tier_attr = (curses.color_pair(_RED)  if t1c else
                             curses.color_pair(_GOLD) if t2c else
                             curses.color_pair(_DIM))
                _put(win, ry, x+1, "  ".join(tier_parts), tier_attr)
                ry += 1

            # First 2 alert lines
            ext    = m_sel.get("_ext") or {}
            alerts = ext.get("ai_alerts_md") or ""
            if alerts and "NO ALERTS" not in alerts.upper():
                alert_lines = [ln.strip() for ln in alerts.split("\n")
                               if ln.strip() and not ln.strip().startswith("#")][:2]
                for aln in alert_lines:
                    if ry >= h - 3: break
                    al_attr = (curses.color_pair(_RED)  | curses.A_BOLD if "TIER 1" in aln else
                               curses.color_pair(_GOLD) | curses.A_BOLD if "TIER 2" in aln else
                               curses.color_pair(_DIM))
                    _put(win, ry, x+1, aln[:w-3], al_attr)
                    ry += 1

            # Agenda items
            agenda = ext.get("agenda_items") or []
            if agenda and ry < h - 4:
                _put(win, ry, x+1, f"Agenda ({len(agenda)} items):",
                     curses.color_pair(_DIM) | curses.A_BOLD)
                ry += 1
                for it in agenda[:3]:
                    if ry >= h - 3: break
                    txt = (it.get("item") or it.get("title") or it.get("description") or "")
                    if txt:
                        _put(win, ry, x+2, f"• {txt[:w-5]}", 0)
                        ry += 1

            # Hint line
            if ry < h - 1:
                _put(win, h-2, x+1, "Enter:fullscreen reader  b:body-brief",
                     curses.color_pair(_DIM))
        else:
            _put(win, out_y0, x+1,
                 "j/k:select org  ↑↓:select meeting  Enter:reader  b:body-brief",
                 curses.color_pair(_DIM))

    def handle_key(self, key: int, h: int) -> Optional[str]:
        visible = h - 2

        # Output focus mode captures all keys
        if self._out_focus and self._runner.lines:
            if self._follow_up:
                if key in (10, 13) and self._fu_text.strip():
                    q = self._fu_text.strip()
                    self._fu_text = ""; self._follow_up = False
                    prev = "\n".join(self._runner.lines)
                    self._runner = TaskRunner(); self._out_scroll = 0
                    self._out_done = False; self._out_focus = False
                    self._runner.start_fn(_follow_up_thread,
                        label=f"Follow-up: {q[:60]}",
                        name=self._brief_name, records=self._brief_recs,
                        prev_response=prev, question=q)
                elif key == 27: self._follow_up = False; self._fu_text = ""
                elif key in (curses.KEY_BACKSPACE, 127, 8): self._fu_text = self._fu_text[:-1]
                elif 32 <= key <= 126: self._fu_text += chr(key)
                return None
            if key in (ord('j'), curses.KEY_DOWN, ord('J')):
                self._out_scroll += 10 if key == ord('J') else 1
            elif key in (ord('k'), curses.KEY_UP, ord('K')):
                self._out_scroll = max(0, self._out_scroll - (10 if key == ord('K') else 1))
            elif key in (ord('?'), ord('f')) and self._brief_recs and self._runner.done:
                self._follow_up = True; self._fu_text = ""
            elif key in (27, curses.KEY_BACKSPACE, 127, 8):
                self._out_focus = False
                if not self._runner.running:
                    self._runner = TaskRunner(); self._out_scroll = 0; self._out_done = True
            return None

        # Search mode
        if key == ord('/'):
            self._searching = True; return None
        if self._searching:
            if key in (27, 10, 13): self._searching = False
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                self._search = self._search[:-1]; self._apply_filter()
            elif 32 <= key <= 126:
                self._search += chr(key); self._apply_filter()
            return None

        # Org list navigation
        if key in (ord('j'), curses.KEY_LEFT):
            self._orgs.move(1, visible); self._mtg.load([]); self._mtg_data = []
            org = self._orgs.selected()
            if org: self._load_meetings(org)
        elif key in (ord('k'), curses.KEY_RIGHT):
            self._orgs.move(-1, visible); self._mtg.load([]); self._mtg_data = []
            org = self._orgs.selected()
            if org: self._load_meetings(org)
        elif key == ord('g'): self._orgs.jump(0, visible)
        elif key == ord('G'): self._orgs.jump(9999, visible)

        # Meeting navigation (arrow keys)
        elif key == curses.KEY_DOWN: self._mtg.move(1, self._MTG_VIS)
        elif key == curses.KEY_UP:   self._mtg.move(-1, self._MTG_VIS)

        elif key == ord('J'): self._out_scroll += 10
        elif key == ord('K'): self._out_scroll = max(0, self._out_scroll - 10)

        elif key == 27:
            if self._search:
                self._search = ""; self._apply_filter()
            elif not self._runner.running:
                self._runner = TaskRunner(); self._out_scroll = 0
                self._out_done = True; self._out_focus = False

        elif key in (10, 13):
            # Enter on meeting → open reader in fullscreen
            m = self._mtg.selected()
            if m:
                return "READER"   # signal to App to open fullscreen reader

        else:
            self._handle_ops(key)

        return None

    def _handle_ops(self, key: int):
        org = self._orgs.selected()
        if not org or self._runner.running:
            return
        slug = org["slug"]
        seg  = self._seg

        if key == ord('b'):
            raw_records = []
            if seg:
                found = list(seg.rglob(f"{slug}/meetings.json"))
                if found:
                    try:
                        all_r = json.loads(found[0].read_text())
                        raw_records = [r for r in all_r if r.get("extracted")
                                       and set((r.get("extracted") or {}).keys()) - {"ai_url_gone"}]
                    except Exception:
                        pass
            # Demo mode: bypass the "no data" guard — _body_brief_thread handles it
            if not raw_records and os.environ.get("OC_DEMO_MODE"):
                raw_records = [{"meeting_date": "2026-03-11", "title": "Demo", "extracted": {"summary": ""}}]
            if not raw_records:
                self._runner = TaskRunner()
                self._runner.lines = ["✗  No extracted data yet",
                                      "   Run extract/tag in PIPELINE first"]
                self._runner.done  = True
            else:
                self._runner = TaskRunner(); self._out_scroll = 0; self._out_done = False
                self._out_focus = False; self._last_op = 'b'
                self._brief_recs  = raw_records[-24:]
                self._brief_name  = slug
                self._runner.start_fn(_body_brief_thread,
                    label=f"Body brief  {slug}  ({len(raw_records)} meetings)",
                    name=slug, records=self._brief_recs)

    def poll(self) -> bool:
        return self._runner.poll()

    def get_selected_meeting(self) -> Optional[dict]:
        return self._mtg.selected()

    def jump_to(self, org_slug: str, date: str = ""):
        """Navigate to a specific org (and optionally meeting date) from ASK sources panel."""
        # Find the org
        org = next((o for o in self._orgs_data if o["slug"] == org_slug), None)
        if not org:
            return
        # Select it in the list
        for i, o in enumerate(self._orgs_data):
            if o["slug"] == org_slug:
                self._orgs.jump(i, 20)
                break
        self._load_meetings(org)
        self._state = _BROWSE_MEETINGS
        # If a date is provided, jump to that meeting
        if date:
            for i, m in enumerate(self._mtg_data):
                if (m.get("date") or m.get("meeting_date") or m.get("src_date") or "")[:10] == date[:10]:
                    self._mtg.jump(i, self._MTG_VIS)
                    break

    def get_runner(self) -> TaskRunner:
        return self._runner

# ── Mode: ASK ─────────────────────────────────────────────────────────────────

class AskMode:
    """Natural language civic AI chat with Qdrant RAG and optional GDELT enrichment."""

    def __init__(self):
        self._question   = ""
        self._typing     = True        # True = in input mode
        self._runner     = TaskRunner()
        self._chunks:         list[dict] = []  # Qdrant results
        self._keyword_chunks: list[dict] = []  # keyword fallback results
        self._gdelt:          list[dict] = []  # GDELT national news articles
        self._out_scroll = 0
        self._out_done   = True
        self._out_focus  = False
        self._follow_up  = False
        self._fu_text    = ""
        self._org_filter = ""          # restrict search to this org
        self._seg: Optional[Path] = None
        self._idx_runner = TaskRunner()  # background tag+index runner (u key)
        self._src_sel    = -1           # selected source index (-1 = none)
        self._src_focus  = False        # True = arrow keys navigate sources, not output
        self._src_detail: Optional[dict] = None   # source being viewed inline (replaces AI panel)
        self._history:    list[dict] = []   # conversation turns for follow-up context
        self._last_answer       = ""        # completed answer text (used to build history)
        self._last_user_content = ""        # user turn content (used to build history)

    def reset(self):
        self._question        = ""
        self._typing          = True
        self._runner          = TaskRunner()
        self._chunks          = []
        self._keyword_chunks  = []
        self._gdelt           = []
        self._out_scroll      = 0
        self._out_done        = True
        self._out_focus       = False
        self._follow_up       = False
        self._fu_text         = ""
        self._src_sel           = -1
        self._src_focus         = False
        self._src_detail        = None
        self._history           = []
        self._last_answer       = ""
        self._last_user_content = ""

    def draw(self, win, h: int, w: int):
        win.erase()
        split = max(28, w // 3)

        # Header — show index status + staleness warning
        vects     = qdrant_count() if qdrant_available() else 0
        scope_s   = f" · {self._org_filter}" if self._org_filter else ""
        vec_mtime = _qdrant_mtime()
        seg_dir   = self._seg or _seg_dir()
        idx_stale = False
        if seg_dir and vec_mtime > 0:
            try:
                import time as _time
                week_ago = _time.time() - 7 * 86400
                # Stale only if a meetings.json was modified in the last 7 days AND after the index
                recent_newer = any(
                    f.stat().st_mtime > vec_mtime and f.stat().st_mtime > week_ago
                    for f in seg_dir.rglob("meetings.json")
                )
                idx_stale = recent_newer
            except Exception:
                pass
        # Index status (also show background update status if running)
        idx_updating = self._idx_runner.running
        if idx_updating:
            # Show the most recent line from the runner so the user can see progress
            recent = next(
                (ln for ln in reversed(self._idx_runner.lines) if ln.strip()),
                "starting…"
            )
            idx_s   = f"⟳ {recent[:60]}"
            hdr_col = curses.color_pair(_CYAN)
        elif self._idx_runner.done and self._idx_runner.returncode == 0 and self._idx_runner.lines:
            idx_s   = "✓ index updated"
            hdr_col = curses.color_pair(_GREEN)
        elif not vects:
            idx_s   = "no index · keyword search active · [u] build index"
            hdr_col = curses.color_pair(_GOLD)
        elif idx_stale:
            idx_s   = f"{vects} indexed ⚠ stale  [u]=update now"
            hdr_col = curses.color_pair(_GOLD)
        else:
            idx_s   = f"{vects} indexed ✓"
            hdr_col = curses.color_pair(_HDR)
        _put(win, 0, 0,
             f" ASK  [{idx_s}{scope_s}]"[:w-1],
             hdr_col | curses.A_BOLD)

        # Left: context sources
        all_local = self._chunks + getattr(self, '_keyword_chunks', [])
        n_gdelt   = len(self._gdelt)

        if not all_local and not self._gdelt:
            _put(win, 1, 1, "SOURCES", curses.color_pair(_DIM) | curses.A_BOLD)
            _hline(win, 2, split, curses.color_pair(_DIM))
            y = 3
            _put(win, y, 1, "Gov records + news", curses.color_pair(_DIM)); y += 1
            _put(win, y, 1, "matched to your query", curses.color_pair(_DIM)); y += 1
            _put(win, y, 1, "appear here. ↑↓ to", curses.color_pair(_DIM)); y += 1
            _put(win, y, 1, "select, Enter=reader.", curses.color_pair(_DIM))
        else:
            # EVIDENCE panel header
            n_kw  = len(getattr(self, '_keyword_chunks', []))
            n_vec = len(self._chunks)
            focus_hint = " ↑↓ Enter:read" if self._src_focus else " Tab:explore"
            hdr_label = f" EVIDENCE {n_vec+n_kw}"
            _put(win, 1, 0, (hdr_label + focus_hint)[:split-1],
                 curses.color_pair(_CYAN) | curses.A_BOLD)
            _hline(win, 2, split, curses.color_pair(_DIM))
            y = 3

            for idx, c in enumerate(all_local[:10]):
                if y >= h - 6: break
                score      = c.get("score", 0)
                ctype      = c.get("chunk_type", "")
                is_keyword = ctype == "keyword"
                date_s     = (c.get("date") or "")[:10]
                # Friendly body name: strip "Cascade Township" prefix if it's the focused org
                title_raw  = c.get("title", "")
                # Shorten common prefix
                for prefix in ("Cascade Township ", "Cascade Twp "):
                    if title_raw.startswith(prefix):
                        title_raw = title_raw[len(prefix):]
                        break
                title_s = title_raw[:split-3]
                snippet = c.get("text","")[:split-3]
                is_sel  = (idx == self._src_sel)

                if is_keyword:
                    sc = curses.color_pair(_CYAN)
                    badge = "KW"
                elif score > 0.65:
                    sc = curses.color_pair(_GREEN)
                    badge = f"{int(score*100)}%"
                elif score > 0.55:
                    sc = curses.color_pair(_GOLD)
                    badge = f"{int(score*100)}%"
                else:
                    sc = curses.color_pair(_DIM)
                    badge = f"{int(score*100)}%"

                row_attr = curses.color_pair(_SEL) | curses.A_BOLD if is_sel else sc
                _put(win, y, 0, f" {badge:>3} {date_s}"[:split-1], row_attr)
                y += 1
                if y < h - 5:
                    _put(win, y, 2, title_s[:split-3], curses.color_pair(_DIM) if not is_sel else row_attr)
                    y += 1
                y += 1  # blank row between sources

            # NATIONAL NEWS section
            if self._gdelt and y < h - 4:
                _put(win, y, 0, f" NATIONAL NEWS  [{n_gdelt}]",
                     curses.color_pair(_MAG) | curses.A_BOLD); y += 1
                _hline(win, y, split, curses.color_pair(_DIM)); y += 1
                for a in self._gdelt:
                    if y >= h - 3: break
                    _put(win, y, 1, f"{a.get('date','')} {a.get('title','')[:split-14]}",
                         curses.color_pair(_MAG)); y += 1
                    _put(win, y, 2, a.get('source','')[:split-4],
                         curses.color_pair(_DIM)); y += 1
                    y += 1

        # Divider
        for dy in range(h):
            _put(win, dy, split, "│", curses.color_pair(_DIM))

        # Right: AI response OR source detail
        rx = split + 1
        rw = w - split - 1

        # Source detail inline view (Esc to return to AI response)
        if self._src_detail:
            src = self._src_detail
            title  = src.get("title", "")
            date_s = src.get("date", "")
            url    = src.get("url", "") or ""
            text   = src.get("text", "")
            ctype  = src.get("chunk_type", "")
            org    = src.get("org_slug", "")
            score  = src.get("score", 0)

            _put(win, 1, rx, f"SOURCE DETAIL  {date_s}  {org}"[:rw-1],
                 curses.color_pair(_CYAN) | curses.A_BOLD)
            _hline(win, 2, split + rw, curses.color_pair(_DIM))
            y = 3
            # Wrap title
            for chunk in [title[i:i+rw-1] for i in range(0, min(len(title), rw*3), rw-1)]:
                if y >= h-5: break
                _put(win, y, rx, chunk, curses.color_pair(_GREEN) | curses.A_BOLD); y += 1
            if url and y < h-5:
                _put(win, y, rx, url[:rw-1], curses.color_pair(_DIM)); y += 1
            if ctype and y < h-5:
                _put(win, y, rx, f"Type: {ctype}  Score: {score:.2f}", curses.color_pair(_DIM)); y += 1
            y += 1

            # Wrap and show text content
            line_buf = ""
            for tok in text.split():
                if len(line_buf) + len(tok) + 1 > rw - 2:
                    if y >= h - 5: break
                    _put(win, y, rx, line_buf, 0); y += 1
                    line_buf = tok
                else:
                    line_buf = (line_buf + " " + tok).strip()
            if line_buf and y < h - 5:
                _put(win, y, rx, line_buf, 0)

            _put(win, h-4, rx, "Esc:back to AI answer", curses.color_pair(_DIM))
            win.noutrefresh()
            return

        # Welcome state — shown when no question has been asked yet
        if self._typing and not self._question and not self._runner.lines:
            _put(win, 1, rx, "OpenCommunity  civic intelligence", curses.color_pair(_CYAN) | curses.A_BOLD)
            _hline(win, 2, split + rw, curses.color_pair(_DIM))
            y = 4
            _put(win, y, rx, "Ask anything about your local government.", curses.color_pair(_GREEN)); y += 2

            examples = [
                "What did the board vote on last month?",
                "Any new development proposals pending approval?",
                "Who opposed the data center moratorium?",
                "What are residents concerned about?",
                "Show me dollar amounts approved this year",
            ]
            _put(win, y, rx, "Try asking:", curses.color_pair(_DIM) | curses.A_BOLD); y += 1
            for ex in examples:
                if y >= h - 8: break
                _put(win, y, rx, f"  · {ex}", curses.color_pair(_DIM)); y += 1

            # Load recent alerts from meetings.json for the welcome display
            y += 1
            if y < h - 8:
                seg_d = self._seg or _seg_dir()
                alerts_shown = 0
                if seg_d and alerts_shown == 0:
                    _put(win, y, rx, "Recent alerts:", curses.color_pair(_GOLD) | curses.A_BOLD); y += 1
                    try:
                        for mf in sorted(seg_d.rglob("meetings.json"),
                                         key=lambda f: f.stat().st_mtime, reverse=True)[:5]:
                            if y >= h - 5 or alerts_shown >= 3: break
                            try:
                                data = json.loads(mf.read_text())
                                for r in data:
                                    if alerts_shown >= 3: break
                                    ex = r.get("extracted") or {}
                                    al = ex.get("ai_alerts_md") or ""
                                    date_s = str(r.get("meeting_date") or r.get("src_date") or "")[:10]
                                    for line in al.split("\n"):
                                        if line.strip().startswith("•") or line.strip().startswith("-"):
                                            txt = line.strip().lstrip("•-").strip()[:rw-6]
                                            if y < h - 5:
                                                _put(win, y, rx, f"  ⚑ {txt}", curses.color_pair(_MAG)); y += 1
                                                if date_s:
                                                    _put(win, y, rx+4, date_s, curses.color_pair(_DIM)); y += 1
                                            alerts_shown += 1
                                            break
                            except Exception:
                                pass
                    except Exception:
                        pass
                if alerts_shown == 0 and y < h - 5:
                    _put(win, y, rx, "  (no alerts yet — run pipeline to tag meetings)", curses.color_pair(_DIM))
            win.noutrefresh()
            return

        _put(win, 1, rx, "CIVIC INTELLIGENCE", curses.color_pair(_DIM) | curses.A_BOLD)
        _hline(win, 2, rx + rw, curses.color_pair(_DIM))

        if self._runner.lines:
            area  = h - 5
            # Word-wrap lines so text never gets truncated at column edge
            out: list[str] = []
            for raw_ln in self._runner.lines:
                if len(raw_ln) <= rw - 2:
                    out.append(raw_ln)
                else:
                    cur = ""
                    for tok in raw_ln.split():
                        if cur and len(cur) + 1 + len(tok) > rw - 2:
                            out.append(cur); cur = tok
                        else:
                            cur = (cur + " " + tok).strip()
                    if cur: out.append(cur)
            total = len(out)
            max_s = max(0, total - area)
            if self._runner.running:
                self._out_scroll = max_s; self._out_done = False
            elif not self._out_done:
                # Stay at bottom when done so the user sees the end of the response
                self._out_scroll = max_s; self._out_done = True
                if total > 4: self._out_focus = True
            else:
                self._out_scroll = min(self._out_scroll, max_s)
            for i, line in enumerate(out[self._out_scroll: self._out_scroll + area]):
                _put(win, 3+i, rx, line, _ai_attr(line))
            if self._runner.running:
                _put(win, h-4, rx, "⠿ Generating…", curses.color_pair(_GOLD))
            elif self._runner.done and self._out_focus:
                _put(win, h-4, rx,
                     "j/k:scroll  Tab:sources  ?:follow-up  Space:fullscreen  Esc:new",
                     curses.color_pair(_GREEN))

        # Input bar at bottom
        _hline(win, h-3, w, curses.color_pair(_DIM))
        if self._follow_up:
            _put(win, h-2, 0,
                 f" Ask AI › {self._fu_text}_  (Enter=send  Esc=cancel)",
                 curses.color_pair(_SEL) | curses.A_BOLD)
        elif self._typing:
            _put(win, h-2, 0,
                 f" ❯ {self._question}_",
                 curses.color_pair(_SEL) | curses.A_BOLD)
            _put(win, h-1, 0,
                 " Type your question · Enter=ask · searches local gov + national news · Esc=back",
                 curses.color_pair(_DIM))
        else:
            _put(win, h-2, 1, f"❯ {self._question[:w-4]}", curses.color_pair(_DIM))
            _put(win, h-1, 0,
                 " /=new question  Tab:sources  ?:follow-up  Space:fullscreen  Esc=back",
                 curses.color_pair(_DIM))

        win.noutrefresh()

    def handle_key(self, key: int, h: int) -> Optional[str]:
        # Follow-up mode
        if self._follow_up:
            if key in (10, 13) and self._fu_text.strip():
                q = self._fu_text.strip(); self._fu_text = ""; self._follow_up = False
                # Build history snapshot before clearing runner
                # (also snapshot if poll() hasn't had a chance yet)
                if self._last_answer and self._last_user_content:
                    if not self._history or self._history[-1].get("role") != "assistant":
                        self._history.append({"role": "user",    "content": self._last_user_content})
                        self._history.append({"role": "assistant", "content": self._last_answer})
                    self._last_answer = ""
                self._runner     = TaskRunner()
                self._out_done   = False
                self._out_focus  = False
                self._src_detail = None
                self._runner.start_fn(_ask_thread,
                    label=f"Follow-up: {q[:60]}",
                    question=q,
                    org_filter=self._org_filter,
                    seg=self._seg,
                    history=list(self._history),   # pass a copy of current history
                    mode_ref=self)
            elif key == 27: self._follow_up = False; self._fu_text = ""
            elif key in (curses.KEY_BACKSPACE, 127, 8): self._fu_text = self._fu_text[:-1]
            elif 32 <= key <= 126: self._fu_text += chr(key)
            return None

        # Source detail view — Esc dismisses
        if self._src_detail is not None:
            if key == 27:
                self._src_detail = None
                self._src_focus  = True
            return None

        # Source list focus — Tab toggles between source nav and output scroll
        all_sources = self._chunks + getattr(self, '_keyword_chunks', [])
        if self._src_focus and all_sources:
            if key in (curses.KEY_DOWN, ord('j')):
                self._src_sel = min(self._src_sel + 1, len(all_sources) - 1)
            elif key in (curses.KEY_UP, ord('k')):
                self._src_sel = max(0, self._src_sel - 1)
            elif key in (9,):  # Tab → back to output
                self._src_focus = False; self._out_focus = bool(self._runner.lines)
            elif key in (10, 13) and self._src_sel >= 0:
                # Show source inline — stay in ASK mode
                self._src_detail = all_sources[self._src_sel]
            elif key == 27:
                self._src_focus = False; self._src_sel = -1
            return None

        # Output focus
        if self._out_focus and self._runner.lines:
            if key in (ord('j'), curses.KEY_DOWN, ord('J')):
                self._out_scroll += 10 if key == ord('J') else 1
            elif key in (ord('k'), curses.KEY_UP, ord('K')):
                self._out_scroll = max(0, self._out_scroll - (10 if key == ord('K') else 1))
            elif key in (9,):  # Tab → switch to sources panel
                if all_sources:
                    self._src_focus = True; self._out_focus = False
                    if self._src_sel < 0: self._src_sel = 0
            elif key in (ord('?'), ord('f')) and self._runner.done:
                self._follow_up = True; self._fu_text = ""
            elif key in (ord('/'),):
                self.reset()
            elif key == 27:
                self._out_focus = False
                self.reset()
            return None

        # Typing mode
        if self._typing:
            if key in (10, 13) and self._question.strip():
                self._submit()
            elif key == 27:
                return "EXIT_ASK"
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                self._question = self._question[:-1]
            elif key == ord('u') and not self._question and not self._idx_runner.running:
                self._update_index()   # u with empty input triggers index update
            elif 32 <= key <= 126:
                self._question += chr(key)
            return None

        # Not typing, not focused
        if key == ord('/'):
            self.reset()
        elif key == ord('u') and not self._idx_runner.running:
            self._update_index()
        elif key in (9,):  # Tab from idle → jump to source list
            if all_sources:
                self._src_focus = True
                if self._src_sel < 0: self._src_sel = 0
        elif key in (ord('?'), ord('f')) and self._runner.done:
            self._follow_up = True; self._fu_text = ""
        elif key == 27:
            return "EXIT_ASK"
        return None

    def _update_index(self):
        """Tag + vectorize the current org (or cascade-township-mi as default) inline."""
        slug = self._org_filter or "cascade-township-mi"
        if not _AI_TAG.exists() or not _VECTORIZE.exists():
            return
        script = (f"python3 {_AI_TAG} --org {slug} --since 90 "
                  f"--tasks gov-tag,gov-alert --max 15 && "
                  f"python3 {_VECTORIZE} --org {slug}")
        self._idx_runner = TaskRunner()
        self._idx_runner.start(["bash", "-c", script],
                               label=f"Update index  {slug}")

    def _submit(self):
        q = self._question.strip()
        self._typing         = False
        self._chunks         = []
        self._keyword_chunks = []
        self._gdelt          = []
        self._runner         = TaskRunner()
        self._out_scroll     = 0
        self._out_done       = False
        self._out_focus      = False
        # All search/fetch work runs in the background thread — _submit returns immediately
        self._runner.start_fn(_ask_thread,
            label=f"Ask: {q[:70]}",
            question=q,
            org_filter=self._org_filter,
            seg=self._seg,
            mode_ref=self)   # thread writes chunks/gdelt back here

    def poll(self) -> bool:
        changed = self._runner.poll()
        changed |= self._idx_runner.poll()
        # When a question run completes, snapshot into conversation history
        # (runner.lines is fully populated here since poll() is what drains the queue)
        if (self._runner.done and self._last_user_content
                and (not self._history or self._history[-1].get("role") != "assistant")):
            # Extract AI response: skip status lines (▸ prefix) and completion markers
            answer_lines = [
                ln for ln in self._runner.lines
                if ln.strip() and not ln.startswith("▸") and "✓" not in ln and "✗" not in ln
            ]
            answer = "\n".join(answer_lines).strip()
            if answer:
                self._history.append({"role": "user",      "content": self._last_user_content})
                self._history.append({"role": "assistant",  "content": answer})
            self._last_user_content = ""  # clear so we don't re-append
        return changed

    def set_org_filter(self, org_slug: str):
        self._org_filter = org_slug

    def set_seg(self, seg: Optional[Path]):
        self._seg = seg

    def get_runner(self) -> TaskRunner:
        return self._runner

# ── Mode: PIPELINE ─────────────────────────────────────────────────────────────

class PipelineMode:
    """Per-org pipeline status, multi-select bulk ops, and meeting drill-down."""

    def __init__(self, seg: Optional[Path]):
        self._seg        = seg
        self._orgs       = ScrollList()
        self._data:      list[dict] = []
        self._runner     = TaskRunner()
        self._out_scroll = 0
        self._out_done   = True
        self._search     = ""
        self._searching  = False
        # Multi-select
        self._selected: set[str] = set()          # slugs checked for bulk ops
        # Meeting drill-down
        self._pip_state  = "orgs"                  # "orgs" | "meetings"
        self._mtg_data:  list[dict] = []
        self._mtg_list   = ScrollList()
        self._mtg_sel:   set[int]  = set()         # indices of checked meetings
        self._drill_slug = ""
        # Execution queue for bulk ops
        self._queue: list[tuple[str, str]] = []    # [(slug, op_label), ...]
        self._queue_op   = ""

    def refresh(self):
        self._data = scan_orgs(self._seg)
        self._apply_filter()
        # Refresh meeting list if drilling down
        if self._pip_state == "meetings" and self._drill_slug and self._seg:
            found = list(self._seg.rglob(f"{self._drill_slug}/meetings.json"))
            if found:
                self._mtg_data = load_meetings(found[0])
                self._mtg_list.load(self._mtg_data)

    def _apply_filter(self):
        if self._search:
            q = self._search.lower()
            self._orgs.load([o for o in self._data if q in o["slug"].lower()])
        else:
            self._orgs.load(self._data)

    def draw(self, win, h: int, w: int):
        win.erase()
        split = max(28, min(38, w // 3))

        if self._pip_state == "meetings":
            self._draw_meetings(win, h, w, split)
            return

        # ── Org list view ──────────────────────────────────────────────────────
        n_sel = len(self._selected)
        q_label = ""
        if self._searching or self._search:
            q_label = f" /{self._search}{'█' if self._searching else ''}"

        hdr = f" PIPELINE{q_label}"
        if n_sel:
            hdr += f"  [{n_sel} selected]"
        _put(win, 0, 0, hdr, curses.color_pair(_HDR) | curses.A_BOLD)
        if n_sel and not self._searching:
            _put(win, 0, min(len(hdr)+2, w//2),
                 "n:tag  R:sync  x:extract  A:clear",
                 curses.color_pair(_HDR))

        list_h = h - 2
        for row_i, sel, org in self._orgs.visible(list_h):
            y         = row_i - self._orgs.offset + 1
            attr      = curses.color_pair(_SEL) if sel else 0
            slug      = org["slug"]
            checked   = slug in self._selected
            chk       = "✓" if checked else " "
            total     = org["total"]
            ext       = org["extracted"]
            tag       = org["tagged"]
            stale_idx = org.get("stale_idx", False)
            s_ind = "S" if total > 0 else "·"
            x_ind = "X" if ext   > 0 else "·"
            t_ind = "T" if tag   > 0 else "·"
            v_ind = ("v" if stale_idx else "V") if _VECTOR_DIR.exists() and tag > 0 and not stale_idx else \
                    ("v" if stale_idx else "·")
            status = f"{s_ind}{x_ind}{t_ind}{v_ind}"
            _put(win, y, 0,
                 f" [{chk}]{status} {slug[:split-14]:<{split-14}} {total:>4}",
                 attr)
            if not sel:
                chk_attr = curses.color_pair(_GREEN) if checked else curses.color_pair(_DIM)
                _put(win, y, 2, chk, chk_attr)
                sc = (curses.color_pair(_GREEN) if tag > 0 else
                      curses.color_pair(_GOLD)  if ext > 0 else
                      curses.color_pair(_DIM))
                _put(win, y, 5, status[:3], sc)
                v_sc = (curses.color_pair(_GOLD)  if stale_idx else
                        curses.color_pair(_GREEN) if v_ind == "V" else
                        curses.color_pair(_DIM))
                _put(win, y, 8, v_ind, v_sc)

        # Divider
        for y in range(h):
            _put(win, y, split, "│", curses.color_pair(_DIM))

        # Right: selected org status + output
        rx = split + 1
        rw = w - split - 1
        org = self._orgs.selected()
        if org:
            total     = org["total"]
            ext       = org["extracted"]
            tagged    = org["tagged"]
            alerted   = org["alerted"]
            stale_idx = org.get("stale_idx", False)
            ext_pct   = int(100 * ext    / total) if total else 0
            tag_pct   = int(100 * tagged / total) if total else 0

            _put(win, 0, rx, f" {org['slug']}", curses.color_pair(_HDR) | curses.A_BOLD)
            y = 1
            _put(win, y, rx+1,
                 f"Last scraped: {org['last'] or 'never'}  Level: {org['level']}",
                 curses.color_pair(_DIM)); y += 1
            _hline(win, y, rx + rw, curses.color_pair(_DIM)); y += 1

            def bar(n, tot, bw=16):
                f = int(bw * n / tot) if tot else 0
                return "█" * f + "░" * (bw - f)

            _put(win, y, rx+1, f"Scraped:    {total:>4} records", curses.color_pair(_GREEN)); y += 1
            _put(win, y, rx+1, f"Extracted:  {ext:>4}/{total} ({ext_pct}%)  {bar(ext,total)}", curses.color_pair(_CYAN)); y += 1
            _put(win, y, rx+1, f"AI-tagged:  {tagged:>4}/{total} ({tag_pct}%)  {bar(tagged,total)}", curses.color_pair(_GOLD)); y += 1
            _put(win, y, rx+1, f"Alerted:    {alerted:>4}/{total}  {bar(alerted,total)}", curses.color_pair(_MAG)); y += 1
            if _VECTOR_DIR.exists() and tagged > 0:
                idx_lbl = "⚠ stale — [n] to re-tag+index" if stale_idx else "✓ current"
                idx_col = curses.color_pair(_GOLD) if stale_idx else curses.color_pair(_GREEN)
                _put(win, y, rx+1, f"Index:      {idx_lbl}", idx_col); y += 1
            elif not _VECTOR_DIR.exists():
                _put(win, y, rx+1, "Index:      none — [n] to tag+index", curses.color_pair(_DIM)); y += 1
            _hline(win, y, rx + rw, curses.color_pair(_DIM)); y += 1

            if n_sel:
                _put(win, y, rx+1,
                     f"{n_sel} orgs selected  [n] Tag  [R] Sync  [x] Extract",
                     curses.color_pair(_GOLD) | curses.A_BOLD); y += 1
            else:
                ops = [("[n] Tag + Index",  "AI tag new docs → auto-vectorize when done"),
                       ("[R] Full Sync",     "scrape → extract → tag → vectorize"),
                       ("[s] Scrape only",   "fetch new records from government website"),
                       ("[x] Extract only",  "parse PDFs → text, votes, agenda items"),
                       ("[w] Wide Sweep",    "AI-tag all active MI orgs (background)")]
                for op, desc in ops:
                    if y >= h - 3: break
                    busy = self._runner.running
                    _put(win, y, rx+1, op, curses.color_pair(_GOLD) if not busy else curses.color_pair(_DIM))
                    _put(win, y, rx+len(op)+2, desc, curses.color_pair(_DIM))
                    y += 1
            _hline(win, y, rx + rw, curses.color_pair(_DIM)); y += 1

        # Output panel
        out_y0 = max(h // 2, 14) if org else 2
        if self._runner.lines:
            area  = max(1, h - out_y0 - 2)
            out   = self._runner.lines
            total_lines = len(out)
            max_s = max(0, total_lines - area)
            if self._runner.running:
                self._out_scroll = max_s; self._out_done = False
            else:
                self._out_scroll = min(self._out_scroll, max_s)
            for i, line in enumerate(out[self._out_scroll: self._out_scroll + area]):
                _put(win, out_y0+i, rx+1, line[:rw-2], _ai_attr(line))
            q_hdr = f"  Queue: {len(self._queue)} remaining" if self._queue else ""
            st = ("⠿ Running…" if self._runner.running else
                  "✓ Done" if self._runner.returncode == 0 else "✗ Failed")
            _put(win, h-2, rx+1, f"{st}{q_hdr}  J/K:scroll  Esc:clear",
                 curses.color_pair(_GOLD if self._runner.running else _GREEN))

        # Footer
        if self._searching:
            _put(win, h-1, 0, " [SEARCH] type to filter  Esc:exit",
                 curses.color_pair(_GOLD) | curses.A_BOLD)
        else:
            _put(win, h-1, 0,
                 " j/k:select  Space:check  a:all  A:clear  Enter:meetings  n:tag  R:sync  x:extract  w:wide",
                 curses.color_pair(_DIM))
        win.noutrefresh()

    def _draw_meetings(self, win, h: int, w: int, split: int):
        """Meeting drill-down view."""
        split = max(28, min(42, w // 2))

        # Header
        _put(win, 0, 0,
             f" PIPELINE › {self._drill_slug}",
             curses.color_pair(_HDR) | curses.A_BOLD)
        n_msel = len(self._mtg_sel)
        if n_msel:
            _put(win, 0, min(14 + len(self._drill_slug), w//2),
                 f" [{n_msel} meetings selected]",
                 curses.color_pair(_HDR))

        # Left: meeting list
        list_h = h - 2
        for row_i, sel, m in self._mtg_list.visible(list_h):
            y       = row_i - self._mtg_list.offset + 1
            attr    = curses.color_pair(_SEL) if sel else 0
            checked = row_i in self._mtg_sel
            chk     = "✓" if checked else " "
            has_ext = m.get("has_ext")
            has_ai  = m.get("has_ai")
            t1      = m.get("tier1", 0)
            ind     = "X" if has_ext else ("T" if has_ai else "·")
            ind_attr = (curses.color_pair(_RED)   if t1 else
                        curses.color_pair(_GREEN)  if has_ai else
                        curses.color_pair(_DIM)) if not sel else attr
            title   = (m.get("title") or m.get("atype") or "Meeting")[:split-22]
            _put(win, y, 0,
                 f" [{chk}]{m['date'][:10]}  {title:<{split-22}} {ind}",
                 attr)
            if not sel:
                _put(win, y, 2, chk,
                     curses.color_pair(_GREEN) if checked else curses.color_pair(_DIM))
                _put(win, y, split-2, ind, ind_attr)

        # Divider
        for y in range(h):
            _put(win, y, split, "│", curses.color_pair(_DIM))

        # Right: rich data for selected meeting
        rx = split + 1
        rw = w - split - 1
        m_sel = self._mtg_list.selected()
        ry = 1
        if m_sel:
            _put(win, 0, rx,
                 f" {m_sel['date'][:10]}  {(m_sel.get('title') or '')[:rw-14]}",
                 curses.color_pair(_HDR) | curses.A_BOLD)
            pri    = m_sel.get("priority") or ""
            topics = m_sel.get("topics") or []
            t1c    = m_sel.get("tier1", 0)
            t2c    = m_sel.get("tier2", 0)
            votes  = m_sel.get("votes", 0)
            dolls  = m_sel.get("dollars", 0)

            if pri:
                pa = (curses.color_pair(_RED)   if pri == "high"   else
                      curses.color_pair(_GOLD)  if pri == "medium" else
                      curses.color_pair(_GREEN))
                _put(win, ry, rx+1, f"Priority: {pri.upper()}", pa | curses.A_BOLD); ry += 1
            if topics:
                _put(win, ry, rx+1, f"Topics:  {', '.join(topics[:5])}",
                     curses.color_pair(_CYAN)); ry += 1

            tier_parts = []
            if t1c: tier_parts.append(f"TIER 1: {t1c}")
            if t2c: tier_parts.append(f"TIER 2: {t2c}")
            if votes: tier_parts.append(f"{votes} vote(s)")
            if dolls: tier_parts.append(f"{dolls} $amount(s)")
            if tier_parts:
                tier_attr = (curses.color_pair(_RED)  if t1c else
                             curses.color_pair(_GOLD) if t2c else
                             curses.color_pair(_DIM))
                _put(win, ry, rx+1, "  ".join(tier_parts), tier_attr); ry += 1

            ext    = m_sel.get("_ext") or {}
            alerts = ext.get("ai_alerts_md") or ""
            if alerts and "NO ALERTS" not in alerts.upper():
                alert_lines = [ln.strip() for ln in alerts.split("\n")
                               if ln.strip() and not ln.strip().startswith("#")][:2]
                for aln in alert_lines:
                    if ry >= h - 3: break
                    al_attr = (curses.color_pair(_RED)  | curses.A_BOLD if "TIER 1" in aln else
                               curses.color_pair(_GOLD) | curses.A_BOLD if "TIER 2" in aln else
                               curses.color_pair(_DIM))
                    _put(win, ry, rx+1, aln[:rw-3], al_attr); ry += 1

            agenda = ext.get("agenda_items") or []
            if agenda and ry < h - 4:
                _put(win, ry, rx+1, f"Agenda ({len(agenda)} items):",
                     curses.color_pair(_DIM) | curses.A_BOLD); ry += 1
                for it in agenda[:3]:
                    if ry >= h - 3: break
                    txt = (it.get("item") or it.get("title") or it.get("description") or "")
                    if txt:
                        _put(win, ry, rx+2, f"• {txt[:rw-5]}", 0); ry += 1

        # Output
        if self._runner.lines:
            out_y0 = max(ry + 1, h // 2)
            area   = max(1, h - out_y0 - 2)
            out    = self._runner.lines
            total_lines = len(out)
            max_s  = max(0, total_lines - area)
            if self._runner.running:
                self._out_scroll = max_s
            else:
                self._out_scroll = min(self._out_scroll, max_s)
            for i, line in enumerate(out[self._out_scroll: self._out_scroll + area]):
                _put(win, out_y0+i, rx+1, line[:rw-2], _ai_attr(line))
            q_hdr = f"  Queue: {len(self._queue)} remaining" if self._queue else ""
            st = ("⠿ Running…" if self._runner.running else
                  "✓ Done" if self._runner.returncode == 0 else "✗ Failed")
            _put(win, h-2, rx+1, f"{st}{q_hdr}  J/K:scroll",
                 curses.color_pair(_GOLD if self._runner.running else _GREEN))

        _put(win, h-1, 0,
             " j/k:select  Space:check  a:all  A:clear  n:tag  x:extract  Esc:back",
             curses.color_pair(_DIM))
        win.noutrefresh()

    def handle_key(self, key: int, h: int):
        # ── Meeting drill-down state ───────────────────────────────────────────
        if self._pip_state == "meetings":
            self._handle_meetings_key(key, h)
            return

        # ── Org list state ────────────────────────────────────────────────────
        visible = h - 2

        if key == ord('/'):
            self._searching = True; return
        if self._searching:
            if key in (27, 10, 13): self._searching = False
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                self._search = self._search[:-1]; self._apply_filter()
            elif 32 <= key <= 126:
                self._search += chr(key); self._apply_filter()
            return

        if key in (ord('j'), curses.KEY_DOWN): self._orgs.move(1, visible)
        elif key in (ord('k'), curses.KEY_UP):  self._orgs.move(-1, visible)
        elif key == ord('g'): self._orgs.jump(0, visible)
        elif key == ord('G'): self._orgs.jump(9999, visible)
        elif key == ord('J'): self._out_scroll += 10
        elif key == ord('K'): self._out_scroll = max(0, self._out_scroll - 10)
        elif key == 27 and not self._runner.running:
            self._runner = TaskRunner(); self._out_scroll = 0

        # Space = toggle org checkbox
        elif key == ord(' '):
            org = self._orgs.selected()
            if org:
                slug = org["slug"]
                if slug in self._selected:
                    self._selected.discard(slug)
                else:
                    self._selected.add(slug)
            return

        # a = select all filtered orgs
        elif key == ord('a'):
            for item in self._orgs.items:
                self._selected.add(item["slug"])
            return

        # A = clear all selections
        elif key == ord('A'):
            self._selected.clear()
            return

        # Enter = drill into meeting list for this org
        elif key in (10, 13):
            org = self._orgs.selected()
            if org and self._seg:
                found = list(self._seg.rglob(f"{org['slug']}/meetings.json"))
                if found:
                    self._mtg_data = load_meetings(found[0])
                    self._mtg_list.load(self._mtg_data)
                    self._mtg_sel  = set()
                    self._drill_slug = org["slug"]
                    self._pip_state  = "meetings"
            return

        else:
            # Ops on selected org(s) or current org
            if self._runner.running:
                return
            org  = self._orgs.selected()
            seg  = self._seg
            slugs = list(self._selected) if self._selected else ([org["slug"]] if org else [])
            if not slugs:
                return
            primary = slugs[0]
            level   = org["level"] if org else ""

            if key == ord('n') and _AI_TAG.exists():
                if len(slugs) > 1:
                    # Enqueue all selected orgs
                    self._queue = [(s, f"AI Tag  {s}") for s in slugs[1:]]
                    self._queue_op = "tag"
                self._runner = TaskRunner(); self._out_scroll = 0
                self._runner.start(
                    [_PY, str(_AI_TAG), "--org", primary, "--since", "180",
                     "--tasks", "gov-tag,gov-alert", "--max", "50"],
                    label=f"AI Tag  {primary}")

            elif key == ord('R'):
                # Full sync
                if len(slugs) > 1:
                    self._queue = [(s, f"Full pipeline  {s}") for s in slugs[1:]]
                    self._queue_op = "sync"
                cmds = [f"python3 {_ROOT}/run.py --slug {primary}"]
                if seg:
                    found = list(seg.rglob(f"{primary}/meetings.json"))
                    if found:
                        cmds.append(f"python3 -m opencommunity.extract.pdf_extract "
                                    f"--input {found[0]} --skip-existing --max-pages 40")
                if _AI_TAG.exists():
                    cmds.append(f"python3 {_AI_TAG} --org {primary} --since 180 "
                                f"--tasks gov-tag,gov-alert --max 50")
                if _VECTORIZE.exists():
                    cmds.append(f"python3 {_VECTORIZE} --org {primary}")
                self._runner = TaskRunner(); self._out_scroll = 0
                self._runner.start(["bash", "-c", " && ".join(cmds)],
                                   label=f"Full pipeline  {primary}")

            elif key == ord('x') and seg:
                if len(slugs) > 1:
                    self._queue = [(s, f"Extract PDFs  {s}") for s in slugs[1:]]
                    self._queue_op = "extract"
                found = list(seg.rglob(f"{primary}/meetings.json"))
                if found:
                    self._runner = TaskRunner(); self._out_scroll = 0
                    self._runner.start(
                        [_PY, "-m", "opencommunity.extract.pdf_extract",
                         "--input", str(found[0]), "--skip-existing", "--max-pages", "40"],
                        label=f"Extract PDFs  {primary}")

            elif key == ord('s') and org:
                self._runner = TaskRunner(); self._out_scroll = 0
                self._runner.start(
                    [_PY, str(_ROOT / "run.py"), "--slug", org["slug"]],
                    label=f"Scrape  {org['slug']}")

            elif key == ord('w') and _AI_TAG.exists():
                self._runner = TaskRunner(); self._out_scroll = 0
                self._runner.start(
                    [_PY, str(_AI_TAG), "--state", "mi", "--since", "180",
                     "--tasks", "gov-tag,gov-alert", "--max", "100"],
                    label="Wide MI sweep")

    def _handle_meetings_key(self, key: int, h: int):
        """Key handling in meeting drill-down state."""
        visible = h - 2

        if key == 27:
            self._pip_state = "orgs"
            return

        if key in (ord('j'), curses.KEY_DOWN):
            self._mtg_list.move(1, visible)
        elif key in (ord('k'), curses.KEY_UP):
            self._mtg_list.move(-1, visible)
        elif key == ord('g'): self._mtg_list.jump(0, visible)
        elif key == ord('G'): self._mtg_list.jump(9999, visible)
        elif key == ord('J'): self._out_scroll += 10
        elif key == ord('K'): self._out_scroll = max(0, self._out_scroll - 10)

        # Space = toggle meeting checkbox
        elif key == ord(' '):
            idx = self._mtg_list.pos
            if idx in self._mtg_sel:
                self._mtg_sel.discard(idx)
            else:
                self._mtg_sel.add(idx)

        # a = select all meetings
        elif key == ord('a'):
            self._mtg_sel = set(range(len(self._mtg_data)))

        # A = clear meeting selection
        elif key == ord('A'):
            self._mtg_sel.clear()

        elif not self._runner.running:
            seg = self._seg
            slug = self._drill_slug

            if key == ord('n') and _AI_TAG.exists():
                # Tag selected meetings (or whole org if none selected)
                if self._mtg_sel:
                    urls = [self._mtg_data[i].get("url") for i in sorted(self._mtg_sel)
                            if self._mtg_data[i].get("url")]
                    if urls:
                        # run tag on each URL via ai.sh sequentially
                        cmds = [f"bash {_AI_SH} -t gov-tag '{u}' && "
                                f"bash {_AI_SH} -t gov-alert '{u}'" for u in urls[:10]]
                        self._runner = TaskRunner(); self._out_scroll = 0
                        self._runner.start(
                            ["bash", "-c", " ; ".join(cmds)],
                            label=f"Tag {len(urls)} meetings  {slug}")
                else:
                    self._runner = TaskRunner(); self._out_scroll = 0
                    self._runner.start(
                        [_PY, str(_AI_TAG), "--org", slug, "--since", "180",
                         "--tasks", "gov-tag,gov-alert", "--max", "50"],
                        label=f"AI Tag  {slug}")

            elif key == ord('x') and seg:
                # Extract selected meetings (or whole org)
                if self._mtg_sel:
                    urls = [self._mtg_data[i].get("url") for i in sorted(self._mtg_sel)
                            if self._mtg_data[i].get("url")]
                    found = list(seg.rglob(f"{slug}/meetings.json"))
                    if found and urls:
                        cmds = [f"python3 -m opencommunity.extract.pdf_extract "
                                f"--input {found[0]} --skip-existing --max-pages 40"]
                        self._runner = TaskRunner(); self._out_scroll = 0
                        self._runner.start(
                            [_PY, "-m", "opencommunity.extract.pdf_extract",
                             "--input", str(found[0]), "--skip-existing", "--max-pages", "40"],
                            label=f"Extract {len(urls)} meetings  {slug}")
                else:
                    found = list(seg.rglob(f"{slug}/meetings.json"))
                    if found:
                        self._runner = TaskRunner(); self._out_scroll = 0
                        self._runner.start(
                            [_PY, "-m", "opencommunity.extract.pdf_extract",
                             "--input", str(found[0]), "--skip-existing", "--max-pages", "40"],
                            label=f"Extract PDFs  {slug}")

    def _dequeue_next(self):
        """Start the next queued job if one exists."""
        if not self._queue or self._runner.running:
            return
        slug, label = self._queue.pop(0)
        seg = self._seg
        if self._queue_op == "tag" and _AI_TAG.exists():
            self._runner = TaskRunner(); self._out_scroll = 0
            self._runner.start(
                [_PY, str(_AI_TAG), "--org", slug, "--since", "180",
                 "--tasks", "gov-tag,gov-alert", "--max", "50"],
                label=label)
        elif self._queue_op == "extract" and seg:
            found = list(seg.rglob(f"{slug}/meetings.json"))
            if found:
                self._runner = TaskRunner(); self._out_scroll = 0
                self._runner.start(
                    [_PY, "-m", "opencommunity.extract.pdf_extract",
                     "--input", str(found[0]), "--skip-existing", "--max-pages", "40"],
                    label=label)
        elif self._queue_op == "sync":
            cmds = [f"python3 {_ROOT}/run.py --slug {slug}"]
            if seg:
                found = list(seg.rglob(f"{slug}/meetings.json"))
                if found:
                    cmds.append(f"python3 -m opencommunity.extract.pdf_extract "
                                f"--input {found[0]} --skip-existing --max-pages 40")
            if _AI_TAG.exists():
                cmds.append(f"python3 {_AI_TAG} --org {slug} --since 180 "
                            f"--tasks gov-tag,gov-alert --max 50")
            if _VECTORIZE.exists():
                cmds.append(f"python3 {_VECTORIZE} --org {slug}")
            self._runner = TaskRunner(); self._out_scroll = 0
            self._runner.start(["bash", "-c", " && ".join(cmds)], label=label)

    def poll(self) -> bool:
        changed = self._runner.poll()
        if changed and self._runner.done:
            # Recover label from lines[0] (format: "▸  LABEL")
            first = self._runner.lines[0] if self._runner.lines else ""
            label = first[3:].strip() if first.startswith("▸") else first
            # After AI Tag completes, auto-vectorize so index stays current
            if label.startswith("AI Tag") and _VECTORIZE.exists():
                parts = label.split()
                slug  = parts[-1] if len(parts) > 2 else ""
                if slug:
                    self._runner = TaskRunner()
                    self._runner.start([_PY, str(_VECTORIZE), "--org", slug],
                                       label=f"Auto-index  {slug}")
                    return True
            # Drain queue after any op finishes
            if self._queue:
                self._dequeue_next()
                return True
            self.refresh()  # update status bars after ops
        return changed

# ── Mode: REPORTS ──────────────────────────────────────────────────────────────

class ReportsMode:
    _MENU = [
        ("t", "Transparency scorecard",  "tools.report_transparency"),
        ("a", "Anomaly detection",        "tools.report_anomaly"),
        ("v", "Vote tracker",             "tools.report_votes"),
        ("m", "Money report",             "tools.report_money"),
        ("c", "Calendar",                 "tools.report_calendar"),
        ("f", "FOIA letters",             "tools.foia"),
        ("o", "Coverage overview",        "tools.report_coverage"),
    ]

    def __init__(self, seg: Optional[Path]):
        self._seg     = seg
        self._sel     = 0
        self._runner  = TaskRunner()
        self._out_scroll = 0

    def refresh(self): pass

    def draw(self, win, h: int, w: int):
        win.erase()
        split = min(42, w // 2)
        _put(win, 0, 0, " REPORTS", curses.color_pair(_HDR) | curses.A_BOLD)
        for i, (k, name, _) in enumerate(self._MENU):
            y    = i * 2 + 2
            if y + 1 >= h - 2: break
            attr = curses.color_pair(_SEL) if i == self._sel else 0
            _put(win, y, 0, f"  [{k}] {name}", attr or curses.A_BOLD)
        for y in range(h):
            _put(win, y, split, "│", curses.color_pair(_DIM))
        rx = split + 1
        rw = w - split - 1
        _put(win, 0, rx, " Output", curses.color_pair(_HDR) | curses.A_BOLD)
        if not self._seg:
            _put(win, 2, rx+2, "No data dir. Launch with --segment-dir output/mi", curses.color_pair(_GOLD))
        else:
            area  = h - 4
            out   = self._runner.lines
            max_s = max(0, len(out) - area)
            if self._runner.running: self._out_scroll = max_s
            else: self._out_scroll = min(self._out_scroll, max_s)
            for i, line in enumerate(out[self._out_scroll: self._out_scroll + area]):
                _put(win, 2+i, rx+1, line[:rw-2], _ai_attr(line))
        _put(win, h-1, 0, " j/k:select  Enter or key:run  J/K:scroll  Esc:clear", curses.color_pair(_DIM))
        win.noutrefresh()

    def handle_key(self, key: int, h: int):
        n = len(self._MENU)
        if key in (ord('j'), curses.KEY_DOWN): self._sel = (self._sel + 1) % n
        elif key in (ord('k'), curses.KEY_UP): self._sel = (self._sel - 1) % n
        elif key == ord('J'): self._out_scroll += 3
        elif key == ord('K'): self._out_scroll = max(0, self._out_scroll - 3)
        elif key == 27:
            self._runner = TaskRunner(); self._out_scroll = 0; return
        if self._runner.running or not self._seg: return
        for i, (k, name, module) in enumerate(self._MENU):
            if key == ord(k) or (key in (10, 13) and i == self._sel):
                self._sel = i
                self._runner = TaskRunner(); self._out_scroll = 0
                self._runner.start([_PY, "-m", module, "--segment-dir", str(self._seg), "--format", "text"],
                                   label=name)
                return

    def poll(self) -> bool:
        return self._runner.poll()

# ── App ───────────────────────────────────────────────────────────────────────

class App:
    def __init__(self, seg: Optional[Path]):
        self._seg      = seg
        self._mode     = "/"           # /=ask (default) d=digest b=browse p=pipeline r=reports
        self._digest   = DigestMode()
        self._browse   = BrowseMode(seg)
        self._ask      = AskMode()
        self._pipeline = PipelineMode(seg)
        self._reports  = ReportsMode(seg)
        self._digest.set_segment(seg)
        self._ask.set_seg(seg)         # needed for keyword fallback search
        self._prev_mode = "b"          # mode to return to when pressing Esc in ASK

        # Fullscreen output reader
        self._fullscreen  = False
        self._fs_scroll   = 0

        # Status bar state
        self._ai_backend  = None
        self._ai_model    = ""
        self._vec_count   = 0
        self._status_ts   = 0.0

    @property
    def _cur_mode(self):
        return {"d": self._digest, "b": self._browse,
                "/": self._ask,    "p": self._pipeline,
                "5": self._reports, "r": self._reports}.get(self._mode, self._ask)

    def _cur_runner(self) -> Optional[TaskRunner]:
        return getattr(self._cur_mode, "get_runner",
                       lambda: getattr(self._cur_mode, "_runner", None))()

    def _refresh_status(self):
        if time.time() - self._status_ts < 30:
            return
        def _bg():
            self._ai_backend, self._ai_model = _probe_ai()
            self._vec_count = qdrant_count()
            self._status_ts = time.time()
        threading.Thread(target=_bg, daemon=True).start()

    def run(self, stdscr):
        _init_colors()
        curses.curs_set(0)
        stdscr.nodelay(True)
        stdscr.timeout(120)

        self._digest.refresh()
        self._browse.refresh()
        self._pipeline.refresh()

        self._refresh_status()

        while True:
            h, w = stdscr.getmaxyx()
            self._refresh_status()

            if self._fullscreen:
                stdscr.erase()
                self._draw_fullscreen(stdscr, h, w)
                runner = self._cur_runner()
                if runner and runner.running:
                    area = max(1, h - 2)
                    self._fs_scroll = max(0, len(runner.lines) - area)
                curses.doupdate()
            else:
                self._draw(stdscr, h, w)
                curses.doupdate()

            if self._cur_mode.poll():
                continue

            key = stdscr.getch()
            if key == -1:
                continue

            # Fullscreen keys
            if self._fullscreen:
                area  = max(1, h - 2)
                runner = self._cur_runner()
                total  = len(runner.lines) if runner else 0
                max_s  = max(0, total - area)
                if key in (ord(' '), 27, ord('q')):
                    self._fullscreen = False
                elif key in (ord('j'), curses.KEY_DOWN): self._fs_scroll = min(self._fs_scroll + 1, max_s)
                elif key in (ord('k'), curses.KEY_UP):   self._fs_scroll = max(0, self._fs_scroll - 1)
                elif key == curses.KEY_NPAGE: self._fs_scroll = min(self._fs_scroll + area, max_s)
                elif key == curses.KEY_PPAGE: self._fs_scroll = max(0, self._fs_scroll - area)
                elif key == ord('g'): self._fs_scroll = 0
                elif key == ord('G'): self._fs_scroll = max_s
                continue

            # Check for text-input modes (Space/q/r bypass)
            in_text = (getattr(self._cur_mode, '_searching', False) or
                       getattr(self._cur_mode, '_typing', False) or
                       getattr(self._cur_mode, '_follow_up', False) or
                       getattr(self._cur_mode, '_fu_text', None) is not None and
                       getattr(self._cur_mode, '_follow_up', False))

            # Space → fullscreen (unless in text input, PIPELINE checkboxes, or demo mode)
            pip_wants_space = (self._mode == "p" and
                               getattr(self._cur_mode, '_pip_state', None) in ("orgs", "meetings"))
            if key == ord(' ') and not in_text and not pip_wants_space \
                    and not os.environ.get("OC_DEMO_MODE"):
                runner = self._cur_runner()
                if runner and (runner.running or runner.done):
                    self._fullscreen = True; self._fs_scroll = 0
                continue

            if key == ord('q') and not in_text:
                break

            if key == ord('r') and not in_text:
                self._digest.refresh()
                self._browse.refresh()
                self._pipeline.refresh()
                self._status_ts = 0
                continue

            # Mode switch keys (only when not in text input)
            if not in_text:
                if key == ord('b') and self._mode != "b":
                    self._mode = "b"; continue
                if key == ord('p') and self._mode != "p":
                    self._mode = "p"; continue
                # d = digest (secondary, accessible via key but not shown as a tab)
                if key == ord('d') and self._mode != "d":
                    self._mode = "d"; continue
                # r / 5 = reports (secondary)
                if key in (ord('r'), ord('5')) and self._mode not in ("r","5"):
                    self._mode = "5"; continue
                if key == ord('/') and self._mode != "/":
                    self._prev_mode = self._mode if self._mode != "/" else "b"
                    self._ask.reset()
                    self._mode = "/"; continue

            # Delegate to current mode
            result = None
            if hasattr(self._cur_mode, 'handle_key'):
                result = self._cur_mode.handle_key(key, h - 3)

            # Handle signals from mode handlers
            if result == "EXIT_ASK":
                self._mode = self._prev_mode
            elif result == "READER":
                m = self._browse.get_selected_meeting()
                if m:
                    self._fullscreen = True
                    # Build reader inline and put it in a temporary runner
                    tmp = TaskRunner()
                    tmp.lines = [text for text, _ in build_reader_lines(m, w)]
                    tmp.done  = True; tmp.returncode = 0
                    self._browse._runner = tmp
                    self._browse._out_scroll = 0
                    self._fs_scroll = 0

    def _draw(self, stdscr, h: int, w: int):
        stdscr.erase()

        # Tab bar — OpenCommunity wordmark + mode tabs + AI status
        wordmark = " OpenCommunity "
        _put(stdscr, 0, 0, wordmark, curses.color_pair(_CYAN) | curses.A_BOLD)
        x = len(wordmark)

        tabs = [("/", "ASK"), ("b", "BROWSE"), ("p", "PIPELINE")]
        for key, label in tabs:
            active = self._mode == key or (key == "/" and self._mode not in ("b","p","d","r","5"))
            txt  = f" {label} "
            attr = (curses.color_pair(_SEL) | curses.A_BOLD) if active else curses.color_pair(_DIM)
            _put(stdscr, 0, x, txt, attr)
            x += len(txt)

        # Right side: AI backend + vector count
        ai_dot  = "●" if self._ai_backend else "○"
        ai_name = self._ai_backend or "offline"
        vec_s   = f"  {self._vec_count}v" if self._vec_count else ""
        status_str = f" {ai_dot} {ai_name}{vec_s} "
        ai_attr = curses.color_pair(_GREEN if self._ai_backend else _GOLD)
        _put(stdscr, 0, max(x+2, w - len(status_str) - 1), status_str, ai_attr)

        # Content
        if h > 3 and w > 10:
            try:
                content = stdscr.derwin(h - 2, w, 1, 0)
                self._cur_mode.draw(content, h - 2, w)
            except curses.error:
                pass

        stdscr.noutrefresh()

    def _draw_fullscreen(self, stdscr, h: int, w: int):
        runner = self._cur_runner()
        if not runner:
            return
        out   = runner.lines
        total = len(out)
        area  = max(1, h - 2)
        max_s = max(0, total - area)
        self._fs_scroll = max(0, min(self._fs_scroll, max_s))

        status = "⠿ Running…" if runner.running else ("✓ Done" if runner.returncode == 0 else f"✗ Exit {runner.returncode}")
        hdr    = f" FULL OUTPUT  {status}  —  j/k:scroll  PgUp/PgDn  g/G  Space/Esc:close "
        _put(stdscr, 0, 0, hdr.ljust(w)[:w], curses.color_pair(_HDR) | curses.A_BOLD)

        y = 1
        for line in out[self._fs_scroll: self._fs_scroll + area]:
            if y >= h - 1: break
            if len(line) >= w - 1:
                for wl in textwrap.wrap(line, w - 2) or [line]:
                    if y >= h - 1: break
                    _put(stdscr, y, 1, wl, _ai_attr(line)); y += 1
            else:
                _put(stdscr, y, 1, line, _ai_attr(line)); y += 1

        pct = int(100 * self._fs_scroll / max_s) if max_s else 100
        bar = f"  {self._fs_scroll+1}–{min(self._fs_scroll+area,total)}/{total}  {pct}%  "
        _put(stdscr, h-1, 0, bar.ljust(w)[:w], curses.color_pair(_DIM))
        stdscr.noutrefresh()

# ── Bootstrap ─────────────────────────────────────────────────────────────────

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


def _headless_ask(question: str, org_filter: str = "", seg: Optional[Path] = None):
    """Non-interactive mode: answer one question and print to stdout."""
    import sys
    seg = seg or _seg_dir()
    print(f"OpenCommunity · civic intelligence\nSearching: {question}\n", flush=True)

    chunks: list[dict] = []
    if qdrant_available():
        try:
            chunks = qdrant_search(question, org_slug=org_filter, limit=6)
        except Exception:
            pass

    keyword_chunks: list[dict] = []
    if seg:
        try:
            kw = keyword_search(question, seg, org_slug=org_filter, limit=4)
            existing_keys = {(c.get("org_slug"), c.get("date")) for c in chunks}
            keyword_chunks = [k for k in kw if (k.get("org_slug"), k.get("date")) not in existing_keys]
        except Exception:
            pass

    all_chunks = chunks + keyword_chunks
    if all_chunks:
        print(f"Sources ({len(all_chunks)}):")
        for c in all_chunks[:5]:
            label = "kw" if c.get("chunk_type") == "keyword" else f"{c.get('score', 0):.2f}"
            print(f"  [{label}] {c.get('date', '')}  {c.get('title', '')}")
        print()

    enriched_chunks = []
    for c in all_chunks:
        if c.get("chunk_type") != "keyword":
            c = _enrich_chunk_from_meetings(c, seg)
        enriched_chunks.append(c)

    ctx_parts = []
    for c in enriched_chunks[:6]:
        text_excerpt = c.get("text", "")[:1800]
        if not text_excerpt.strip():
            text_excerpt = c.get("title", "(no content)")
        ctx_parts.append(
            f"[{c.get('org_slug','')} · {c.get('date','')}]\n"
            f"Source: {c.get('title','')}\n{text_excerpt}"
        )
    ctx_text = "\n\n---\n\n".join(ctx_parts) if ctx_parts else "(no indexed documents found)"

    # Detect backend
    model, backend, api_base = None, None, None
    for name, base, tags_path, model_pick in [
        ("ollama",   OLLAMA_URL,   "/api/tags",  lambda d: ((d.get("models") or [{}])[0].get("name", "gemma3:4b"))),
        ("lmstudio", LMSTUDIO_URL, "/v1/models", lambda d: ((d.get("data")   or [{}])[0].get("id",   ""))),
    ]:
        try:
            with urllib.request.urlopen(base + tags_path, timeout=3) as r:
                model = model_pick(json.loads(r.read()))
            backend, api_base = name, base
            break
        except Exception:
            continue

    if not backend:
        print("✗  No AI backend reachable (Ollama or LMStudio)", file=sys.stderr)
        sys.exit(1)

    print(f"AI: {model} ({backend})\n")
    messages = [
        {"role": "system", "content": _CIVIC_SYSTEM},
        {"role": "user", "content": f"GOVERNMENT RECORDS:\n{ctx_text}\n\nQUESTION: {question}"},
    ]
    url = (api_base + "/api/chat") if backend == "ollama" else (api_base + "/v1/chat/completions")
    opts: dict = {"options": {"num_predict": 4000}} if backend == "ollama" else {"max_tokens": 4000}
    payload = json.dumps({"model": model, "messages": messages, "stream": True, **opts}).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    buf = ""
    with urllib.request.urlopen(req, timeout=180) as resp:
        for raw in resp:
            raw_str = raw.decode("utf-8", errors="replace").strip()
            if raw_str.startswith("data: "): raw_str = raw_str[6:]
            if not raw_str or raw_str == "[DONE]": continue
            try:
                chunk = json.loads(raw_str)
            except Exception:
                continue
            if backend == "ollama":
                token = (chunk.get("message") or {}).get("content", "")
                done  = chunk.get("done", False)
            else:
                choice = (chunk.get("choices") or [{}])[0]
                token  = (choice.get("delta") or {}).get("content", "")
                done   = choice.get("finish_reason") == "stop"
            buf += token
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                print(line)
            if done:
                if buf.strip(): print(buf)
                break
    print()


def main():
    ap = argparse.ArgumentParser(description="OpenCommunity civic intelligence terminal")
    ap.add_argument("--segment-dir", dest="segment_dir", help="meetings.json output directory")
    ap.add_argument("--db",          help="DuckDB file path (for Records search)")
    ap.add_argument("--org",         help="Open BROWSE focused on this org slug")
    ap.add_argument("--rebuild",     action="store_true", help="Force rebuild DuckDB")
    ap.add_argument("--ask",         help="Ask a question and print the answer (non-interactive)")
    ap.add_argument("--demo",        action="store_true",
                    help="Demo mode: scripted responses at typing speed (no AI backend needed)")
    args = ap.parse_args()

    if args.demo:
        os.environ["OC_DEMO_MODE"] = "1"

    seg    = Path(args.segment_dir) if args.segment_dir else _seg_dir()
    db_path = Path(args.db) if args.db else _find_db(seg)

    if db_path and db_path.exists() and not args.rebuild:
        try:
            mdb_open(db_path)
        except Exception:
            pass
    elif seg and seg.exists():
        if not db_path:
            db_path = seg.parent / "opencommunity.duckdb"
        print(f"Building {db_path.name} from {seg} …", end=" ", flush=True)
        if _build_db(seg, db_path):
            print("done")
            try: mdb_open(db_path)
            except Exception: pass
        else:
            print("\nNo records found. Scrape first: python run.py --slug cascade-township-mi")

    if args.ask:
        _headless_ask(args.ask, org_filter=args.org or "", seg=seg)
        return

    app = App(seg)

    if args.org:
        app._mode = "b"

    try:
        curses.wrapper(app.run)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
