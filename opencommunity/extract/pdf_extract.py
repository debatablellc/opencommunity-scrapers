"""
extract/pdf_extract.py
----------------------
PDF content extraction: download → text → call extractors → return enriched dict.

Individual extraction logic lives in extract/extractors/. This module owns:
  1. PDF download and text extraction (pdfplumber)
  2. Orchestrating extractors by asset type
  3. Batch enrichment (enrich_meetings_file)
  4. CLI entrypoint

Usage
-----
    # Single PDF
    python -m extract.pdf_extract --url https://... --asset-type minutes

    # Enrich one org's meetings.json
    python -m extract.pdf_extract --input output/mi/city/lowell-mi/meetings.json

    # Incremental batch run
    python -m extract.pdf_extract --segment-dir output/mi \\
        --since-days 30 --skip-existing --delay 1.0 \\
        --max-pages 40 --global-max 200 \\
        --checkpoint output/extract_checkpoint.json
"""
from __future__ import annotations

import argparse
import json
import logging
import tempfile
import time
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# PDF download + text extraction
# ---------------------------------------------------------------------------

def _fetch_pdf_bytes(url: str, timeout: int = 30) -> Optional[bytes]:
    try:
        import httpx
        headers = {"User-Agent": "opencommunity/0.1 (civic data project)"}
        resp = httpx.get(url, timeout=timeout, follow_redirects=True, headers=headers)
        resp.raise_for_status()
        ct = resp.headers.get("content-type", "")
        if "pdf" not in ct.lower() and not url.lower().endswith(".pdf"):
            if b"%PDF" not in resp.content[:8]:
                log.warning("URL does not appear to be a PDF: %s", url)
                return None
        return resp.content
    except Exception as exc:
        log.error("PDF download failed for %s: %s", url, exc)
        return None


def _pdf_to_text(url: str, max_pages: int = 0) -> Optional[tuple[str, int]]:
    """Download PDF and extract text. Returns (full_text, page_count) or None."""
    try:
        import pdfplumber
    except ImportError:
        log.error("pdfplumber not installed. Run: pip install pdfplumber")
        return None

    pdf_bytes = _fetch_pdf_bytes(url)
    if not pdf_bytes:
        return None

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = tmp.name
        del pdf_bytes

        text_pages = []
        with pdfplumber.open(tmp_path) as pdf:
            pages = pdf.pages
            if max_pages and len(pages) > max_pages:
                pages = pages[:max_pages]
            for page in pages:
                page_text = page.extract_text()
                if page_text:
                    text_pages.append(page_text)

        Path(tmp_path).unlink(missing_ok=True)
    except Exception as exc:
        log.error("pdfplumber extraction failed for %s: %s", url, exc)
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)
        return None

    if not text_pages:
        log.warning("No text extracted from %s", url)
        return None

    return "\n".join(text_pages), len(text_pages)


# ---------------------------------------------------------------------------
# Extraction orchestrator
# ---------------------------------------------------------------------------

def extract_from_pdf(
    url: str,
    asset_type: str,
    record: Optional[dict] = None,
    max_pages: int = 0,
) -> Optional[dict]:
    """Download and extract structured content from a PDF.

    record  — parent meeting record dict (used for summary header and state context).
    Returns enriched dict, or None if extraction failed.
    """
    extracted = _pdf_to_text(url, max_pages)
    if not extracted:
        return None
    full_text, page_count = extracted

    from opencommunity.extract.extractors import (
        VoteExtractor, PublicCommentExtractor, CommentSentimentAnalyzer,
        AttendeeExtractor, AgendaItemExtractor, CaseExtractor,
        ActionItemExtractor, ResolutionExtractor, NamedOrgExtractor,
        DollarAmountExtractor, KeyPhraseExtractor, FullTextTagger,
        VirtualURLExtractor, MeetingSummaryGenerator,
    )
    from opencommunity.known_orgs import enrich_named_orgs

    state = (record or {}).get("state", "")
    result: dict = {"page_count": page_count}

    # All asset types
    result["key_phrases"]    = KeyPhraseExtractor().extract(full_text)
    result["dollar_amounts"] = DollarAmountExtractor().extract(full_text)
    result["derived_tags"]   = FullTextTagger().extract(full_text)
    result["virtual_url"]    = VirtualURLExtractor().extract(full_text)
    raw_orgs                 = NamedOrgExtractor().extract(full_text)
    result["named_orgs"]     = raw_orgs
    result["known_actors"]   = enrich_named_orgs(raw_orgs, state=state)

    # Asset-type-specific extraction
    if asset_type == "minutes":
        comments = PublicCommentExtractor().extract(full_text)
        result["public_comments"]  = comments
        result["comment_summary"]  = CommentSentimentAnalyzer().analyze(comments)
        result["vote_records"]     = VoteExtractor().extract(full_text)
        result["resolutions"]      = ResolutionExtractor().extract(full_text)
        result["attendees"]        = AttendeeExtractor().extract(full_text)
        result["cases"]            = CaseExtractor().extract(full_text)
        result["action_items"]     = ActionItemExtractor().extract(full_text)
    elif asset_type in ("agenda", "packet"):
        result["agenda_items"] = AgendaItemExtractor().extract(full_text)
        result["resolutions"]  = ResolutionExtractor().extract(full_text)
        result["cases"]        = CaseExtractor().extract(full_text)
        result["action_items"] = ActionItemExtractor().extract(full_text)
    else:
        result["resolutions"]  = ResolutionExtractor().extract(full_text)
        result["agenda_items"] = AgendaItemExtractor().extract(full_text)
        result["cases"]        = CaseExtractor().extract(full_text)

    result["summary"] = MeetingSummaryGenerator().generate(full_text, record or {}, result)
    return result


# ---------------------------------------------------------------------------
# Tag promotion helpers (used by enrich_meetings_file)
# ---------------------------------------------------------------------------

def _promote_tags(record: dict, content: dict) -> None:
    """Merge tags derived from extracted content back into the meeting record."""
    from opencommunity.extract.extractors.agenda import AgendaItemExtractor
    from opencommunity.extract.extractors.tags import _PATTERNS as _TAG_PATTERNS

    new_tags: set[str] = set()
    new_tags.update(t for c in content.get("cases", []) for t in c.get("topics", []))
    new_tags.update(content.get("derived_tags", []))
    if new_tags:
        existing = set(record.get("tags", []))
        record["tags"] = sorted(existing | new_tags)


# ---------------------------------------------------------------------------
# Batch enrichment
# ---------------------------------------------------------------------------

def enrich_meetings_file(
    meetings_path: Path,
    output_path: Optional[Path] = None,
    max_pdfs: int = 50,
    asset_types: tuple[str, ...] = ("minutes", "agenda", "packet"),
    skip_existing: bool = False,
    delay: float = 0.0,
    since: Optional[str] = None,
    checkpoint: Optional[dict] = None,
    global_budget: Optional[list] = None,
    max_pages: int = 0,
) -> list[dict]:
    """Enrich a meetings.json with extracted PDF content.

    checkpoint  — shared dict {url: True} of processed URLs, updated in-place.
    global_budget — mutable [remaining_count] shared across orgs; stops when 0.
    """
    records = json.loads(meetings_path.read_text())
    enriched = 0
    skipped = 0

    for record in records:
        if record.get("asset_type") not in asset_types:
            continue
        if since:
            rec_date = (record.get("meeting_date") or "")[:10]
            if rec_date and rec_date < since:
                skipped += 1
                continue
        if skip_existing and record.get("extracted"):
            skipped += 1
            continue

        url = record.get("url", "")
        url_lower = url.lower()
        _is_pdf_url = (
            url_lower.endswith(".pdf")
            or url_lower.endswith(".aspx")
            or url_lower.endswith(".pdf.aspx")
            or "attachmentdownload" in url_lower
            or "downloadfilebytes" in url_lower
            or "compileddocument" in url_lower
        )
        if not url or not _is_pdf_url:
            skipped += 1
            continue
        if checkpoint is not None and url in checkpoint:
            skipped += 1
            continue
        if enriched >= max_pdfs:
            log.info("Reached max_pdfs=%d for %s", max_pdfs, meetings_path.parent.name)
            break
        if global_budget is not None and global_budget[0] <= 0:
            log.info("Global PDF budget exhausted — stopping")
            break

        log.info("Extracting: %s", url[:80])
        content = extract_from_pdf(url, record["asset_type"], record=record, max_pages=max_pages)
        if content:
            record["extracted"] = content
            _promote_tags(record, content)
            enriched += 1
            if checkpoint is not None:
                checkpoint[url] = True
            if global_budget is not None:
                global_budget[0] -= 1

        if delay > 0:
            time.sleep(delay)

    log.info("Enriched %d / %d records (%d skipped)", enriched, len(records), skipped)
    out = output_path or meetings_path
    out.write_text(json.dumps(records, indent=2, default=str))
    log.info("Written to %s", out)
    return records


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    parser = argparse.ArgumentParser(
        description="Extract structured content from meeting PDFs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Single PDF (inspect output)
  python -m extract.pdf_extract --url https://... --asset-type minutes

  # Enrich one org
  python -m extract.pdf_extract --input output/mi/city/lowell-mi/meetings.json

  # Recommended incremental batch run
  python -m extract.pdf_extract --segment-dir output/mi \\
      --since-days 30 --skip-existing --delay 1.0 \\
      --max-pages 40 --global-max 200 \\
      --checkpoint output/extract_checkpoint.json
""",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--url",         help="Extract from a single PDF URL")
    group.add_argument("--input",       help="Enrich a single meetings.json")
    group.add_argument("--segment-dir", dest="segment_dir",
                       help="Enrich all meetings.json files under segment dir")

    parser.add_argument("--asset-type",    dest="asset_type", default="all")
    parser.add_argument("--output",        help="Output file (--input mode)")
    parser.add_argument("--max-pdfs",      dest="max_pdfs", type=int, default=50)
    parser.add_argument("--skip-existing", dest="skip_existing", action="store_true")
    parser.add_argument("--delay",         type=float, default=0.5)
    parser.add_argument("--since-days",    dest="since_days", type=int, default=None)
    parser.add_argument("--since-date",    dest="since_date", default=None)
    parser.add_argument("--global-max",    dest="global_max", type=int, default=0)
    parser.add_argument("--max-pages",     dest="max_pages", type=int, default=0)
    parser.add_argument("--checkpoint",    default=None)
    args = parser.parse_args()

    _ALL_TYPES = ("minutes", "agenda", "packet", "notice", "document")
    asset_types_filter = _ALL_TYPES if args.asset_type == "all" else (args.asset_type,)

    since: Optional[str] = None
    if args.since_date:
        since = args.since_date
    elif args.since_days:
        from datetime import date, timedelta
        since = (date.today() - timedelta(days=args.since_days)).isoformat()

    checkpoint: Optional[dict] = None
    checkpoint_path: Optional[Path] = None
    if args.checkpoint:
        checkpoint_path = Path(args.checkpoint)
        if checkpoint_path.exists():
            try:
                data = json.loads(checkpoint_path.read_text())
                checkpoint = data.get("processed_urls", {})
                log.info("Checkpoint loaded: %d URLs", len(checkpoint))
            except Exception as exc:
                log.warning("Could not load checkpoint: %s", exc)
                checkpoint = {}
        else:
            checkpoint = {}

    global_budget: Optional[list] = [args.global_max] if args.global_max > 0 else None

    def _save_checkpoint() -> None:
        if checkpoint_path and checkpoint is not None:
            checkpoint_path.write_text(json.dumps({"processed_urls": checkpoint}, indent=2))

    if args.url:
        atype = args.asset_type if args.asset_type != "all" else "minutes"
        result = extract_from_pdf(args.url, atype, max_pages=args.max_pages)
        if result:
            print(json.dumps(result, indent=2))
            return 0
        return 1

    if args.input:
        enrich_meetings_file(
            Path(args.input), Path(args.output) if args.output else None,
            max_pdfs=args.max_pdfs, asset_types=asset_types_filter,
            skip_existing=args.skip_existing, delay=args.delay, since=since,
            checkpoint=checkpoint, global_budget=global_budget, max_pages=args.max_pages,
        )
        _save_checkpoint()
        return 0

    # --segment-dir: process all meetings.json files in tree
    segment_dir = Path(args.segment_dir)
    meetings_files = sorted(segment_dir.rglob("meetings.json"))
    log.info("Found %d meetings.json files under %s", len(meetings_files), segment_dir)
    for meetings_path in meetings_files:
        if global_budget is not None and global_budget[0] <= 0:
            log.info("Global budget exhausted — stopping")
            break
        enrich_meetings_file(
            meetings_path, None,
            max_pdfs=args.max_pdfs, asset_types=asset_types_filter,
            skip_existing=args.skip_existing, delay=args.delay, since=since,
            checkpoint=checkpoint, global_budget=global_budget, max_pages=args.max_pages,
        )
    _save_checkpoint()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
