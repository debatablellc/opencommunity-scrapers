"""
tools/foia.py
--------------
Michigan FOIA request letter generator for OpenCommunity transparency gaps.

Takes bodies with transparency issues (Grade F, missing minutes, special
meetings without minutes) and generates ready-to-send FOIA request letters
citing the Michigan Freedom of Information Act (MCL 15.231 et seq.) and
the Michigan Open Meetings Act (MCL 15.261 et seq.).

Letters are pre-populated with:
  - Specific meeting dates and document types being requested
  - Statutory citations for records request and response deadlines
  - Requestor-editable fields in [BRACKETS]
  - Response deadline calculation (5 business days under Michigan FOIA)
  - Optional fee waiver language for journalism/public interest

Output formats
--------------
  text  : plain text letters, one per body (easy to email)
  html  : styled HTML with print CSS, one card per body

Usage
-----
  # Letters for ALL Grade-F bodies (auto-detected)
  python -m tools.foia --segment-dir output/mi

  # Letter for a specific org
  python -m tools.foia --segment-dir output/mi --org cascade-township-mi

  # All Grade F bodies — HTML output for printing
  python -m tools.foia --segment-dir output/mi --format html --output reports/foia.html

  # Save as individual text files (one per org)
  python -m tools.foia --segment-dir output/mi --format text --split-files --output-dir reports/foia_letters/

  # Include fee waiver language (for press/journalism)
  python -m tools.foia --segment-dir output/mi --fee-waiver --requestor-type journalist

Dependencies: stdlib only
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator, Optional

log = logging.getLogger(__name__)

SPECIAL_RE = re.compile(r"\bspecial\b", re.I)

# Michigan FOIA response deadline: 5 business days to respond
FOIA_RESPONSE_DAYS = 5
# MCL citations
MCL_FOIA = "MCL 15.231 et seq."
MCL_OMA = "MCL 15.261 et seq."


# ── Data loading ───────────────────────────────────────────────────────────

def _iter_records(segment_dir: Path) -> Iterator[dict]:
    for p in segment_dir.rglob("meetings.json"):
        try:
            with open(p) as f:
                data = json.load(f)
            if isinstance(data, list):
                yield from data
        except Exception:
            pass


def _load_registry() -> dict[str, dict]:
    """Load org metadata from registry YAML if available."""
    registry: dict[str, dict] = {}
    try:
        registry_path = Path(__file__).parent.parent / "registry" / "michigan.yaml"
        if not registry_path.exists():
            return registry
        import re as _re
        text = registry_path.read_text()
        # Simple YAML parser for the org_slug + name + contact fields
        current: dict = {}
        for line in text.splitlines():
            m = _re.match(r"^- org_slug:\s*(.+)", line)
            if m:
                if current:
                    registry[current.get("org_slug", "")] = current
                current = {"org_slug": m.group(1).strip().strip("'")}
            for field in ("name", "place", "state", "clerk_email", "clerk_phone", "address"):
                m2 = _re.match(rf"^\s+{field}:\s*(.+)", line)
                if m2:
                    current[field] = m2.group(1).strip().strip("'\"")
        if current:
            registry[current.get("org_slug", "")] = current
    except Exception as e:
        log.debug(f"Registry load failed: {e}")
    return registry


# ── Transparency gap finder ────────────────────────────────────────────────

def _find_gaps(segment_dir: Path, org_slug_filter: Optional[str] = None) -> list[dict]:
    """
    Return list of bodies with transparency gaps:
      - grade F (never published minutes or <30% coverage)
      - has meetings with agendas but no minutes (open_meetings > 0)
      - has special meetings without minutes
    """
    MIN_AGE = 45
    cutoff = (date.today() - timedelta(days=MIN_AGE)).isoformat()

    by_body: dict[tuple, dict] = defaultdict(lambda: {
        "agendas": [], "minutes": [], "special_no_min": [],
        "place": "", "level": "", "body_name": "", "org_slug": "",
    })

    for r in _iter_records(segment_dir):
        slug = r.get("org_slug", "")
        if org_slug_filter and slug != org_slug_filter:
            continue
        key = (slug, r.get("body_name", ""))
        atype = (r.get("asset_type") or "").lower()
        mdate = r.get("meeting_date", "")
        title = r.get("title", "") or ""
        by_body[key]["org_slug"] = slug
        by_body[key]["body_name"] = r.get("body_name", "")
        by_body[key]["place"] = r.get("place", "")
        by_body[key]["level"] = r.get("level", "")
        if atype in ("agenda", "packet", "notice") and mdate:
            by_body[key]["agendas"].append(mdate)
            if mdate < cutoff and SPECIAL_RE.search(title):
                by_body[key]["special_no_min"].append(mdate)
        elif atype == "minutes" and mdate:
            by_body[key]["minutes"].append(mdate)

    gaps = []
    for key, d in by_body.items():
        agendas = sorted(set(d["agendas"]))
        minutes = set(d["minutes"])
        if not agendas:
            continue
        open_meetings = [dt for dt in agendas if dt < cutoff and dt not in minutes]
        coverage = len(minutes) / len(agendas) if agendas else 0
        if coverage < 0.30 or len(open_meetings) >= 2:
            gaps.append({
                "org_slug": d["org_slug"],
                "body_name": d["body_name"],
                "place": d["place"],
                "level": d["level"],
                "agendas": agendas,
                "minutes_dates": sorted(minutes),
                "open_meetings": sorted(open_meetings),
                "special_no_min": sorted(set(d["special_no_min"]) - minutes),
                "coverage": coverage,
                "grade": "F" if coverage < 0.30 else "D",
                "first_gap": min(open_meetings) if open_meetings else agendas[0],
                "days_gap": (date.today() - date.fromisoformat(min(open_meetings))).days
                             if open_meetings else 0,
            })

    gaps.sort(key=lambda x: (-len(x["open_meetings"]), x["org_slug"]))
    return gaps


# ── Letter generation ──────────────────────────────────────────────────────

def _business_days_out(n: int) -> str:
    """Return date n business days from today as string."""
    d = date.today()
    added = 0
    while added < n:
        d += timedelta(days=1)
        if d.weekday() < 5:  # Mon–Fri
            added += 1
    return d.strftime("%B %-d, %Y")


def _format_date_list(dates: list[str]) -> str:
    formatted = []
    for d in dates:
        try:
            formatted.append(datetime.strptime(d, "%Y-%m-%d").strftime("%B %-d, %Y"))
        except Exception:
            formatted.append(d)
    return "; ".join(formatted)


def _make_letter(
    gap: dict,
    registry: dict[str, dict],
    requestor_type: str = "journalist",
    fee_waiver: bool = True,
    requestor_name: str = "[YOUR NAME]",
    requestor_org: str = "debatable",
    requestor_email: str = "[YOUR EMAIL]",
    requestor_address: str = "[YOUR ADDRESS]",
) -> str:
    org_slug = gap["org_slug"]
    body_name = gap["body_name"]
    place = gap["place"]
    open_meetings = gap["open_meetings"]
    special = gap["special_no_min"]

    reg = registry.get(org_slug, {})
    clerk_name = "[FOIA Coordinator / City Clerk]"
    org_name = reg.get("name", body_name)
    clerk_address = reg.get("address", f"[Address of {org_name}]")
    clerk_email = reg.get("clerk_email", "")

    today_fmt = date.today().strftime("%B %-d, %Y")
    deadline = _business_days_out(FOIA_RESPONSE_DAYS)

    # Build the specific documents requested
    requests = []
    if open_meetings:
        requests.append(
            f"1. The approved meeting minutes for the following {body_name} meetings:\n"
            + "".join(f"       - {_format_date_list([d])}\n" for d in open_meetings[:20])
        )
    if special:
        requests.append(
            f"{'2' if requests else '1'}. The approved meeting minutes and agendas for the following "
            f"special meetings of the {body_name}:\n"
            + "".join(f"       - {_format_date_list([d])}\n" for d in special[:10])
        )
    requests.append(
        f"{'3' if len(requests) >= 2 else '2' if requests else '1'}. Any audio or video recordings "
        f"of the above-listed meetings, if maintained by {org_name}."
    )
    requests_text = "\n    ".join(requests)

    fee_waiver_para = ""
    if fee_waiver:
        if requestor_type == "journalist":
            fee_waiver_para = (
                f"\nFEE WAIVER REQUEST\n\n"
                f"I am a journalist with {requestor_org}, a news organization covering local government "
                f"in Michigan. The requested records will be used to inform the public about the activities "
                f"of their local government. Pursuant to {MCL_FOIA} Section 4(4), I respectfully request "
                f"that all fees be waived, as disclosure of these records is in the public interest and "
                f"will primarily benefit the general public, not a private interest.\n"
            )
        else:
            fee_waiver_para = (
                f"\nFEE WAIVER REQUEST\n\n"
                f"I request that all fees be waived on the grounds that disclosure of these records is in the "
                f"public interest and that the primary beneficiary of disclosure is the general public, not a "
                f"private interest, pursuant to {MCL_FOIA} Section 4(4).\n"
            )

    gap_days = gap.get("days_gap", 0)
    open_count = len(open_meetings)

    letter = f"""{today_fmt}

{clerk_name}
FOIA Coordinator
{org_name}
{clerk_address}
{"Via email: " + clerk_email if clerk_email else ""}

Re: Michigan Freedom of Information Act Request — {body_name} Meeting Minutes

Dear FOIA Coordinator:

Pursuant to the Michigan Freedom of Information Act ({MCL_FOIA}), I hereby request
copies of the following public records maintained by {org_name}:

    {requests_text}

BACKGROUND

Our review of publicly available information indicates that {body_name} has held
{open_count} meetings since {_format_date_list([open_meetings[0]]) if open_meetings else "at least " + str(gap_days) + " days ago"}
for which agendas were published but no approved minutes have been made publicly available.

Under the Michigan Open Meetings Act ({MCL_OMA}), the minutes of public meetings must
be available to the public within 8 business days after approval. The records requested
above appear to be overdue under this standard.
{fee_waiver_para}
RESPONSE DEADLINE AND FORMAT

Under {MCL_FOIA} Section 5, I understand that {org_name} has 5 business days to
respond to this request. I expect a response by {deadline}.

I request that responsive records be provided electronically in PDF or native format,
sent to {requestor_email}. If any records are withheld in whole or in part, please
provide a specific written explanation citing the applicable exemption under {MCL_FOIA}.

If you have questions, I can be reached at {requestor_email} or {requestor_address}.

Thank you for your prompt attention to this request.

Sincerely,

{requestor_name}
{requestor_org}
{requestor_email}
{requestor_address}

---
Legal basis: Michigan Freedom of Information Act, {MCL_FOIA}
Open Meetings Act compliance: {MCL_OMA}
Request date: {today_fmt}
Response due: {deadline}
Records requested for: {body_name}, {place}
Open meetings without minutes: {open_count}
"""
    return letter.strip()


# ── Formatters ─────────────────────────────────────────────────────────────

_HTML_CSS = """
@media print {
  .no-print { display: none; }
  .letter-card { break-after: page; border: none; box-shadow: none; }
  body { background: white; max-width: 100%; padding: 0; }
}
body { font-family: 'Times New Roman', Georgia, serif; background: #f0f2f5;
  max-width: 900px; margin: 0 auto; padding: 20px; }
h1 { font-family: -apple-system, sans-serif; color: #1e3a5f; }
.meta { font-family: -apple-system, sans-serif; color: #7f8c8d; font-size: 0.82rem; margin-bottom: 24px; }
.letter-card { background: white; border-radius: 8px; padding: 36px 48px;
  margin-bottom: 32px; box-shadow: 0 2px 8px rgba(0,0,0,.12); }
.letter-header { font-family: -apple-system, sans-serif; background: #1e3a5f;
  color: white; padding: 8px 16px; border-radius: 4px; margin-bottom: 20px;
  font-size: 0.82rem; }
pre { white-space: pre-wrap; font-family: 'Times New Roman', serif; font-size: 0.92rem;
  line-height: 1.7; margin: 0; }
.controls { font-family: -apple-system, sans-serif; margin-bottom: 20px; }
.btn { display: inline-block; padding: 8px 16px; background: #1e3a5f; color: white;
  border-radius: 4px; text-decoration: none; font-size: 0.84rem; cursor: pointer;
  border: none; margin-right: 8px; }
"""


def format_html(letters: list[tuple[dict, str]]) -> str:
    run_dt = datetime.now().strftime("%B %-d, %Y")
    cards = ""
    for gap, letter_text in letters:
        cards += f"""<div class="letter-card">
<div class="letter-header no-print">
  {gap['body_name']} · {gap['place']} · Grade {gap['grade']} ·
  {len(gap['open_meetings'])} open meetings
</div>
<pre>{letter_text}</pre>
</div>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>FOIA Letters — OpenCommunity / debatable</title>
<style>{_HTML_CSS}</style>
</head>
<body>
<h1 class="no-print">FOIA Request Letters</h1>
<div class="meta no-print">Generated {run_dt} · {len(letters)} letters · Edit [BRACKETS] before sending</div>
<div class="controls no-print">
  <button class="btn" onclick="window.print()">Print / Save as PDF</button>
</div>
{cards}
</body>
</html>"""


# ── CLI ────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Generate Michigan FOIA letters for transparency gaps")
    ap.add_argument("--segment-dir", required=True, type=Path)
    ap.add_argument("--org", type=str, help="Limit to a specific org_slug")
    ap.add_argument("--format", choices=["text", "html"], default="text")
    ap.add_argument("--output", type=Path, help="Output file (default: stdout)")
    ap.add_argument("--split-files", action="store_true",
                    help="Write one file per org (requires --output-dir)")
    ap.add_argument("--output-dir", type=Path, help="Directory for --split-files")
    ap.add_argument("--fee-waiver", action="store_true", default=True,
                    help="Include fee waiver language (default: True)")
    ap.add_argument("--no-fee-waiver", dest="fee_waiver", action="store_false")
    ap.add_argument("--requestor-type", choices=["journalist", "public"], default="journalist")
    ap.add_argument("--requestor-name", default="[YOUR NAME]")
    ap.add_argument("--requestor-org", default="debatable")
    ap.add_argument("--requestor-email", default="[YOUR EMAIL]")
    ap.add_argument("--requestor-address", default="[YOUR ADDRESS]")
    ap.add_argument("--min-open-meetings", type=int, default=1,
                    help="Minimum open meetings to generate a letter (default: 1)")
    ap.add_argument("--log-level", default="INFO")
    args = ap.parse_args()

    logging.basicConfig(level=args.log_level, format="%(levelname)s %(message)s")

    gaps = _find_gaps(args.segment_dir, org_slug_filter=args.org)
    gaps = [g for g in gaps if len(g["open_meetings"]) >= args.min_open_meetings]
    registry = _load_registry()

    log.info(f"Found {len(gaps)} bodies with transparency gaps")

    if not gaps:
        print("No transparency gaps found matching criteria.")
        return

    letter_kwargs = dict(
        registry=registry,
        requestor_type=args.requestor_type,
        fee_waiver=args.fee_waiver,
        requestor_name=args.requestor_name,
        requestor_org=args.requestor_org,
        requestor_email=args.requestor_email,
        requestor_address=args.requestor_address,
    )

    letters = [(gap, _make_letter(gap, **letter_kwargs)) for gap in gaps]

    if args.split_files:
        out_dir = args.output_dir or Path("reports/foia_letters")
        out_dir.mkdir(parents=True, exist_ok=True)
        for gap, text in letters:
            fname = out_dir / f"foia_{gap['org_slug']}_{gap['body_name'].replace(' ', '_').lower()}.txt"
            fname.write_text(text, encoding="utf-8")
        print(f"Wrote {len(letters)} FOIA letters to {out_dir}/")
        return

    if args.format == "html":
        output_text = format_html(letters)
    else:
        output_text = "\n\n" + ("=" * 72 + "\n\n").join(text for _, text in letters)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output_text, encoding="utf-8")
        print(f"FOIA letters → {args.output} ({len(letters)} letters)")
    else:
        print(output_text)


if __name__ == "__main__":
    main()
