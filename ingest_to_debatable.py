#!/usr/bin/env python3
"""
ingest_to_debatable.py — push OpenCommunity scraped records to Debatable.

Reads output/{state}/{level}/{org_slug}/meetings.json files and POSTs
structured meeting items to the Debatable opencommunity_ingest endpoint.
Runs after run.py in the pipeline — keeps Debatable's topic index and
app_notifications in sync with what scrapers are finding.

Usage:
    # All bodies scraped in output/mi/ in the last 7 days
    python3 ingest_to_debatable.py

    # One body only
    python3 ingest_to_debatable.py --slug cascade-township-mi

    # Custom lookback window
    python3 ingest_to_debatable.py --since-days 30

    # Dry run — print what would be posted, don't POST
    python3 ingest_to_debatable.py --dry-run

    # Custom state output dir
    python3 ingest_to_debatable.py --segment-dir output/oh

Env vars required:
    DEBATABLE_BASE_URL   e.g. http://localhost:5001 or https://mercature.net/trent_debatable
    DEBATABLE_OC_TOKEN   shared server Bearer token (matches DEBATABLE_OC_TOKEN on server)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent
log = logging.getLogger("ingest_to_debatable")

# ── Pipeline run logger ───────────────────────────────────────────────────────

def _log_pipeline_run(
    job: str,
    items_in: int,
    items_ok: int,
    items_failed: int,
    topics_touched: int,
    notifs_created: int,
    error_msg: Optional[str] = None,
) -> None:
    """Write a pipeline_run_log row to dev_dbt. Silent on failure."""
    status = "error" if items_failed == items_in and items_in > 0 else \
             "partial" if items_failed > 0 else "success"
    if error_msg and items_ok == 0:
        status = "error"
    try:
        import pymysql
        db = pymysql.connect(
            host=os.environ.get("DB_HOST", "localhost"),
            user=os.environ.get("DB_USER", "trent"),
            password=os.environ.get("DB_PASS", "linux2dat"),
            database=os.environ.get("DB_NAME", "dev_dbt"),
            charset="utf8mb4",
            autocommit=True,
            connect_timeout=5,
        )
        with db.cursor() as cur:
            cur.execute(
                """INSERT INTO pipeline_run_log
                     (prl_job, prl_status, prl_started_at, prl_finished_at,
                      prl_duration_sec, prl_items_in, prl_items_ok, prl_items_failed,
                      prl_topics_touched, prl_notifs_created, prl_error_msg)
                   VALUES (%s, %s, NOW(), NOW(), 0, %s, %s, %s, %s, %s, %s)""",
                (job, status, items_in, items_ok, items_failed,
                 topics_touched, notifs_created,
                 (error_msg or "")[:500] if error_msg else None)
            )
        db.close()
    except Exception as exc:
        log.debug("pipeline_run_log write failed (non-fatal): %s", exc)

DEFAULT_SEGMENT_DIR = ROOT / "output" / "mi"
DEFAULT_SINCE_DAYS  = 7
BATCH_SIZE = 50  # max items per POST

# ── Alert scoring ─────────────────────────────────────────────────────────────
# Tags that indicate civic significance and should fire Debatable notifications
_HIGH_PRIORITY_TAGS  = {"data-center", "moratorium", "environment", "pfas",
                         "housing-mandate", "hospital", "public-safety"}
_MED_PRIORITY_TAGS   = {"zoning", "development", "budget", "water",
                         "broadband", "energy", "tax-abatement", "stormwater"}
_BODY_PRIORITY_TAGS  = {"township-board", "city-council", "county-board",
                         "planning-commission", "zba"}
_PUBLIC_HEARING_TAGS = {"public-hearing"}


def _alert_score(tags: list[str], title: str = "") -> int:
    tag_set = set(tags)
    score = 0
    if tag_set & _HIGH_PRIORITY_TAGS:
        score += 4
    if tag_set & _MED_PRIORITY_TAGS:
        score += 2
    if tag_set & _BODY_PRIORITY_TAGS:
        score += 1
    if tag_set & _PUBLIC_HEARING_TAGS:
        score += 1
    # Boost if minutes (actual decision record vs just agenda)
    if "minutes" in tag_set:
        score += 1
    return min(score, 10)


# ── File discovery ────────────────────────────────────────────────────────────

def find_meeting_files(segment_dir: Path, slug_filter: Optional[str]) -> list[Path]:
    """Return all meetings.json paths under segment_dir."""
    if slug_filter:
        # Walk all levels looking for the slug
        matches = list(segment_dir.rglob(f"{slug_filter}/meetings.json"))
        if not matches:
            log.error("No meetings.json found for slug: %s under %s", slug_filter, segment_dir)
        return matches
    return list(segment_dir.rglob("meetings.json"))


def _cutoff_dt(since_days: int) -> datetime:
    return datetime.now(tz=timezone.utc) - timedelta(days=since_days)


def load_recent_records(path: Path, cutoff: datetime) -> list[dict]:
    """Load records from meetings.json newer than cutoff."""
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("Cannot read %s: %s", path, exc)
        return []

    recent = []
    for r in records:
        # meeting_date or scraped_at
        date_str = r.get("meeting_date") or r.get("scraped_at", "")
        if not date_str:
            continue
        try:
            # meetings.json uses date strings — compare as date
            record_date = datetime.fromisoformat(str(date_str).replace("Z", "+00:00"))
            if record_date.tzinfo is None:
                record_date = record_date.replace(tzinfo=timezone.utc)
            if record_date >= cutoff:
                recent.append(r)
        except (ValueError, TypeError):
            continue

    return recent


# ── Record → ingest item ──────────────────────────────────────────────────────

def _to_ingest_item(record: dict) -> dict:
    tags = record.get("tags") or []
    return {
        "org_slug":     record.get("org_slug", ""),
        "body_name":    record.get("body_name", ""),
        "meeting_date": str(record.get("meeting_date", "")) if record.get("meeting_date") else "",
        "title":        record.get("title", ""),
        "tags":         tags,
        "alert_score":  _alert_score(tags, record.get("title", "")),
        "url":          record.get("url", ""),
    }


# ── HTTP POST ─────────────────────────────────────────────────────────────────

def _post_batch(base_url: str, oc_token: str, items: list[dict]) -> dict:
    url = base_url.rstrip("/") + "/publicapi/intelligence/opencommunity_ingest"
    payload = json.dumps({"items": items}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type":  "application/json",
            "Authorization": f"Bearer {oc_token}",
            "Accept":        "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        log.error("HTTP %s posting batch: %s", exc.code, body[:300])
        return {"success": False, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        log.error("POST failed: %s", exc)
        return {"success": False, "error": str(exc)}


# ── Main ──────────────────────────────────────────────────────────────────────

def run(
    segment_dir: Path,
    slug_filter: Optional[str],
    since_days: int,
    dry_run: bool,
    base_url: str,
    oc_token: str,
    job_name: Optional[str] = None,
) -> None:
    cutoff = _cutoff_dt(since_days)
    log.info("Looking back %d days (since %s)", since_days, cutoff.date())

    paths = find_meeting_files(segment_dir, slug_filter)
    if not paths:
        log.info("No meetings.json files found. Run run.py first.")
        return

    total_items = 0
    total_touched = 0
    total_notifs = 0
    errors = 0

    for path in sorted(paths):
        records = load_recent_records(path, cutoff)
        if not records:
            log.debug("No recent records in %s", path.relative_to(ROOT))
            continue

        items = [_to_ingest_item(r) for r in records]
        log.info("%-50s %d item(s) to ingest", str(path.relative_to(ROOT)), len(items))
        total_items += len(items)

        if dry_run:
            for item in items[:3]:
                log.info("  [DRY RUN] %s  score=%d  tags=%s",
                         item["title"][:60], item["alert_score"], item["tags"])
            if len(items) > 3:
                log.info("  ... and %d more", len(items) - 3)
            continue

        # POST in batches
        for i in range(0, len(items), BATCH_SIZE):
            batch = items[i:i + BATCH_SIZE]
            result = _post_batch(base_url, oc_token, batch)
            if result.get("success"):
                touched = result.get("topics_touched", 0)
                notifs  = result.get("notifications_created", 0)
                total_touched += touched
                total_notifs  += notifs
                log.info("  batch %d–%d: %d topic(s) touched, %d notification(s)",
                         i + 1, i + len(batch), touched, notifs)
            else:
                log.warning("  batch %d–%d FAILED: %s",
                            i + 1, i + len(batch), result.get("error", "unknown"))
                errors += 1

    if dry_run:
        print(f"\n[DRY RUN] Would have posted {total_items} item(s) from {len(paths)} file(s).")
        return

    print(
        f"\nDone. {total_items} item(s) posted, "
        f"{total_touched} Debatable topic(s) touched, "
        f"{total_notifs} notification(s) created, "
        f"{errors} batch error(s)."
    )

    if job_name:
        _log_pipeline_run(
            job=job_name,
            items_in=total_items,
            items_ok=total_items - errors,
            items_failed=errors,
            topics_touched=total_touched,
            notifs_created=total_notifs,
            error_msg=f"{errors} batch error(s)" if errors else None,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Push OpenCommunity scraped records to Debatable",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--segment-dir", default=str(DEFAULT_SEGMENT_DIR),
                        help="Directory containing scraped output (default: output/mi)")
    parser.add_argument("--slug", default=None,
                        help="Only ingest this org_slug")
    parser.add_argument("--since-days", type=int, default=DEFAULT_SINCE_DAYS,
                        help=f"Only ingest records newer than N days (default: {DEFAULT_SINCE_DAYS})")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would be posted without making requests")
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument("--job-name", default=None,
                        help="Job name for pipeline_run_log (auto-derived if omitted)")
    args = parser.parse_args()

    logging.basicConfig(
        format="%(levelname)s %(message)s",
        level=logging.DEBUG if args.verbose else logging.INFO,
    )

    base_url = os.environ.get("DEBATABLE_BASE_URL", "").rstrip("/")
    oc_token = os.environ.get("DEBATABLE_OC_TOKEN", "")

    if not base_url:
        log.error("DEBATABLE_BASE_URL is not set")
        sys.exit(1)
    if not oc_token and not args.dry_run:
        log.error("DEBATABLE_OC_TOKEN is not set")
        sys.exit(1)

    job_name = args.job_name or (
        f"oc-ingest-{args.slug}" if args.slug else "oc-ingest-full"
    )
    run(
        segment_dir=Path(args.segment_dir),
        slug_filter=args.slug,
        since_days=args.since_days,
        dry_run=args.dry_run,
        base_url=base_url,
        oc_token=oc_token,
        job_name=job_name,
    )


if __name__ == "__main__":
    main()
