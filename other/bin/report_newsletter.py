"""
tools/report_newsletter.py
--------------------------
Story-forward LaTeX newsletter report for the debatable local news brand.

Unlike report_overview.py (analytics/charts), this produces a polished
editorial PDF: headlines, story summaries, source boxes, upcoming meetings
calendar, and a transparency scorecard — suitable as an email attachment
or internal briefing document.

Usage
-----
  python -m tools.report_newsletter --segment-dir output/mi --output reports/newsletter
  python -m tools.report_newsletter --segment-dir output/mi --since 2026-03-01 --output reports/newsletter
  python -m tools.report_newsletter --segment-dir output/mi --output reports/newsletter --no-compile

Outputs
-------
  reports/newsletter.tex       LaTeX source
  reports/newsletter.pdf       Compiled PDF (if pdflatex available)

Dependencies: pandas
"""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

log = logging.getLogger(__name__)


# ── LaTeX helpers ─────────────────────────────────────────────────────────────

def _esc(s: str) -> str:
    """Escape special LaTeX characters."""
    for old, new in [
        ("\\", r"\textbackslash{}"),
        ("&",  r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"),
        ("_",  r"\_"), ("{", r"\{"), ("}", r"\}"),
        ("~",  r"\textasciitilde{}"), ("^", r"\^{}"),
        ("\u2014", "---"), ("\u2013", "--"), ("\u2019", "'"),
        ("\u201c", "``"), ("\u201d", "''"), ("\u00a0", "~"),
    ]:
        s = s.replace(old, new)
    return s


def _fmt_date(d) -> str:
    if not d:
        return ""
    import pandas as pd
    if pd.isna(d):
        return ""
    try:
        return d.strftime("%-B %-d, %Y")
    except Exception:
        return str(d)[:10]


# ── Data loading ───────────────────────────────────────────────────────────────

def _load_df(segment_dir: Path):
    import json, pandas as pd
    rows = []
    for f in sorted(segment_dir.glob("*/*/meetings.json")):
        level = f.parts[-3]
        try:
            recs = json.loads(f.read_text())
        except Exception:
            continue
        for r in recs:
            r.setdefault("level", level)
            rows.append(r)
    if not rows:
        raise ValueError(f"No records found in {segment_dir}")
    df = pd.DataFrame(rows)
    df["meeting_date"] = pd.to_datetime(df["meeting_date"], errors="coerce")
    df["tags"] = df["tags"].apply(lambda t: t if isinstance(t, list) else [])
    df["extracted"] = df.get("extracted", None)
    return df


_TAG_SCORES: dict[str, int] = {
    "data-center": 12, "moratorium": 10, "ai": 9,
    "tax-abatement": 7, "ordinance": 6, "energy": 5, "broadband": 5,
    "environment": 4, "budget": 4, "housing": 3, "development": 3,
    "public-hearing": 2, "zoning": 2, "public-safety": 2,
}

_CATEGORIES: list[tuple[str, list[str]]] = [
    ("Tech \\& Data Policy",       ["data-center", "moratorium", "ai"]),
    ("Development \\& Economic",   ["tax-abatement", "development", "dda"]),
    ("Infrastructure",             ["broadband", "energy", "roads"]),
    ("Budget \\& Finance",         ["budget", "ordinance"]),
    ("Planning Actions",           ["planning-commission", "zba", "zoning"]),
    ("Public Safety",              ["public-safety"]),
    ("Schools",                    ["school-board"]),
    ("Housing",                    ["housing"]),
]


def _score_row(row) -> int:
    tags = set(row.get("tags") or [])
    score = sum(v for t, v in _TAG_SCORES.items() if t in tags)
    ex = row.get("extracted") or {}
    if isinstance(ex, dict):
        if ex.get("cases"):          score += 5
        if ex.get("vote_records"):   score += 3
        if ex.get("dollar_amounts"): score += 2
        if ex.get("public_comments"):
            score += min(len(ex["public_comments"]), 4)
    return score


def _primary_tag(tags: list) -> str:
    for t in ["data-center", "moratorium", "ai", "tax-abatement", "ordinance",
              "broadband", "energy", "budget", "housing", "development"]:
        if t in tags:
            return t
    return tags[0] if tags else ""


def _row_category(tags: list) -> str:
    tag_set = set(tags)
    for cat, cat_tags in _CATEGORIES:
        if any(t in tag_set for t in cat_tags):
            return cat
    return "General"


# ── Story card LaTeX ───────────────────────────────────────────────────────────

def _story_card_tex(row: dict, score: int) -> list[str]:
    """Return lines of LaTeX for one story card."""
    place = _esc(str(row.get("place") or ""))
    body  = _esc(str(row.get("body_name") or ""))
    d     = _fmt_date(row.get("meeting_date"))
    atype = str(row.get("asset_type") or "").capitalize()
    tags  = row.get("tags") or []
    url   = str(row.get("url") or "")
    ex    = row.get("extracted") or {}

    primary = _primary_tag(tags)
    tag_list = ", ".join(_esc(t) for t in tags[:6])

    lines = [
        r"\begin{tcolorbox}[storycard]",
        r"\begin{minipage}[t]{0.68\textwidth}",
        rf"{{\storyplace {place}}} \quad {{\storybody {body}}}\\",
        rf"{{\small\color{{ocgray}} {atype} \textbullet\ {d} \textbullet\ score {score}}}",
        r"\end{minipage}%",
        r"\hfill",
        r"\begin{minipage}[t]{0.30\textwidth}\raggedleft",
        rf"{{\tiny\color{{ocgray}} {tag_list}}}",
        r"\end{minipage}",
    ]

    # Extracted content
    if isinstance(ex, dict):
        cases = ex.get("cases") or []
        for case in cases[:2]:
            parts = []
            if case.get("applicant"):
                parts.append(r"\textbf{" + _esc(case["applicant"]) + "}")
            if case.get("address"):
                parts.append(_esc(case["address"]))
            if case.get("case_number"):
                parts.append(r"\textit{Case \#" + _esc(case["case_number"]) + "}")
            if case.get("requested_action"):
                parts.append(_esc(case["requested_action"][:180]))
            if parts:
                lines.append(r"\medskip")
                lines.append(r"\noindent $\triangleright$ " + "  ---  ".join(parts))

        dollars = ex.get("dollar_amounts") or []
        if dollars:
            amt_strs = [_esc(a["amount"]) for a in dollars[:4] if a.get("amount")]
            if amt_strs:
                lines.append(r"\medskip")
                lines.append(r"\noindent \textbf{Key figures:} " + "  $|$  ".join(amt_strs))

        votes = ex.get("vote_records") or []
        for v in votes[:1]:
            parts = []
            if v.get("result"):
                parts.append(r"\textbf{" + _esc(v["result"]) + "}")
            y, n = v.get("yeas"), v.get("nays")
            if y is not None and n is not None:
                parts.append(f"{y}--{n}")
            if v.get("mover"):
                parts.append(r"moved by " + _esc(v["mover"]))
            if parts:
                lines.append(r"\medskip")
                lines.append(r"\noindent \textbf{Vote:} " + "  ".join(parts))

        comments = ex.get("public_comments") or []
        if comments:
            opp = sum(1 for c in comments if c.get("sentiment") == "opposed")
            sup = sum(1 for c in comments if c.get("sentiment") == "support")
            ctext = f"{len(comments)} residents commented"
            if sup or opp:
                parts = []
                if sup: parts.append(f"{sup} in favor")
                if opp: parts.append(f"{opp} opposed")
                ctext += " (" + ", ".join(parts) + ")"
            lines.append(r"\medskip")
            lines.append(r"\noindent \textbf{Public comment:} " + _esc(ctext))

    # Source link
    lines.append(r"\medskip")
    if url:
        lines.append(r"\noindent {\small\color{ocblue} \url{" + url[:100] + r"}}")

    lines.append(r"\end{tcolorbox}")
    return lines


# ── Upcoming meetings table ────────────────────────────────────────────────────

def _upcoming_tex(df, within_days: int = 7) -> list[str]:
    import pandas as pd
    today = date.today()
    cutoff = today + timedelta(days=within_days)
    today_ts = pd.Timestamp(today)
    cutoff_ts = pd.Timestamp(cutoff)

    upcoming = df[
        (df["meeting_date"] >= today_ts) &
        (df["meeting_date"] <= cutoff_ts) &
        (df["asset_type"].isin(["agenda", "packet"]))
    ].sort_values("meeting_date")

    if upcoming.empty:
        return [r"\textit{No meetings with published agendas in the next 7 days.}"]

    lines = [
        r"\begin{center}",
        r"\begin{tabular}{lll}",
        r"\toprule",
        r"\textbf{Date} & \textbf{Body} & \textbf{Type} \\",
        r"\midrule",
    ]
    for _, row in upcoming.head(12).iterrows():
        d = _fmt_date(row["meeting_date"])
        body = _esc(str(row.get("body_name") or "")[:55])
        atype = str(row.get("asset_type") or "").capitalize()
        lines.append(rf"{d} & {body} & {atype} \\")

    lines += [r"\bottomrule", r"\end{tabular}", r"\end{center}"]
    return lines


# ── Transparency scorecard ─────────────────────────────────────────────────────

def _transparency_tex(df) -> list[str]:
    import pandas as pd
    cutoff = pd.Timestamp(date.today() - timedelta(days=90))
    recent = df[df["meeting_date"] >= cutoff]

    agenda_orgs = set(recent[recent["asset_type"] == "agenda"]["org_slug"])
    minutes_orgs = set(recent[recent["asset_type"] == "minutes"]["org_slug"])
    gaps = sorted(agenda_orgs - minutes_orgs)

    if not gaps:
        return [r"\textit{All active bodies have published minutes in the last 90 days.}"]

    lines = [
        rf"\textit{{{len(gaps)} organization(s) published agendas but no minutes in the last 90 days:}}",
        r"\medskip",
        r"\begin{center}",
        r"\begin{tabular}{ll}",
        r"\toprule",
        r"\textbf{Organization} & \textbf{Status} \\",
        r"\midrule",
    ]
    for slug in gaps[:12]:
        lines.append(rf"\texttt{{{_esc(slug)}}} & No minutes (90 days) \\")

    lines += [r"\bottomrule", r"\end{tabular}", r"\end{center}"]
    return lines


# ── Main LaTeX document ────────────────────────────────────────────────────────

def generate_latex(df, output_tex: Path, since: str = None, title: str = None) -> None:
    import pandas as pd

    if since:
        df = df[df["meeting_date"] >= since]

    # Score and sort
    df = df.copy()
    df["_score"] = df.apply(_score_row, axis=1)
    df = df[df["_score"] >= 2].sort_values("_score", ascending=False)

    today_str = date.today().strftime("%B %-d, %Y")
    display_title = title or f"West Michigan Civic Intelligence"
    period_str = f"Period ending {today_str}" + (f" (since {since})" if since else "")

    lines = [
        r"\documentclass[10pt,letterpaper]{article}",
        r"\usepackage[margin=0.85in,top=0.75in,bottom=0.75in]{geometry}",
        r"\usepackage{hyperref}",
        r"\usepackage{booktabs}",
        r"\usepackage{graphicx}",
        r"\usepackage{titlesec}",
        r"\usepackage{parskip}",
        r"\usepackage{xcolor}",
        r"\usepackage{fancyhdr}",
        r"\usepackage[protrusion=true,expansion=false]{microtype}",
        r"\usepackage{multicol}",
        r"\usepackage{tcolorbox}",
        r"\usepackage{url}",
        r"\usepackage{enumitem}",
        r"\tcbuselibrary{skins,breakable}",
        "",
        r"\definecolor{ocblue}{RGB}{30,80,160}",
        r"\definecolor{ocnavy}{RGB}{20,40,100}",
        r"\definecolor{ocgray}{RGB}{100,110,130}",
        r"\definecolor{oclight}{RGB}{240,244,252}",
        r"\definecolor{ocaccent}{RGB}{200,60,40}",
        "",
        r"\tcbset{storycard/.style={",
        r"    enhanced, breakable,",
        r"    colback=oclight, colframe=ocblue!40,",
        r"    boxrule=0.5pt, arc=4pt,",
        r"    left=8pt, right=8pt, top=6pt, bottom=6pt,",
        r"    fontupper=\small,",
        r"    before upper={\parindent=0pt},",
        r"    before skip=6pt, after skip=6pt",
        r"}}",
        "",
        r"\newcommand{\storyplace}{\bfseries\large\color{ocnavy}}",
        r"\newcommand{\storybody}{\normalfont\normalsize\color{ocgray}}",
        "",
        r"\titleformat{\section}{\large\bfseries\color{ocblue}}{}{0em}{}[\vspace{-4pt}\rule{\linewidth}{1.5pt}\vspace{4pt}]",
        r"\titleformat{\subsection}{\normalsize\bfseries\color{ocnavy}}{}{0em}{}",
        r"\setlist[itemize]{noitemsep, topsep=2pt}",
        "",
        r"\pagestyle{fancy}",
        r"\fancyhf{}",
        r"\rhead{\small\color{ocgray} debatable / opencommunityproject.org}",
        r"\lhead{\small\color{ocgray}\textit{West Michigan Civic Briefing}}",
        r"\cfoot{\small\color{ocgray}\thepage}",
        r"\renewcommand{\headrulewidth}{0.3pt}",
        r"\hypersetup{colorlinks=true,linkcolor=ocnavy,urlcolor=ocblue}",
        "",
        r"\begin{document}",
        "",
        # Masthead
        r"\begin{center}",
        r"{\fontsize{32}{36}\selectfont\bfseries\color{ocnavy} debatable}\\[4pt]",
        rf"{{\large\color{{ocgray}} {_esc(display_title)}}}\\[3pt]",
        rf"{{\small\color{{ocgray}} {_esc(period_str)}}}",
        r"\end{center}",
        r"\rule{\linewidth}{1.5pt}",
        r"\vspace{4pt}",
        "",
    ]

    # Summary stats box
    total = len(df)
    orgs  = df["org_slug"].nunique() if total > 0 else 0
    enriched = df["extracted"].notna().sum() if total > 0 else 0

    lines += [
        r"\begin{tcolorbox}[colback=ocnavy!8,colframe=ocnavy!30,arc=4pt,",
        r"    left=10pt,right=10pt,top=6pt,bottom=6pt,boxrule=0.5pt]",
        r"\begin{tabular}{llll}",
        rf"\textbf{{Notable items:}} {total} & "
        rf"\textbf{{Organizations:}} {orgs} & "
        rf"\textbf{{PDF-enriched:}} {enriched} & "
        rf"\textbf{{Generated:}} {_esc(today_str)} \\",
        r"\end{tabular}",
        r"\end{tcolorbox}",
        r"\vspace{6pt}",
        "",
    ]

    # Story sections grouped by category
    by_cat: dict[str, list] = {}
    for _, row in df.iterrows():
        cat = _row_category(row.get("tags") or [])
        by_cat.setdefault(cat, []).append(row)

    # Sort categories by max score
    sorted_cats = sorted(by_cat.items(),
                         key=lambda x: -max(r["_score"] for r in x[1]))

    for cat, cat_rows in sorted_cats:
        lines.append(rf"\section{{{cat}}}")
        for row in cat_rows[:6]:
            lines.extend(_story_card_tex(dict(row), int(row["_score"])))
        lines.append("")

    # Upcoming meetings
    lines += [
        r"\section{Upcoming Meetings}",
        r"\textit{Meetings with published agendas or packets in the next 7 days:}",
        r"\medskip",
    ]
    lines.extend(_upcoming_tex(df))
    lines.append("")

    # Transparency scorecard
    lines += [
        r"\section{Transparency Watch}",
    ]
    lines.extend(_transparency_tex(df))
    lines.append("")

    lines += [r"\end{document}"]

    output_tex.write_text("\n".join(lines), encoding="utf-8")
    log.info("Newsletter LaTeX → %s", output_tex)


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> int:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    parser = argparse.ArgumentParser(
        description="OpenCommunity newsletter PDF report",
    )
    parser.add_argument("--segment-dir", dest="segment_dir", required=True)
    parser.add_argument("--output", required=True,
                        help="Output base path (e.g. reports/newsletter)")
    parser.add_argument("--since", help="Only include records on/after YYYY-MM-DD")
    parser.add_argument("--title", help="Custom title (default: West Michigan Civic Intelligence)")
    parser.add_argument("--no-compile", dest="no_compile", action="store_true",
                        help="Write .tex only, do not run pdflatex")
    args = parser.parse_args()

    sys.path.insert(0, str(Path(__file__).parent.parent))

    output_base = Path(args.output)
    output_base.parent.mkdir(parents=True, exist_ok=True)
    output_tex = output_base.with_suffix(".tex")

    log.info("Loading data from %s", args.segment_dir)
    df = _load_df(Path(args.segment_dir))
    log.info("Loaded %d records", len(df))

    generate_latex(df, output_tex, since=args.since, title=args.title)

    if not args.no_compile:
        if subprocess.run(["which", "pdflatex"], capture_output=True).returncode != 0:
            log.warning("pdflatex not found — .tex written, compile with: pdflatex %s", output_tex)
        else:
            log.info("Compiling PDF...")
            result = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-output-directory",
                 str(output_base.parent.resolve()), output_tex.name],
                capture_output=True, text=True,
                cwd=str(output_base.parent.resolve()),
            )
            # Run twice for cross-refs
            if result.returncode == 0:
                subprocess.run(
                    ["pdflatex", "-interaction=nonstopmode", "-output-directory",
                     str(output_base.parent.resolve()), output_tex.name],
                    capture_output=True, cwd=str(output_base.parent.resolve()),
                )
                log.info("PDF → %s", output_base.with_suffix(".pdf"))
            else:
                log.error("pdflatex failed:\n%s", result.stdout[-2000:])

    return 0


if __name__ == "__main__":
    sys.exit(main())
