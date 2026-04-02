"""
tools/export.py
---------------
Export OpenCommunity meeting records to DuckDB and/or Parquet for analysis.

Reads the normalized meetings.json files produced by run.py (and optionally
enriched by pdf_extract.py) and writes them to a queryable format.

Outputs
-------
  --format duckdb   → single .duckdb file with a `meetings` table
  --format parquet  → single .parquet file (columnar, works with Pandas, Polars, etc.)
  --format both     → writes both (default)

Schema
------
  org_slug        VARCHAR   e.g. "ada-township-mi"
  body_name       VARCHAR   e.g. "Ada Township Planning Commission"
  place           VARCHAR   e.g. "Ada Township"
  state           VARCHAR   "mi"
  level           VARCHAR   county | city | township | school
  asset_type      VARCHAR   agenda | minutes | packet | notice | document
  meeting_date    DATE      ISO date or NULL
  title           VARCHAR
  url             VARCHAR   direct link to PDF or portal page
  source_url      VARCHAR   origin listing page
  scraped_at      TIMESTAMP
  tags            VARCHAR[] list of normalized tags
  page_count      INTEGER   NULL if not extracted
  virtual_url     VARCHAR   Zoom/Teams/WebEx join URL extracted from PDF text (NULL if none found)
  cases           JSON      list of planning/zoning case objects (NULL if not extracted)
  vote_records    JSON      list of vote objects (NULL if not extracted)
  public_comments JSON      list of public comment objects (NULL if not extracted)
  attendees       JSON      list of attendee objects (NULL if not extracted)
  agenda_items    JSON      list of agenda item objects (NULL if not extracted)

Usage
-----
  # Full export
  python -m tools.export --segment-dir output/mi --output output/opencommunity.duckdb

  # Parquet only
  python -m tools.export --segment-dir output/mi --output output/opencommunity.parquet --format parquet

  # Both formats
  python -m tools.export --segment-dir output/mi --output output/opencommunity --format both

  # Filter to planning/DC records only
  python -m tools.export --segment-dir output/mi --output output/planning.duckdb --tags planning-commission zba data-center moratorium

  # Quick analysis after export
  duckdb output/opencommunity.duckdb "SELECT body_name, COUNT(*) FROM meetings GROUP BY 1 ORDER BY 2 DESC"
  duckdb output/opencommunity.duckdb "SELECT * FROM meetings WHERE list_contains(tags, 'data-center')"

Dependencies
------------
  pip install duckdb pyarrow
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)


def _load_records(segment_dir: Path, tag_filter: Optional[list[str]] = None) -> list[dict]:
    """Load all meetings.json records under segment_dir."""
    records = []
    for meetings_file in sorted(segment_dir.rglob("meetings.json")):
        # infer level from path: segment_dir/level/slug/meetings.json
        parts = meetings_file.parts
        try:
            level = parts[-3]  # e.g. "township"
        except IndexError:
            level = None
        try:
            file_records = json.loads(meetings_file.read_text())
        except Exception as exc:
            log.warning("Failed to load %s: %s", meetings_file, exc)
            continue
        for r in file_records:
            if level and not r.get("level"):
                r = dict(r, level=level)
            records.append(r)
    if tag_filter:
        tag_set = set(tag_filter)
        records = [r for r in records if set(r.get("tags", [])) & tag_set]
    log.info("Loaded %d records from %s", len(records), segment_dir)
    return records


def _to_rows(records: list[dict]) -> list[dict]:
    """Normalize records into flat export rows."""
    rows = []
    for r in records:
        extracted = r.get("extracted") or {}
        meeting_date = r.get("meeting_date")
        # Parse date string to date object for proper typing
        if isinstance(meeting_date, str) and meeting_date:
            try:
                meeting_date = date.fromisoformat(meeting_date[:10])
            except ValueError:
                meeting_date = None

        scraped_at = r.get("scraped_at")
        if isinstance(scraped_at, str) and scraped_at:
            try:
                scraped_at = datetime.fromisoformat(scraped_at.replace("Z", "+00:00"))
            except ValueError:
                scraped_at = None

        rows.append({
            "org_slug":        r.get("org_slug"),
            "body_name":       r.get("body_name"),
            "place":           r.get("place"),
            "state":           r.get("state", "mi"),
            "level":           r.get("level"),
            "asset_type":      r.get("asset_type"),
            "meeting_date":    meeting_date,
            "title":           r.get("title"),
            "url":             r.get("url"),
            "source_url":      r.get("source_url"),
            "scraped_at":      scraped_at,
            "tags":            r.get("tags", []),
            "page_count":      extracted.get("page_count"),
            "virtual_url":     extracted.get("virtual_url"),
            "cases":           json.dumps(extracted.get("cases")) if extracted.get("cases") else None,
            "vote_records":    json.dumps(extracted.get("vote_records")) if extracted.get("vote_records") else None,
            "public_comments": json.dumps(extracted.get("public_comments")) if extracted.get("public_comments") else None,
            "attendees":       json.dumps(extracted.get("attendees")) if extracted.get("attendees") else None,
            "agenda_items":    json.dumps(extracted.get("agenda_items")) if extracted.get("agenda_items") else None,
        })
    return rows


def export_duckdb(rows: list[dict], output_path: Path) -> None:
    """Write rows to a DuckDB database file."""
    try:
        import duckdb
    except ImportError:
        log.error("duckdb not installed. Run: pip install duckdb")
        raise

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    con = duckdb.connect(str(output_path))
    try:
        con.execute("""
            CREATE TABLE meetings (
                org_slug        VARCHAR,
                body_name       VARCHAR,
                place           VARCHAR,
                state           VARCHAR,
                level           VARCHAR,
                county          VARCHAR,
                asset_type      VARCHAR,
                meeting_date    DATE,
                title           VARCHAR,
                url             VARCHAR,
                source_url      VARCHAR,
                scraped_at      TIMESTAMP,
                tags            VARCHAR[],
                page_count      INTEGER,
                virtual_url     VARCHAR,
                cases           JSON,
                vote_records    JSON,
                public_comments JSON,
                attendees       JSON,
                agenda_items    JSON
            )
        """)

        # Insert in batches
        batch_size = 500
        for i in range(0, len(rows), batch_size):
            batch = rows[i:i + batch_size]
            con.executemany(
                """INSERT INTO meetings VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )""",
                [
                    [
                        row["org_slug"], row["body_name"], row["place"], row["state"],
                        row["level"], row.get("county", ""), row["asset_type"],
                        row["meeting_date"], row["title"],
                        row["url"], row["source_url"], row["scraped_at"], row["tags"],
                        row["page_count"], row["virtual_url"], row["cases"], row["vote_records"],
                        row["public_comments"], row["attendees"], row["agenda_items"],
                    ]
                    for row in batch
                ],
            )

        count = con.execute("SELECT COUNT(*) FROM meetings").fetchone()[0]
        log.info("DuckDB: %d rows → %s", count, output_path)

        # Create useful views
        con.execute("""
            CREATE VIEW planning_records AS
            SELECT * FROM meetings
            WHERE list_contains(tags, 'planning-commission')
               OR list_contains(tags, 'zba')
        """)
        con.execute("""
            CREATE VIEW dc_activity AS
            SELECT * FROM meetings
            WHERE list_contains(tags, 'data-center')
               OR list_contains(tags, 'moratorium')
               OR list_contains(tags, 'tax-abatement')
               OR list_contains(tags, 'energy')
        """)
        con.execute("""
            CREATE VIEW extracted_records AS
            SELECT * FROM meetings WHERE page_count IS NOT NULL
        """)
        con.execute("""
            CREATE VIEW virtual_meetings AS
            SELECT org_slug, body_name, place, level, meeting_date, title,
                   virtual_url, url, tags
            FROM meetings
            WHERE virtual_url IS NOT NULL
            ORDER BY meeting_date DESC
        """)
        log.info("DuckDB: views created (planning_records, dc_activity, extracted_records, virtual_meetings)")
    finally:
        con.close()


def export_parquet(rows: list[dict], output_path: Path) -> None:
    """Write rows to a Parquet file via PyArrow."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        log.error("pyarrow not installed. Run: pip install pyarrow")
        raise

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Build PyArrow table
    schema = pa.schema([
        pa.field("org_slug",        pa.string()),
        pa.field("body_name",       pa.string()),
        pa.field("place",           pa.string()),
        pa.field("state",           pa.string()),
        pa.field("level",           pa.string()),
        pa.field("county",          pa.string()),
        pa.field("asset_type",      pa.string()),
        pa.field("meeting_date",    pa.date32()),
        pa.field("title",           pa.string()),
        pa.field("url",             pa.string()),
        pa.field("source_url",      pa.string()),
        pa.field("scraped_at",      pa.timestamp("us", tz="UTC")),
        pa.field("tags",            pa.list_(pa.string())),
        pa.field("page_count",      pa.int32()),
        pa.field("virtual_url",     pa.string()),
        pa.field("cases",           pa.string()),
        pa.field("vote_records",    pa.string()),
        pa.field("public_comments", pa.string()),
        pa.field("attendees",       pa.string()),
        pa.field("agenda_items",    pa.string()),
    ])

    arrays = {field.name: [] for field in schema}
    for row in rows:
        for field in schema:
            arrays[field.name].append(row.get(field.name))

    table = pa.table(
        {name: pa.array(vals, type=schema.field(name).type) for name, vals in arrays.items()},
        schema=schema,
    )

    pq.write_table(table, str(output_path), compression="snappy")
    log.info("Parquet: %d rows → %s (%.1f MB)", len(rows), output_path,
             output_path.stat().st_size / 1_048_576)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    parser = argparse.ArgumentParser(
        description="Export OpenCommunity meeting records to DuckDB or Parquet"
    )
    parser.add_argument(
        "--segment-dir", dest="segment_dir", required=True,
        help="Segment directory containing {level}/{slug}/meetings.json files",
    )
    parser.add_argument(
        "--output", required=True,
        help="Output path. For --format both, omit extension (adds .duckdb / .parquet).",
    )
    parser.add_argument(
        "--format", choices=["duckdb", "parquet", "both"], default="both",
        help="Output format (default: both)",
    )
    parser.add_argument(
        "--tags", nargs="+",
        help="Only include records with at least one of these tags",
    )
    args = parser.parse_args()

    segment_dir = Path(args.segment_dir)
    if not segment_dir.exists():
        log.error("segment-dir does not exist: %s", segment_dir)
        return 1

    records = _load_records(segment_dir, tag_filter=args.tags)
    if not records:
        log.warning("No records found")
        return 0

    rows = _to_rows(records)

    output = Path(args.output)

    if args.format in ("duckdb", "both"):
        db_path = output if output.suffix == ".duckdb" else output.with_suffix(".duckdb")
        export_duckdb(rows, db_path)

    if args.format in ("parquet", "both"):
        pq_path = output if output.suffix == ".parquet" else output.with_suffix(".parquet")
        export_parquet(rows, pq_path)

    return 0


if __name__ == "__main__":
    sys.exit(main())
