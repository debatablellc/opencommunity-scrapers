"""
extract/pdf_extract.py
----------------------
PDF content extraction for meeting documents.

Uses pdfplumber to extract structured content from accessible PDFs.
This runs as a post-scrape enrichment step — after meetings.json has been
written by run.py — because PDF downloads are slow and shouldn't block
the discovery pipeline.

What we extract
---------------
From MINUTES documents (asset_type = "minutes"):
  - public_comments   : list of {name, address, topic} for citizens who spoke
  - vote_records      : list of {motion, mover, seconder, yes, no, result}
  - resolutions       : list of resolution/ordinance numbers mentioned
  - attendees         : list of {name, role} for officials present

From AGENDA documents (asset_type = "agenda"):
  - agenda_items      : list of {section, item, description} for the meeting
  - (no votes/comments — agenda is pre-meeting)

PDF accessibility matrix (confirmed working as of 2026-03)
----------------------------------------------------------
ACCESSIBLE (returns real PDFs):
  - Cascade Township    (MuniCMS .aspx)
  - Lowell City         (Revize CDN)
  - Alpine Township     (Revize CDN)
  - Gaines Township     (Revize CDN)
  - Rockford City       (Revize CDN)
  - Ada Township        (Ameriscan DoD)
  - Byron Township      (Ameriscan DoD)
  - Hastings Township   (static HTML)
  - Barry County RC     (WordPress post body — not PDFs, skip)
  - Forest Hills        (BoardBook — direct PDF links)
  - Barry County        (Revize CDN)
  - Hastings City       (WordPress PDF attachments)

INACCESSIBLE (requires auth / JS-rendered):
  - Kent County         (OnBase session required — returns HTML)
  - Grand Rapids        (PrimeGov portal page — JS-rendered, API document
                         links are null)
  - Grand Rapids PS     (BoardDocs — requires auth for document download)
  - Thornapple Kellogg  (BoardDocs — same)
  - Wyoming City        (DNN portal — JS-rendered)

Usage
-----
    # Enrich a single org's meetings.json with extracted content
    python -m extract.pdf_extract \\
        --input  /output/mi/city/lowell-mi/meetings.json \\
        --output /output/mi/city/lowell-mi/meetings_enriched.json

    # Process all orgs under a segment dir
    python -m extract.pdf_extract --segment-dir /output/mi

    # In-process (called from debatable-pl Perl enrichment via subprocess):
    python -m extract.pdf_extract --url https://... --asset-type minutes

Dependencies
    pip install pdfplumber httpx
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import tempfile
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# PDF download
# ---------------------------------------------------------------------------

def _fetch_pdf_bytes(url: str, timeout: int = 30) -> Optional[bytes]:
    try:
        import httpx
        headers = {"User-Agent": "debatable-data/0.1 (civic data project)"}
        resp = httpx.get(url, timeout=timeout, follow_redirects=True, headers=headers)
        resp.raise_for_status()
        ct = resp.headers.get("content-type", "")
        if "pdf" not in ct.lower() and not url.lower().endswith(".pdf"):
            # Some servers return HTML error pages with 200 OK (OnBase does this)
            if b"%PDF" not in resp.content[:8]:
                log.warning("URL does not appear to be a PDF: %s (content-type: %s)", url, ct)
                return None
        return resp.content
    except Exception as exc:
        log.error("PDF download failed for %s: %s", url, exc)
        return None


# ---------------------------------------------------------------------------
# Content extraction patterns
# ---------------------------------------------------------------------------

# Street suffix pattern used in public-comment extraction
_STREET_SUFFIX = r"(?:St|Ave|Rd|Blvd|Dr|Ln|Ct|Way|Pl|Cir|Trail|Ter|Loop)"

# Resolution / ordinance number patterns
_RESOLUTION_PATTERN = re.compile(
    r"(?:Resolution|Ordinance|Order)\s+"
    r"(?:No\.?|Number|#)?\s*"
    r"(\d{4}[-–]\d+|\d+[-–]\d{4}|\d{4}-[A-Z]-\d+)",
    re.IGNORECASE,
)

# Attendee/roll-call patterns
# "PRESENT: John Smith (Mayor), Jane Doe (Commissioner)"
_PRESENT_PATTERN = re.compile(
    r"(?:PRESENT|MEMBERS PRESENT|IN ATTENDANCE)[:\s]+"
    r"((?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+(?:\s*,\s*|\s*;\s*|\s+and\s+))+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)",
    re.IGNORECASE,
)

# Agenda item patterns — handles both numbered and ARTICLE N. format
# "1. Approval of Agenda" / "ARTICLE 9. Case #26-3917"
_AGENDA_ITEM_PATTERN = re.compile(
    r"^(?:\s*)(?:ARTICLE\s+(\d+)|(\d+|[A-Z])[.\):]|\bItem\s+(\d+)[:\.])"
    r"[.\s]+(.+)$",
    re.MULTILINE,
)

# Planning/zoning case pattern: "Case #26-3917 – Public Hearing\nApplicant: ...\nRequested Action: ..."
_CASE_PATTERN = re.compile(
    r"Case\s+#?(\d{2}-\d{4})[^\n]*\n"
    r"(?:Applicant:\s*([^\n]+)\n)?"
    r"(?:Property Address:\s*([^\n]+)\n)?"
    r"(?:Parcel Number:\s*([^\n]+)\n)?"
    r"(?:Requested Action:\s*((?:[^\n]+\n?){1,4}))?",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Core extraction functions
# ---------------------------------------------------------------------------

def extract_public_comments(text: str) -> list[dict]:
    """Extract named public commenters with addresses from minutes text.

    Handles Michigan municipal minutes formats:
      "Perry Beachum, who resides at 924 Riverside, spoke and congratulated..."
      "Bruce Matthews, who resides at 226 Riverside, thanked the Council..."
      "Dale Dawson, who lives in Vergennes Township, said he drives home..."
    """
    comments = []
    seen_names: set[str] = set()

    # Primary pattern: "Name, who resides at Address, [verb]..."
    # Also handles "who lives in [Place]" for non-street addresses
    commenter_re = re.compile(
        r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)"        # Full Name
        r",\s+who\s+(?:resides?\s+at|lives?\s+(?:at|in))\s+"
        r"(\d+\s+[A-Za-z0-9. ]{2,50}?)"             # street address (or township)
        r"(?:,|\s*(?:spoke|stated|said|commented|noted|addressed|"
        r"thanked|believes?|views?|suggested|asked|presented|expressed|appeared))",
        re.IGNORECASE,
    )

    for m in commenter_re.finditer(text):
        name = m.group(1).strip()
        addr = m.group(2).strip().rstrip(",")
        if name in seen_names:
            continue
        seen_names.add(name)
        # Grab the sentence following for topic context
        end = m.end()
        sentence_end = text.find("\n", end)
        topic_text = text[end:sentence_end if sentence_end > 0 else end + 200].strip()
        topic_text = re.sub(r"^[,\s]+", "", topic_text)[:200]
        comments.append({
            "name": name,
            "address": addr,
            "topic": topic_text or None,
        })

    # Fallback: scan lines for "Name, Address" + action verb (Ada/Cascade format)
    if not comments:
        for line in text.split("\n"):
            line = line.strip()
            if len(line) < 20:
                continue
            name_addr = re.match(
                r"^([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+),?\s+"
                r"(\d+\s+(?:[A-Za-z]+\s+){1,4}"
                r"(?:St|Ave|Rd|Blvd|Dr|Ln|Ct|Way|Pl|Cir|Trail|Ter|Loop)\.?)"
                r".*?(?:spoke|stated|addressed|appeared|commented|noted)",
                line, re.IGNORECASE,
            )
            if name_addr:
                name = name_addr.group(1)
                addr = name_addr.group(2).strip()
                if name not in seen_names:
                    seen_names.add(name)
                    comments.append({"name": name, "address": addr, "topic": None})

    return comments


def extract_vote_records(text: str) -> list[dict]:
    """Extract motion/vote records from minutes text.

    Handles Michigan municipal minutes formats:
      "IT WAS MOVED BY RITZEMA and seconded by BERYL BARTKUS..."
      "YES: Councilmembers... NO: None. MOTION CARRIED."
      "Motion by Smith, seconded by Jones. Yeas: 5, Nays: 0."
    """
    votes = []

    # Format 1: "IT WAS MOVED BY [NAME] and seconded by [NAME]"
    # Followed (soon after) by YES:/NO: lines and MOTION CARRIED/DENIED
    it_was_moved_re = re.compile(
        r"IT\s+WAS\s+MOVED\s+BY\s+([A-Z][A-Z\s]+?)(?:\s+and\s+seconded\s+by\s+([A-Z][A-Z\s]+?))?"
        r"(?=\s+(?:that|to|the|\.))",
        re.IGNORECASE,
    )
    yes_no_re = re.compile(
        r"YES[:\s]+([^.]+?)\.\s*NO[:\s]+([^.]+?)\."
        r"(?:\s*ABSENT[:\s]+[^.]+?\.)?"
        r"\s*(MOTION\s+(?:CARRIED|DENIED|FAILED|TABLED)|APPROVED|UNANIMOUS)",
        re.IGNORECASE,
    )

    # Find all IT WAS MOVED BY blocks, then look for the YES/NO within ~500 chars
    for m in it_was_moved_re.finditer(text):
        mover = m.group(1).strip().title()
        seconder = m.group(2).strip().title() if m.group(2) else None
        # Look for YES/NO in the next 600 chars
        context = text[m.start():m.start() + 600]
        yn = yes_no_re.search(context)
        result = None
        yeas_str = None
        nays_str = None
        if yn:
            yeas_str = yn.group(1).strip()
            nays_str = yn.group(2).strip()
            result = yn.group(3).strip().upper() if yn.group(3) else None
            # Count names in YES list (rough yea count)
            yes_names = [n.strip() for n in re.split(r"[,&]|\sand\s", yeas_str) if n.strip()]
            no_names = [n.strip() for n in re.split(r"[,&]|\sand\s", nays_str) if n.strip()]
            yeas = len(yes_names) if yes_names and yes_names[0].upper() != "NONE" else 0
            nays = len(no_names) if no_names and no_names[0].upper() != "NONE" else 0
        else:
            yeas, nays = None, None

        if mover:
            votes.append({
                "mover": mover,
                "seconder": seconder,
                "yeas": yeas,
                "nays": nays,
                "result": result,
            })

    # Format 2: "Motion by X, seconded by Y ... Yeas: N, Nays: N"
    if not votes:
        motion_re = re.compile(
            r"[Mm]otion\s+(?:by|made by|from)\s+"
            r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)"
            r"(?:[,;\s]+seconded\s+by\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))?"
            r"[^.]{0,300}?"
            r"(?:[Yy]ea[s]?[:\s]+(\d+)[,;\s]*[Nn]ay[s]?[:\s]+(\d+))?"
            r"[^.]{0,100}?"
            r"(CARRIED|APPROVED|DENIED|FAILED|TABLED|UNANIMOUS|carried|approved)?",
            re.DOTALL,
        )
        for m in motion_re.finditer(text):
            mover = m.group(1)
            seconder = m.group(2)
            yeas = int(m.group(3)) if m.group(3) else None
            nays = int(m.group(4)) if m.group(4) else None
            result = (m.group(5) or "").upper() or None
            if mover:
                votes.append({
                    "mover": mover,
                    "seconder": seconder,
                    "yeas": yeas,
                    "nays": nays,
                    "result": result,
                })

    return votes[:20]  # Cap at 20 to avoid noise


def extract_resolutions(text: str) -> list[str]:
    """Extract resolution and ordinance numbers from document text."""
    return list(dict.fromkeys(  # preserve order, deduplicate
        m.group(1)
        for m in _RESOLUTION_PATTERN.finditer(text)
    ))


def extract_attendees(text: str) -> list[dict]:
    """Extract attendee list from 'PRESENT:' / 'MEMBERS PRESENT:' section."""
    attendees = []
    m = _PRESENT_PATTERN.search(text)
    if not m:
        return attendees

    names_str = m.group(1)
    # Split on comma, semicolon, " and "
    names = re.split(r"[,;]|\s+and\s+", names_str)
    for raw in names:
        raw = raw.strip()
        if not raw or len(raw) < 4:
            continue
        # Strip role in parens: "John Smith (Mayor)" -> name="John Smith", role="Mayor"
        role_match = re.search(r"\(([^)]+)\)", raw)
        role = role_match.group(1).strip() if role_match else None
        name = re.sub(r"\s*\([^)]+\)", "", raw).strip()
        if name:
            attendees.append({"name": name, "role": role})

    return attendees


def extract_agenda_items(text: str) -> list[dict]:
    """Extract numbered/lettered agenda items including ARTICLE N. format."""
    items = []
    current_section = None

    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue

        # Section headers (all-caps lines 5-50 chars)
        if re.match(r"^[A-Z][A-Z\s\-&]{4,49}$", line):
            current_section = line.title()
            continue

        m = _AGENDA_ITEM_PATTERN.match(line)
        if m:
            number = m.group(1) or m.group(2) or m.group(3) or ""
            item_text = (m.group(4) or "").strip()
            if item_text:
                items.append({
                    "section": current_section,
                    "number": number,
                    "item": item_text,
                })

    return items[:50]


def extract_cases(text: str) -> list[dict]:
    """Extract planning/zoning case records from agenda packets.

    Captures structured data for each case appearing in planning commission
    packets, including case number, applicant, address, and requested action.
    Flags cases involving data centers, rezonings, and moratoriums.
    """
    cases = []
    for m in _CASE_PATTERN.finditer(text):
        action = (m.group(5) or "").replace("\n", " ").strip()
        case = {
            "case_number": m.group(1),
            "applicant": (m.group(2) or "").strip() or None,
            "address": (m.group(3) or "").strip() or None,
            "parcel": (m.group(4) or "").strip() or None,
            "requested_action": action or None,
            "topics": [],
        }
        # Tag the case with topics based on requested action text
        if action:
            action_lower = action.lower()
            if any(kw in action_lower for kw in [
                "data center", "data centre", "data mining", "computing facility",
                "computing campus", "server farm", "colocation", "co-location",
                "hyperscale", "crypto mining", "cryptocurrency mining", "bitcoin mining",
                "cloud infrastructure", "digital infrastructure",
            ]):
                case["topics"].append("data-center")
            if any(kw in action_lower for kw in ["moratorium", "temporary ban", "study period"]):
                case["topics"].append("moratorium")
            if any(kw in action_lower for kw in ["rezone", "rezoning", "zoning amendment", "zoning ordinance"]):
                case["topics"].append("rezoning")
            if any(kw in action_lower for kw in ["special use", "special land use", "conditional use"]):
                case["topics"].append("special-use")
            if any(kw in action_lower for kw in ["site plan", "pud", "planned unit"]):
                case["topics"].append("site-plan")
            if any(kw in action_lower for kw in ["variance", "appeal"]):
                case["topics"].append("variance")
            if any(kw in action_lower for kw in ["pfas", "contamina", "environmental"]):
                case["topics"].append("environment")
            if any(kw in action_lower for kw in [
                "tax abatement", "personal property tax", "industrial facilities exemption",
                "pa 198", "mega credit", "tax incentive", "tax capture",
            ]):
                case["topics"].append("tax-abatement")
            if any(kw in action_lower for kw in ["megawatt", " mw ", "substation", "utility upgrade", "power demand"]):
                case["topics"].append("energy")
        cases.append(case)
    return cases


# ---------------------------------------------------------------------------
# Main extraction dispatcher
# ---------------------------------------------------------------------------

def extract_from_pdf(url: str, asset_type: str) -> Optional[dict]:
    """
    Download and extract structured content from a PDF.
    Returns a dict of extracted fields, or None if extraction failed.
    """
    try:
        import pdfplumber
    except ImportError:
        log.error("pdfplumber not installed. Run: pip install pdfplumber")
        return None

    pdf_bytes = _fetch_pdf_bytes(url)
    if not pdf_bytes:
        return None

    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = tmp.name

        text_pages = []
        with pdfplumber.open(tmp_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_pages.append(page_text)

        Path(tmp_path).unlink(missing_ok=True)
    except Exception as exc:
        log.error("pdfplumber extraction failed for %s: %s", url, exc)
        return None

    if not text_pages:
        log.warning("No text extracted from %s", url)
        return None

    full_text = "\n".join(text_pages)
    result: dict = {"page_count": len(text_pages)}

    if asset_type == "minutes":
        result["public_comments"] = extract_public_comments(full_text)
        result["vote_records"]    = extract_vote_records(full_text)
        result["resolutions"]     = extract_resolutions(full_text)
        result["attendees"]       = extract_attendees(full_text)
        result["cases"]           = extract_cases(full_text)
    elif asset_type in ("agenda", "packet"):
        result["agenda_items"] = extract_agenda_items(full_text)
        result["resolutions"]  = extract_resolutions(full_text)
        result["cases"]        = extract_cases(full_text)
    else:
        result["resolutions"]  = extract_resolutions(full_text)
        result["agenda_items"] = extract_agenda_items(full_text)
        result["cases"]        = extract_cases(full_text)

    return result


_DC_AGENDA_KEYWORDS = [
    "data center", "data centre", "computing campus", "server farm",
    "colocation", "co-location", "hyperscale", "crypto mining",
    "cryptocurrency mining", "bitcoin mining", "moratorium",
    "pa 198", "industrial facilities exemption", "tax abatement",
    "megawatt", " mw ", "substation",
]

_DC_AGENDA_TAG_MAP = [
    (["data center", "data centre", "computing campus", "server farm",
      "colocation", "co-location", "hyperscale", "crypto mining",
      "cryptocurrency mining", "bitcoin mining"], "data-center"),
    (["moratorium"], "moratorium"),
    (["pa 198", "industrial facilities exemption", "tax abatement"], "tax-abatement"),
    (["megawatt", " mw ", "substation"], "energy"),
]


def _tags_from_agenda_items(agenda_items: list[dict]) -> set[str]:
    """Return DC topic tags triggered by agenda item text."""
    tags: set[str] = set()
    for item in agenda_items:
        text = (item.get("item") or "").lower() + " " + (item.get("section") or "").lower()
        for keywords, tag in _DC_AGENDA_TAG_MAP:
            if any(kw in text for kw in keywords):
                tags.add(tag)
    return tags


def enrich_meetings_file(
    meetings_path: Path,
    output_path: Optional[Path] = None,
    max_pdfs: int = 50,
    asset_types: tuple[str, ...] = ("minutes", "agenda", "packet"),
) -> list[dict]:
    """
    Load a meetings.json, extract PDF content for accessible records,
    write enriched output. Returns enriched records list.

    max_pdfs: safety limit — PDF extraction is slow (~2s/doc)
    """
    records = json.loads(meetings_path.read_text())
    enriched = 0
    skipped = 0

    for record in records:
        if record.get("asset_type") not in asset_types:
            continue
        url = record.get("url", "")
        # Accept .pdf and .aspx (MuniCMS serves PDFs via .aspx URLs)
        url_lower = url.lower()
        if not url or not (url_lower.endswith(".pdf") or url_lower.endswith(".aspx") or url_lower.endswith(".pdf.aspx")):
            skipped += 1
            continue
        if enriched >= max_pdfs:
            log.info("Reached max_pdfs=%d limit, stopping early", max_pdfs)
            break

        log.info("Extracting: %s", url[:80])
        content = extract_from_pdf(url, record["asset_type"])
        if content:
            record["extracted"] = content
            enriched += 1
            # Promote case topics + agenda item DC keywords into record-level tags
            new_tags: set[str] = set()
            new_tags.update(t for c in content.get("cases", []) for t in c.get("topics", []))
            new_tags.update(_tags_from_agenda_items(content.get("agenda_items", [])))
            if new_tags:
                existing = set(record.get("tags", []))
                record["tags"] = sorted(existing | new_tags)

    log.info("Enriched %d / %d records (%d skipped — no PDF URL)",
             enriched, len(records), skipped)

    out = output_path or meetings_path
    out.write_text(json.dumps(records, indent=2, default=str))
    log.info("Written to %s", out)
    return records


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def main() -> int:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    parser = argparse.ArgumentParser(
        description="Extract structured content from meeting PDFs"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--url",          help="Extract from a single PDF URL")
    group.add_argument("--input",        help="Enrich a single meetings.json")
    group.add_argument("--segment-dir",  dest="segment_dir",
                       help="Enrich all meetings.json files under segment dir")

    parser.add_argument("--asset-type",  dest="asset_type", default="all",
                        help="Asset type filter: minutes|agenda|packet|all (default: all)")
    parser.add_argument("--output",      help="Output file (for --input mode)")
    parser.add_argument("--max-pdfs",    dest="max_pdfs", type=int, default=50,
                        help="Max PDFs to process per org (default: 50)")
    args = parser.parse_args()

    # Resolve asset_types tuple
    _ALL_TYPES = ("minutes", "agenda", "packet", "notice", "document")
    if args.asset_type == "all":
        asset_types_filter = _ALL_TYPES
    else:
        asset_types_filter = (args.asset_type,)

    if args.url:
        atype = args.asset_type if args.asset_type != "all" else "minutes"
        result = extract_from_pdf(args.url, atype)
        if result:
            print(json.dumps(result, indent=2))
            return 0
        return 1

    if args.input:
        input_path = Path(args.input)
        output_path = Path(args.output) if args.output else None
        enrich_meetings_file(input_path, output_path, max_pdfs=args.max_pdfs,
                             asset_types=asset_types_filter)
        return 0

    if args.segment_dir:
        segment_dir = Path(args.segment_dir)
        for meetings_file in sorted(segment_dir.rglob("meetings.json")):
            log.info("Processing %s", meetings_file)
            enrich_meetings_file(meetings_file, max_pdfs=args.max_pdfs,
                                 asset_types=asset_types_filter)
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
