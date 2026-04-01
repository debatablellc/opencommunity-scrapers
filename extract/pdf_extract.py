"""
extract/pdf_extract.py
----------------------
PDF content extraction and NLP enrichment for meeting documents.

Uses pdfplumber for text extraction and scikit-learn TF-IDF for NLP.
Runs as a post-scrape enrichment step after run.py writes meetings.json.

What we extract
---------------
From ALL document types:
  - key_phrases       : TF-IDF-ranked significant terms and phrases (NLP)
  - dollar_amounts    : Financial figures with surrounding context
  - named_orgs        : Company/organization names via pattern matching
  - derived_tags      : Topic tags detected in full text (ai, broadband, data-center…)
  - virtual_url       : Zoom/Teams/WebEx/Meet join URL if found in document text
  - summary           : 1–3 sentence structured meeting summary for debatable-pl

From MINUTES documents (asset_type = "minutes"):
  - public_comments   : list of {name, address, topic} for citizens who spoke
  - vote_records      : list of {motion, mover, seconder, yes, no, result}
  - resolutions       : list of resolution/ordinance numbers mentioned
  - attendees         : list of {name, role} for officials present
  - action_items      : formal decisions (approved/denied/tabled) with subjects

From AGENDA / PACKET documents:
  - agenda_items      : list of {section, number, item} for the meeting
  - action_items      : proposed actions and recommendations
  - cases             : planning/zoning case records with topic tags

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

NOW ACCESSIBLE (fixes applied 2026-03):
  - Kent County         (OnBase: /DownloadFileBytes/ endpoint works directly)
  - Grand Rapids        (PrimeGov: /Public/CompiledDocument?meetingTemplateId=ID works directly)
  - Wyoming City        (DNN AttachmentDownload URLs return PDFs directly)

INACCESSIBLE (requires auth / JS-rendered):
  - Grand Rapids PS     (BoardDocs — requires auth for document download)
  - Thornapple Kellogg  (BoardDocs — same)

Usage
-----
    # Enrich a single org's meetings.json with extracted content
    python -m extract.pdf_extract \\
        --input  /output/mi/city/lowell-mi/meetings.json \\
        --output /output/mi/city/lowell-mi/meetings_enriched.json

    # Process all orgs under a segment dir (basic)
    python -m extract.pdf_extract --segment-dir /output/mi

    # Recommended incremental run (low-memory, resumable, recent only)
    python -m extract.pdf_extract --segment-dir /output/mi \\
        --since-days 30 --skip-existing --delay 1.0 \\
        --max-pages 40 --global-max 200 \\
        --checkpoint /output/extract_checkpoint.json

    # In-process (called from debatable-pl Perl enrichment via subprocess):
    python -m extract.pdf_extract --url https://... --asset-type minutes

Resource management flags
--------------------------
    --delay FLOAT         Seconds between downloads (default: 0.5). Use 1.5
                          on slow/shared systems to avoid rate limits.
    --since-days N        Only records from last N days (big scope reduction).
    --since-date DATE     Only records on/after YYYY-MM-DD.
    --global-max N        Hard stop after N total PDFs across all orgs.
    --max-pages N         Cap pages per PDF (0=unlimited; 40 covers most docs).
    --checkpoint FILE     Read/write progress JSON so interrupted runs resume
                          where they left off rather than starting over.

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
import time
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

# Virtual meeting URL patterns — Zoom, Teams, WebEx, Google Meet, YouTube Live
_VIRTUAL_URL_PATTERN = re.compile(
    r"https?://"
    r"(?:"
    r"[\w-]+\.zoom\.us/[jw]/\d[\w?=&%-]*"           # Zoom meeting/webinar
    r"|teams\.microsoft\.com/l/meetup-join/[^\s]+"   # MS Teams
    r"|[\w-]+\.webex\.com/[^\s]+"                    # Cisco WebEx
    r"|meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}"# Google Meet
    r"|youtube\.com/live/[^\s]+"                     # YouTube Live
    r"|youtu\.be/[^\s]+"                             # YouTube short link
    r")",
    re.IGNORECASE,
)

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

def extract_virtual_url(text: str) -> Optional[str]:
    """Extract the first virtual meeting join URL found in document text.

    Searches for Zoom, Microsoft Teams, WebEx, Google Meet, and YouTube Live
    URLs. Returns the first match, or None if no virtual meeting link is found.
    This is the URL a resident would click to attend the meeting remotely.
    """
    m = _VIRTUAL_URL_PATTERN.search(text)
    return m.group(0).rstrip(".,;)>\"'") if m else None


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

def extract_from_pdf(
    url: str,
    asset_type: str,
    record: Optional[dict] = None,
    max_pages: int = 0,
) -> Optional[dict]:
    """
    Download and extract structured content from a PDF.

    record  — the parent meeting record dict (used to generate summary header).
              Optional; pass None when calling standalone via --url.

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
        # Free download buffer as early as possible
        del pdf_bytes

        text_pages = []
        with pdfplumber.open(tmp_path) as pdf:
            pages = pdf.pages
            if max_pages and len(pages) > max_pages:
                log.debug("PDF has %d pages; capping at %d", len(pages), max_pages)
                pages = pages[:max_pages]
            for page in pages:
                page_text = page.extract_text()
                if page_text:
                    text_pages.append(page_text)

        Path(tmp_path).unlink(missing_ok=True)
    except Exception as exc:
        log.error("pdfplumber extraction failed for %s: %s", url, exc)
        Path(tmp_path).unlink(missing_ok=True)
        return None

    if not text_pages:
        log.warning("No text extracted from %s", url)
        return None

    full_text = "\n".join(text_pages)
    result: dict = {"page_count": len(text_pages)}

    # --- NLP enrichment (all asset types) ---
    result["key_phrases"]    = extract_key_phrases(full_text)
    result["dollar_amounts"] = extract_dollar_amounts(full_text)
    result["derived_tags"]   = sorted(_tags_from_full_text(full_text))
    result["virtual_url"]    = extract_virtual_url(full_text)  # Zoom/Teams join link

    # Named orgs: raw list + known-actor enrichment
    raw_orgs = extract_named_orgs(full_text)
    result["named_orgs"] = raw_orgs
    try:
        from normalize.known_orgs import enrich_named_orgs
        result["known_actors"] = enrich_named_orgs(raw_orgs)
    except ImportError:
        result["known_actors"] = [{"name": n} for n in raw_orgs]

    # --- Asset-type-specific extraction ---
    if asset_type == "minutes":
        comments = extract_public_comments(full_text)
        result["public_comments"]  = comments
        result["comment_summary"]  = summarize_public_comments(comments)
        result["vote_records"]     = extract_vote_records(full_text)
        result["resolutions"]      = extract_resolutions(full_text)
        result["attendees"]        = extract_attendees(full_text)
        result["cases"]            = extract_cases(full_text)
        result["action_items"]     = extract_action_items(full_text)
    elif asset_type in ("agenda", "packet"):
        result["agenda_items"] = extract_agenda_items(full_text)
        result["resolutions"]  = extract_resolutions(full_text)
        result["cases"]        = extract_cases(full_text)
        result["action_items"] = extract_action_items(full_text)
    else:
        result["resolutions"]  = extract_resolutions(full_text)
        result["agenda_items"] = extract_agenda_items(full_text)
        result["cases"]        = extract_cases(full_text)

    # --- Meeting summary (generated last so it can reference extracted fields) ---
    result["summary"] = generate_meeting_summary(full_text, record or {}, result)

    return result


_DC_AGENDA_KEYWORDS = [
    "data center", "data centre", "computing campus", "server farm",
    "colocation", "co-location", "hyperscale", "crypto mining",
    "cryptocurrency mining", "bitcoin mining", "moratorium",
    "pa 198", "industrial facilities exemption", "tax abatement",
    "megawatt", " mw ", "substation",
    "artificial intelligence", "machine learning", "ai policy",
    "broadband", "fiber internet", "digital divide",
]

_DC_AGENDA_TAG_MAP = [
    (["data center", "data centre", "computing campus", "server farm",
      "colocation", "co-location", "hyperscale", "crypto mining",
      "cryptocurrency mining", "bitcoin mining"], "data-center"),
    (["moratorium"], "moratorium"),
    (["pa 198", "industrial facilities exemption", "tax abatement"], "tax-abatement"),
    (["megawatt", " mw ", "substation"], "energy"),
    (["artificial intelligence", "machine learning", "ai policy",
      "ai use policy", "ai tools", "chatgpt", "generative ai"], "ai"),
    (["broadband", "fiber internet", "digital divide", "high-speed internet",
      "fixed wireless"], "broadband"),
]


def _tags_from_agenda_items(agenda_items: list[dict]) -> set[str]:
    """Return topic tags triggered by agenda item text."""
    tags: set[str] = set()
    for item in agenda_items:
        text = (item.get("item") or "").lower() + " " + (item.get("section") or "").lower()
        for keywords, tag in _DC_AGENDA_TAG_MAP:
            if any(kw in text for kw in keywords):
                tags.add(tag)
    return tags


# ---------------------------------------------------------------------------
# NLP enrichment — key phrases, financial figures, decisions, named orgs
# ---------------------------------------------------------------------------

# Dollar / financial figure regex
_DOLLAR_RE = re.compile(
    r"\$[\d,]+(?:\.\d+)?\s*(?:million|billion|thousand|M|B|K)?"
    r"|[\d,]+(?:\.\d+)?\s*(?:million|billion)\s+dollars?",
    re.IGNORECASE,
)

# Formal decision / action outcome pattern for minutes
_OUTCOME_VERBS = (
    "approved", "denied", "tabled", "authorized", "adopted",
    "rejected", "accepted", "rescinded", "awarded", "amended",
)

_DECISION_RE = re.compile(
    r"\b(" + "|".join(_OUTCOME_VERBS) + r")\s+"
    r"(?:the\s+|a\s+|an\s+)?"
    r"([A-Z][^.\n]{15,120}?)(?=[.;\n]|$)",
    re.IGNORECASE | re.MULTILINE,
)

# Organization name suffix pattern (companies, utilities, developers appearing in meeting docs)
_ORG_SUFFIX_RE = re.compile(
    r"\b([A-Z][a-zA-Z&.,\-]{1,30}(?:\s+[A-Z][a-zA-Z&.,\-]{1,30}){0,4})\s+"
    r"(?:LLC|L\.L\.C\.|Inc\.?|Corp\.?|Company|Co\.|Association|"
    r"Energy|Electric|Power|Networks?|Communications?|Wireless|Solar|"
    r"Development|Properties|Investments?|Holdings?|Ventures?|Group|Partners?)\b"
)

# Full-text topic patterns for NLP-based tag derivation from PDF body text
_FULL_TEXT_TOPIC_PATTERNS: list[tuple[str, list[str]]] = [
    ("data-center", [
        "data center", "data centre", "computing campus", "server farm",
        "colocation", "co-location", "hyperscale", "crypto mining",
        "cryptocurrency mining", "bitcoin mining", "cloud computing facility",
        "digital infrastructure", "cloud infrastructure",
    ]),
    ("ai", [
        "artificial intelligence", "machine learning", "large language model",
        r"generative ai", "chatgpt", "openai", r"\bai policy\b",
        r"\bai use policy\b", r"\bai tools?\b", "ai in the classroom",
        "ai in classrooms", "ai workforce", "ai governance",
        "ai regulation", "ai strategy",
    ]),
    ("broadband", [
        r"\bbroadband\b", "fiber internet", "internet infrastructure",
        "digital divide", "high-speed internet", "high speed internet",
        r"\bfixed wireless\b", "internet access",
    ]),
    ("moratorium", [r"\bmoratorium\b", "temporary ban", "study period"]),
    ("tax-abatement", [
        "tax abatement", "industrial facilities exemption", r"\bpa 198\b",
        "mega credit", "tax incentive", "tax capture", "tax increment financing",
    ]),
    ("energy", [
        r"\bmegawatt\b", r"\b mw \b", r"\bsubstation\b",
        "electrical capacity", "consumers energy", "power demand",
        "utility upgrade", "power grid",
    ]),
    ("housing", [
        "affordable housing", "workforce housing", "residential development",
        "apartment complex", "housing units", "low-income housing",
    ]),
    ("environment", [
        r"\bpfas\b", r"\bcontamination\b", "wetland mitigation",
        r"\bstormwater\b", "environmental impact", r"\bgroundwater\b",
    ]),
    ("budget", [
        r"\bmillage\b", "general fund", "capital improvement plan",
        "fiscal year budget", r"\bappropriation\b",
    ]),
    ("public-safety", [
        "police department", "fire department", "emergency services",
        "public safety", "law enforcement",
    ]),
]


def _tags_from_full_text(text: str) -> set[str]:
    """Return topic tags triggered by full PDF body text (case-insensitive)."""
    tags: set[str] = set()
    text_lower = text.lower()
    for tag, patterns in _FULL_TEXT_TOPIC_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, text_lower):
                tags.add(tag)
                break
    return tags


def extract_key_phrases(text: str, n: int = 15) -> list[str]:
    """Extract top N key phrases using TF-IDF over sentence chunks.

    Treats each sentence as a mini-document, ranks multi-word phrases by their
    cumulative TF-IDF weight. Returns the most document-distinctive terms —
    useful as social media hashtag seeds or newsletter topic labels.
    """
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
    except ImportError:
        log.debug("scikit-learn not installed; skipping key_phrases extraction")
        return []

    sentences = [s.strip() for s in re.split(r"[.\n]+", text) if len(s.strip()) > 20]
    if len(sentences) < 3:
        return []
    sentences = sentences[:300]  # performance cap

    try:
        vec = TfidfVectorizer(
            ngram_range=(1, 3),
            stop_words="english",
            max_features=1000,
            min_df=1,
            sublinear_tf=True,
        )
        tfidf = vec.fit_transform(sentences)
        scores = tfidf.sum(axis=0).A1
        feature_names = vec.get_feature_names_out()
        top_indices = scores.argsort()[-(n * 2):][::-1]
        phrases = [feature_names[i] for i in top_indices if len(feature_names[i]) >= 4]
        return phrases[:n]
    except Exception as exc:
        log.debug("key_phrases extraction failed: %s", exc)
        return []


def extract_dollar_amounts(text: str) -> list[dict]:
    """Extract financial figures with surrounding context.

    Returns up to 20 unique dollar amounts, each with a ~120-character context
    window so downstream consumers know what each figure refers to.
    """
    results: list[dict] = []
    seen: set[str] = set()
    for m in _DOLLAR_RE.finditer(text):
        amount = m.group(0).strip()
        if amount in seen:
            continue
        seen.add(amount)
        start = max(0, m.start() - 60)
        end   = min(len(text), m.end() + 60)
        context = text[start:end].replace("\n", " ").strip()
        results.append({"amount": amount, "context": context})
        if len(results) >= 20:
            break
    return results


def extract_action_items(text: str) -> list[dict]:
    """Extract formal board decisions from minutes text.

    Looks for outcome verbs (approved, denied, tabled, adopted, …) followed
    by the subject of the decision. Returns up to 20 unique decisions.
    """
    items: list[dict] = []
    seen: set[str] = set()
    for m in _DECISION_RE.finditer(text):
        action  = m.group(1).strip().title()
        subject = m.group(2).strip()
        key     = subject[:40].lower()
        if key in seen:
            continue
        seen.add(key)
        items.append({"action": action, "subject": subject[:120]})
        if len(items) >= 20:
            break
    return items


def extract_named_orgs(text: str, n: int = 10) -> list[str]:
    """Extract company / organization names via org-suffix pattern matching.

    Finds proper-noun sequences immediately before known corporate suffixes
    (LLC, Inc., Energy, Development, etc.). Returns the N most-mentioned names.
    Filters generic government body names to avoid noise.
    """
    _GENERIC = re.compile(
        r"^(?:City|Township|County|Village|State|Federal|Board|"
        r"Commission|Committee|Department|Office|District)\b",
        re.IGNORECASE,
    )
    counts: dict[str, int] = {}
    for m in _ORG_SUFFIX_RE.finditer(text):
        name = m.group(0).strip()
        if _GENERIC.match(name) or len(name) < 5:
            continue
        counts[name] = counts.get(name, 0) + 1
    return [k for k, _ in sorted(counts.items(), key=lambda x: -x[1])][:n]


# ---------------------------------------------------------------------------
# Public comment sentiment
# ---------------------------------------------------------------------------

_FAVOR_RE = re.compile(
    r"\b(?:support|in favor|favor|appreciate|agree|endorse|thank|glad|"
    r"pleased|welcome|positive|benefit|great|good|excellent|approve)\b",
    re.IGNORECASE,
)
_OPPOSE_RE = re.compile(
    r"\b(?:oppos|against|concern|object|disagree|not support|worried|worry|"
    r"fear|danger|impact|problem|issue|traffic|noise|safety|flood|drain|"
    r"value|property value|too many|too much|too large|too tall|too close|"
    r"incompatible|inappropriate|should not|should be denied)\b",
    re.IGNORECASE,
)


def _comment_sentiment(topic: str) -> str:
    if not topic:
        return "neutral"
    has_favor  = bool(_FAVOR_RE.search(topic))
    has_oppose = bool(_OPPOSE_RE.search(topic))
    if has_oppose and not has_favor:
        return "opposed"
    if has_favor and not has_oppose:
        return "support"
    return "neutral"


def summarize_public_comments(comments: list[dict]) -> dict:
    """Aggregate public comment list into a sentiment summary with highlights.

    Returns:
        {count, in_favor, opposed, neutral, highlights: [{name, topic, sentiment}]}

    Highlights are selected to show the range of opinion — up to 2 opposed
    and 1 in-favor, prioritizing comments with substantive topic text.
    """
    if not comments:
        return {}

    sentiments = [_comment_sentiment(c.get("topic") or "") for c in comments]
    in_favor = sentiments.count("support")
    opposed  = sentiments.count("opposed")
    neutral  = sentiments.count("neutral")

    highlights: list[dict] = []
    opp_count = fav_count = 0
    for c, s in zip(comments, sentiments):
        topic = (c.get("topic") or "").strip()
        if not topic:
            continue
        if s == "opposed" and opp_count < 2:
            highlights.append({"name": c["name"], "topic": topic[:120], "sentiment": s})
            opp_count += 1
        elif s == "support" and fav_count < 1:
            highlights.append({"name": c["name"], "topic": topic[:120], "sentiment": s})
            fav_count += 1
        if len(highlights) >= 3:
            break

    return {
        "count":     len(comments),
        "in_favor":  in_favor,
        "opposed":   opposed,
        "neutral":   neutral,
        "highlights": highlights,
    }


_BILLING_LINE_RE = re.compile(
    r"^\s*\d{3,}-\d{3,}"            # account code: 101-265-756
    r"|ACCT\s*#"                     # ACCT#: 9900 117276
    r"|INVOICE\s*#"
    r"|\bPO\s*#\s*\d"
    r"|\bVENDOR\b.*\d{4}"
    r"|^\s*\d+\s+\d{3,}-\d{3,}"     # line number + account code
    r"|^\s*\$[\d,]+\.\d{2}\s*$",    # bare dollar amount line
    re.IGNORECASE | re.MULTILINE,
)


def generate_meeting_summary(text: str, record: dict, extracted: dict) -> str:
    """Generate a 1–3 sentence extractive meeting summary for social/newsletter use.

    For large/omnibus packets, focuses on the first 40% of the document
    (where substantive agenda items appear) and filters billing table lines
    so the summary reflects actual decisions rather than line-item financials.
    Sentence TF-IDF scoring picks the most document-distinctive content.
    """
    body   = record.get("body_name", "Meeting")
    date   = (record.get("meeting_date") or "")[:10]
    header = f"{body}" + (f" — {date}" if date else "")

    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
    except ImportError:
        return header

    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+|\n", text)
        if len(s.strip()) > 40
    ]
    if not sentences:
        return header

    _BOILERPLATE = re.compile(
        r"(?:call to order|roll call|pledge of allegiance|"
        r"approval of (?:the )?(?:agenda|minutes)|"
        r"next (?:regular )?meeting|meeting (?:was )?adjourned|"
        r"there being no further|open to the public|"
        r"meeting was called to order|public notice)",
        re.IGNORECASE,
    )

    # For large docs (>80 sentences), focus on the first 40% — billing
    # appendices at the back dominate TF-IDF on omnibus city council packets
    cap = max(40, len(sentences) * 2 // 5) if len(sentences) > 80 else len(sentences)
    filtered = [
        s for s in sentences[:cap]
        if not _BOILERPLATE.search(s) and not _BILLING_LINE_RE.search(s)
    ]
    if not filtered:
        filtered = sentences[:15]

    if len(filtered) < 2:
        snippet = filtered[0][:300] if filtered else ""
        return (header + ". " + snippet).strip()

    try:
        vec = TfidfVectorizer(
            stop_words="english", max_features=300, sublinear_tf=True,
        )
        tfidf = vec.fit_transform(filtered)
        scores = tfidf.mean(axis=1).A1
        top_idx = sorted(
            sorted(range(len(filtered)), key=lambda i: scores[i], reverse=True)[:3]
        )  # re-order by document position for readability
        summary_text = " ".join(filtered[i] for i in top_idx)
        return (header + ". " + summary_text[:500]).strip()
    except Exception:
        return header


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
    """
    Load a meetings.json, extract PDF content for accessible records,
    write enriched output. Returns enriched records list.

    max_pdfs       : per-org PDF limit (default: 50)
    skip_existing  : skip records that already have an 'extracted' key
    delay          : seconds to sleep between PDF downloads (rate limiting)
    since          : ISO date string — skip records older than this date
    checkpoint     : shared dict {url: True} of already-processed URLs;
                     updated in-place as new URLs are processed
    global_budget  : mutable [remaining_count] — shared across orgs; stops
                     when depleted; pass None for no global cap
    max_pages      : cap pages per PDF (0 = unlimited; 40 is good for packets)
    """
    records = json.loads(meetings_path.read_text())
    enriched = 0
    skipped = 0

    for record in records:
        if record.get("asset_type") not in asset_types:
            continue

        # Date filter — skip records older than `since`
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
        # Accept URLs that are known to return PDFs even without a .pdf extension:
        #   .pdf / .aspx (MuniCMS)
        #   AttachmentDownload  — Wyoming DNN direct downloads
        #   DownloadFileBytes   — Kent County OnBase real endpoint
        #   CompiledDocument    — Grand Rapids PrimeGov compiled PDFs
        _pdf_url = (
            url_lower.endswith(".pdf")
            or url_lower.endswith(".aspx")
            or url_lower.endswith(".pdf.aspx")
            or "attachmentdownload" in url_lower
            or "downloadfilebytes" in url_lower
            or "compileddocument" in url_lower
        )
        if not url or not _pdf_url:
            skipped += 1
            continue

        # Checkpoint — skip already-processed URLs
        if checkpoint is not None and url in checkpoint:
            skipped += 1
            continue

        # Per-org cap
        if enriched >= max_pdfs:
            log.info("Reached max_pdfs=%d limit for %s, stopping early",
                     max_pdfs, meetings_path.parent.name)
            break

        # Global budget cap (shared across all orgs in segment-dir mode)
        if global_budget is not None and global_budget[0] <= 0:
            log.info("Global PDF budget exhausted — stopping")
            break

        log.info("Extracting: %s", url[:80])
        content = extract_from_pdf(url, record["asset_type"], record=record,
                                   max_pages=max_pages)
        if content:
            record["extracted"] = content
            enriched += 1
            # Promote tags from: case topics, agenda item keywords, full-text NLP
            new_tags: set[str] = set()
            new_tags.update(t for c in content.get("cases", []) for t in c.get("topics", []))
            new_tags.update(_tags_from_agenda_items(content.get("agenda_items", [])))
            new_tags.update(content.get("derived_tags", []))
            if new_tags:
                existing = set(record.get("tags", []))
                record["tags"] = sorted(existing | new_tags)

            # Update shared state
            if checkpoint is not None:
                checkpoint[url] = True
            if global_budget is not None:
                global_budget[0] -= 1

        if delay > 0:
            time.sleep(delay)

    log.info("Enriched %d / %d records (%d skipped)",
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
        description="Extract structured content from meeting PDFs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Resource management tips
------------------------
  # Only process recent documents (fastest — recommended for daily runs)
  python -m extract.pdf_extract --segment-dir output/mi --since-days 14 --skip-existing

  # Throttle requests to avoid hammering servers / running out of memory
  python -m extract.pdf_extract --segment-dir output/mi --delay 1.5

  # Cap the total number of PDFs downloaded in one run
  python -m extract.pdf_extract --segment-dir output/mi --global-max 100

  # Limit pages per PDF (large packets can be 200+ pages)
  python -m extract.pdf_extract --segment-dir output/mi --max-pages 40

  # Checkpoint: resume a run that was interrupted mid-way
  python -m extract.pdf_extract --segment-dir output/mi \\
      --checkpoint output/extract_checkpoint.json --skip-existing

  # Recommended full-pipeline run (safe for low-memory systems)
  python -m extract.pdf_extract --segment-dir output/mi \\
      --since-days 30 --skip-existing --delay 1.0 \\
      --max-pages 40 --global-max 200 \\
      --checkpoint output/extract_checkpoint.json
""",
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
                        help="Max PDFs per org (default: 50)")
    parser.add_argument("--skip-existing", dest="skip_existing",
                        action="store_true", default=False,
                        help="Skip records that already have extracted content")

    # Resource management flags
    parser.add_argument("--delay", type=float, default=0.5,
                        help="Seconds between PDF downloads (default: 0.5). "
                             "Increase to 1.5-2.0 on slow systems or to avoid rate limits.")
    parser.add_argument("--since-days", dest="since_days", type=int, default=None,
                        help="Only process records from meetings in the last N days. "
                             "Dramatically reduces scope for incremental runs. "
                             "Example: --since-days 30")
    parser.add_argument("--since-date", dest="since_date", default=None,
                        help="Only process records on or after YYYY-MM-DD. "
                             "Alternative to --since-days.")
    parser.add_argument("--global-max", dest="global_max", type=int, default=0,
                        help="Stop after this many total PDFs across all orgs "
                             "(0 = unlimited). Useful for test runs or low-memory systems.")
    parser.add_argument("--max-pages", dest="max_pages", type=int, default=0,
                        help="Cap pages processed per PDF (0 = unlimited). "
                             "40 pages covers most agendas/minutes; large packets "
                             "can be 200+ pages and consume significant memory.")
    parser.add_argument("--checkpoint", default=None,
                        help="Path to a JSON checkpoint file. Processed URLs are "
                             "written here so interrupted runs can resume where they "
                             "left off. Created if it does not exist.")

    args = parser.parse_args()

    # Resolve asset_types tuple
    _ALL_TYPES = ("minutes", "agenda", "packet", "notice", "document")
    if args.asset_type == "all":
        asset_types_filter = _ALL_TYPES
    else:
        asset_types_filter = (args.asset_type,)

    # Resolve since date
    since: Optional[str] = None
    if args.since_date:
        since = args.since_date
    elif args.since_days:
        from datetime import date, timedelta
        since = (date.today() - timedelta(days=args.since_days)).isoformat()
    if since:
        log.info("Date filter: only processing records on or after %s", since)

    # Load checkpoint
    checkpoint: Optional[dict] = None
    checkpoint_path: Optional[Path] = None
    if args.checkpoint:
        checkpoint_path = Path(args.checkpoint)
        if checkpoint_path.exists():
            try:
                data = json.loads(checkpoint_path.read_text())
                checkpoint = data.get("processed_urls", {})
                log.info("Checkpoint loaded: %d already-processed URLs", len(checkpoint))
            except Exception as exc:
                log.warning("Could not load checkpoint file: %s — starting fresh", exc)
                checkpoint = {}
        else:
            checkpoint = {}
            log.info("New checkpoint file will be created at %s", checkpoint_path)

    # Global budget
    global_budget: Optional[list] = [args.global_max] if args.global_max > 0 else None
    if global_budget:
        log.info("Global PDF budget: %d PDFs", args.global_max)

    def _save_checkpoint() -> None:
        if checkpoint_path is not None and checkpoint is not None:
            checkpoint_path.write_text(
                json.dumps({"processed_urls": checkpoint}, indent=2)
            )

    if args.url:
        atype = args.asset_type if args.asset_type != "all" else "minutes"
        result = extract_from_pdf(args.url, atype, max_pages=args.max_pages)
        if result:
            print(json.dumps(result, indent=2))
            return 0
        return 1

    if args.input:
        input_path = Path(args.input)
        output_path = Path(args.output) if args.output else None
        enrich_meetings_file(
            input_path, output_path,
            max_pdfs=args.max_pdfs,
            asset_types=asset_types_filter,
            skip_existing=args.skip_existing,
            delay=args.delay,
            since=since,
            checkpoint=checkpoint,
            global_budget=global_budget,
            max_pages=args.max_pages,
        )
        _save_checkpoint()
        return 0

    if args.segment_dir:
        segment_dir = Path(args.segment_dir)
        meetings_files = sorted(segment_dir.rglob("meetings.json"))
        log.info("Found %d meetings.json files to process", len(meetings_files))
        for i, meetings_file in enumerate(meetings_files, 1):
            # Stop early if global budget is exhausted
            if global_budget is not None and global_budget[0] <= 0:
                log.info("Global PDF budget exhausted after %d orgs — stopping", i - 1)
                break
            log.info("[%d/%d] Processing %s", i, len(meetings_files), meetings_file)
            enrich_meetings_file(
                meetings_file,
                max_pdfs=args.max_pdfs,
                asset_types=asset_types_filter,
                skip_existing=args.skip_existing,
                delay=args.delay,
                since=since,
                checkpoint=checkpoint,
                global_budget=global_budget,
                max_pages=args.max_pages,
            )
            # Save checkpoint after each org so crashes don't lose all progress
            _save_checkpoint()
        log.info("Segment-dir extraction complete.")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
