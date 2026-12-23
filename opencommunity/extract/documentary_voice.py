"""Bounded, page-preserving documentary voice candidates for editorial review."""

from __future__ import annotations

import argparse
import json
import re
from itertools import islice
from pathlib import Path

_WORD = r"[A-Z][\w’'-]+"
_NAME = rf"{_WORD}(?: {_WORD}){{1,4}}"
_OFFICE = r"Supervisor|Chair(?:man|woman)?|Clerk|Commissioner|Trustee|Planner|Mayor|Administrator"
_EXPLICIT_OFFICIAL = rf"(?:The (?:Board|Clerk|Chair|Commission)|Town Administrator {_WORD}|(?:{_OFFICE}) {_WORD}(?: {_WORD}){{0,2}})"
_UNNAMED = r"Anonymous|Unnamed(?: speaker)?|A resident|Another resident"
_REPLY = re.compile(r"^(?:replied|responded|explained|clarified|reported|confirmed|agreed|acknowledged)\b")
_VERB = (
    r"asked|expressed|stated|said|questioned|raised|urged|requested|noted|suggested|presented|read|"
    r"replied|responded|explained|echoed|referenced|shared|spoke|inquired|clarified|reported|confirmed|agreed"
)
_QUALIFIER = r" \([^\n)]+\)|, [^,\n]{1,110},|, [^,\n]{1,100}| (?:of|from) [^,.\n]{1,90}"
_TURN = re.compile(
    rf"(?m)(?:^[ \t]*|(?<=[.!?])[ \t]+)(?:Community member )?(?P<label>"
    rf"The Board and Town Administrator {_WORD}|{_EXPLICIT_OFFICIAL}|{_UNNAMED}|"
    rf"{_NAME}|{_WORD}(?=,| (?:of|from) ))"
    rf"(?:{_QUALIFIER})?(?:[ \t]+[-–—][ \t]+|[ \t]*:[ \t]*|[ \t]+(?=(?:{_VERB})\b))"
)
_ANONYMOUS_NARRATIVE = re.compile(
    rf"^An (?:anonymous|additional IT professional)\b[^.!?]*?\b(?:{_VERB})\b", re.S
)
_OPEN_HEARING = re.compile(
    r"^(?:motion:.*\bto open|[\w .’'-]{1,90} opened) the public hearing\b", re.I
)
_EMBEDDED_REPLY = re.compile(
    r"\b(?:which\s+)?(?:(?:the|The) (?:Board|Clerk|Chair)|(?:Mr\.|Ms\.) [A-Z][\w’'-]+)"
    r"\s+(?:agreed|replied|responded|explained|confirmed|clarified|reported|advised)\b"
)
_QUOTE_TOKENS = re.compile(r'“[^”]*”|"[^"]*"')
_LETTER = re.compile(rf"\bread (?:a|the) letter from (?P<author>{_NAME})\b")
_RECEIPT = re.compile(rf"\breceived an? (?:emailed|written) public comment\s+submission from (?P<author>{_NAME})\b")
_OFFICIAL = re.compile(rf"(?:The Board and Town Administrator {_WORD}|{_EXPLICIT_OFFICIAL})")
_QUOTE = re.compile(r"^[“\"](?P<words>.+?)[”\"]\.?$", re.S)
_HEADING = re.compile(
    r"^(?:(?:\d+|[IVX]+)\s*[.)]?\s*)?(?:additional |general )?(?:public |citizen )"
    r"(?:comments?\b|hearing\b|input\b)[^.!?]*:?$", re.I
)
_STOP = re.compile(r"^\s*(?:\d+\s*[.)]?\s*)?(?:adjournment|new business|unfinished business|"
                   r"board communications|roll call|reports|inquiry of conflict of interest|approval of minutes)\b"
                   r"|\bclosed (?:the )?public (?:comment|hearing)\b", re.I)


def extract_page(text: str, *, page: int | None, source_url: str, meeting_date: str,
                 jurisdiction: str, section: str | None = None, body: str | None = None,
                 topic: str | None = None, written_author: str | None = None,
                 transcript_speaker: str | None = None, source_anchor: str | None = None) -> list[dict]:
    """Extract candidates from one physical PDF page or a reviewed slice of it.

    Supply section for continuation pages or a reviewed hearing excerpt.
    An authored attachment requires an editor-supplied author and exact slice.
    """
    if page is not None and page < 1:
        raise ValueError("page must be a one-based physical page")
    if page is None and not source_anchor:
        raise ValueError("a physical page or source anchor is required")
    candidates = []

    def append(start, end, attribution, representation, *, reader=None, reporter=None, words=None, flags=()):
        raw = text[start:end]
        start += len(raw) - len(raw.lstrip())
        end = start + len(raw.strip())
        passage = text[start:end]
        candidates.append({
            "source_url": source_url,
            "physical_page": page,
            "source_anchor": source_anchor or f"{source_url.split('#', 1)[0]}#page={page}",
            "meeting_date": meeting_date,
            "jurisdiction": jurisdiction,
            "body": body,
            "section": active,
            "source_passage": passage,
            "input_span": [start, end],
            "attribution": attribution,
            "reader": reader,
            "reporting_official": reporter,
            "representation": representation,
            "quoted_words": words,
            "topic": topic,
            "attribution_confidence": (
                "unnamed" if not attribution else
                "partial_label" if " " not in attribution else "named_in_source"
            ),
            "identity_status": "unresolved",
            "extraction_method": "documentary_page_rules_v2",
            "review_flags": list(flags),
            "review_status": "pending",
        })

    active = section
    if written_author and transcript_speaker:
        raise ValueError("select one reviewer-supplied attribution mode")
    if transcript_speaker:
        if not section or not text.strip():
            raise ValueError("transcript excerpts need a reviewed section and text slice")
        append(0, len(text), transcript_speaker, "reviewed_transcript_excerpt", words=text.strip())
        candidates[-1]["attribution_confidence"] = "reviewer_supplied"
        return candidates
    if written_author:
        if not section or not text.strip():
            raise ValueError("written submissions need a reviewed section and text slice")
        append(0, len(text), written_author, "original_written_submission")
        candidates[-1]["attribution_confidence"] = "reviewer_supplied"
        return candidates

    def flush():
        if not lines:
            return
        base = lines[0][0]
        block = text[base:lines[-1][1]]
        if _ANONYMOUS_NARRATIVE.match(block.strip()):
            append(base, base + len(block), None, "official_summary")
            lines.clear()
            return
        # Quoted speech may contain another named sentence. Keep its author
        # with the surrounding source turn instead of promoting it to a speaker.
        quoted_ranges = [match.span() for match in _QUOTE_TOKENS.finditer(block)]
        turns = [
            match for match in _TURN.finditer(block)
            if not any(start <= match.start("label") < end for start, end in quoted_ranges)
        ]
        for index, match in enumerate(turns):
            stop = turns[index + 1].start() if index + 1 < len(turns) else len(block)
            span = (base + match.start(), base + stop)
            remainder = block[match.end():stop].strip()
            if not remainder:
                continue
            label = match["label"]
            flags = ["possible_embedded_reply"] if _EMBEDDED_REPLY.search(remainder) else []
            if re.fullmatch(_UNNAMED, label):
                append(*span, None, "official_summary", flags=flags)
            elif receipt := _RECEIPT.search(remainder):
                append(*span, receipt["author"], "correspondence_receipt", reporter=label)
            elif letter := _LETTER.search(remainder):
                append(*span, letter["author"], "letter_read_summary", reader=label)
            elif _OFFICIAL.fullmatch(label):
                if _REPLY.match(remainder):
                    append(*span, label, "official_response", flags=flags)
            elif quote := _QUOTE.fullmatch(remainder):
                append(*span, label, "direct_quotation_in_record", words=quote["words"])
            else:
                append(*span, label, "official_summary", flags=flags)
        lines.clear()

    lines = []
    paragraph_break = False
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        line_start = offset
        offset += len(raw_line)
        line = raw_line.rstrip("\r\n")
        stripped = line.strip()
        if _OPEN_HEARING.search(stripped):
            flush()
            active = "Public hearing"
        elif _HEADING.fullmatch(stripped):
            flush()
            active = stripped
        elif _STOP.search(stripped) or re.fullmatch(r"Page \d+ of \d+", stripped, re.I):
            flush()
            active = None
        elif active and stripped:
            if paragraph_break and lines:
                # PDF layout can insert a blank line inside a wrapped sentence.
                previous_complete = text[lines[-1][0]:lines[-1][1]].rstrip().endswith((".", "!", "?", "”", '"'))
                if previous_complete or _TURN.match(line) or _ANONYMOUS_NARRATIVE.match(stripped):
                    flush()
            lines.append((line_start, line_start + len(line)))
            paragraph_break = False
        elif lines:
            paragraph_break = True
    flush()
    return candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="Local government PDF")
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--meeting-date", required=True)
    parser.add_argument("--jurisdiction", required=True)
    parser.add_argument("--body")
    parser.add_argument("--topic")
    parser.add_argument("--section", help="Reviewed section for a selected continuation page")
    parser.add_argument("--first-page", required=True, type=int)
    parser.add_argument("--last-page", required=True, type=int)
    parser.add_argument("--written-author", help="Reviewed author of an exact line slice")
    parser.add_argument("--transcript-speaker", help="Reviewed speaker of an exact verbatim line slice")
    parser.add_argument("--first-line", type=int, help="First line in the PDF text extraction, one-based")
    parser.add_argument("--last-line", type=int, help="Last line in the PDF text extraction, inclusive")
    args = parser.parse_args()
    if not 1 <= args.first_page <= args.last_page or args.last_page - args.first_page >= 10:
        parser.error("select an explicit range of one to ten physical pages")
    if args.section and args.first_page != args.last_page:
        parser.error("--section applies to a single reviewed page")
    if args.written_author and args.transcript_speaker:
        parser.error("select a written author or a transcript speaker")
    if args.first_line is not None or args.last_line is not None:
        if not (args.first_page == args.last_page and args.first_line and args.last_line
                and 1 <= args.first_line <= args.last_line):
            parser.error("line bounds must be positive and ordered on one selected page")
    if (args.written_author or args.transcript_speaker) and not (args.section and args.first_line):
        parser.error("reviewer-supplied attribution needs --section and explicit line bounds")
    import pdfplumber

    results = []
    no_text_pages = []
    with pdfplumber.open(args.pdf) as pdf:
        if args.last_page > len(pdf.pages):
            parser.error("selected page range exceeds the PDF")
        pages = islice(pdf.pages, args.first_page - 1, args.last_page)
        for number, pdf_page in enumerate(pages, start=args.first_page):
            text = pdf_page.extract_text(layout=True) or ""
            if args.first_line:
                lines = text.splitlines()
                if args.last_line > len(lines):
                    parser.error("selected line range exceeds extracted text")
                text = "\n".join(lines[args.first_line - 1:args.last_line])
            if not text.strip():
                no_text_pages.append(number)
            results.extend(extract_page(
                text, page=number, source_url=args.source_url, meeting_date=args.meeting_date,
                jurisdiction=args.jurisdiction, body=args.body, section=args.section, topic=args.topic,
                written_author=args.written_author, transcript_speaker=args.transcript_speaker,
            ))
    print(json.dumps({"candidates": results, "no_text_pages": no_text_pages}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
