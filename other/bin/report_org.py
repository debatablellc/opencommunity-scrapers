"""
tools/report_org.py
--------------------
Per-organization deep-dive report.

Generates a LaTeX report (compiles to PDF if pdflatex available) for a single
org_slug, showing:
  - Meeting activity timeline
  - Document type breakdown
  - Tag profile vs. system baseline
  - Body composition (which sub-bodies have records)
  - Recent activity feed (last 30 records)
  - Extracted content summary (votes, comments, cases if available)
  - Notable records by TF-IDF specificity

Usage
-----
  python -m tools.report_org --slug ada-township-mi --segment-dir output/mi --output reports/ada-township
  python -m tools.report_org --slug grandville-mi --segment-dir output/mi --output reports/grandville
  python -m tools.report_org --slug barry-county-mi --segment-dir output/mi --output reports/barry-county --since 2023-01-01

Outputs
-------
  reports/{slug}.tex          LaTeX source
  reports/{slug}_figs/        Matplotlib figures
  reports/{slug}.pdf          Compiled PDF (if pdflatex available)

Dependencies: pandas, numpy, matplotlib, scikit-learn
"""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

log = logging.getLogger(__name__)


# ── Figures ───────────────────────────────────────────────────────────────────

def _savefig(fig, path: Path, dpi: int = 150) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def fig_activity_timeline(org_df: pd.DataFrame, output_path: Path) -> None:
    """Monthly record count bar chart for this org, colored by asset type."""
    dated = org_df.dropna(subset=["meeting_date"]).copy()
    dated["month"] = dated["meeting_date"].dt.to_period("M").dt.to_timestamp()

    asset_colors = {
        "agenda":   "#1e50a0",
        "minutes":  "#30a050",
        "packet":   "#e0a020",
        "notice":   "#c04080",
        "document": "#8040c0",
    }

    monthly = dated.groupby(["month", "asset_type"]).size().unstack(fill_value=0)
    asset_types = [a for a in ["agenda", "minutes", "packet", "notice", "document"]
                   if a in monthly.columns]

    fig, ax = plt.subplots(figsize=(12, 3.5))
    bottom = np.zeros(len(monthly))
    for atype in asset_types:
        vals = monthly.get(atype, pd.Series(0, index=monthly.index)).values
        ax.bar(range(len(monthly)), vals, bottom=bottom,
               color=asset_colors.get(atype, "#888"), label=atype, width=0.85, alpha=0.9)
        bottom += vals

    months = monthly.index.tolist()
    year_ticks = [i for i, m in enumerate(months) if m.month == 1]
    ax.set_xticks(year_ticks)
    ax.set_xticklabels([m.year for m in [months[i] for i in year_ticks]], fontsize=9)
    ax.set_xlim(-0.5, len(monthly) - 0.5)
    ax.set_ylabel("Records / month")
    ax.legend(loc="upper left", fontsize=8, framealpha=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_title("Meeting Records by Month", fontweight="bold")
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_body_breakdown(org_df: pd.DataFrame, output_path: Path) -> None:
    """Horizontal bar chart: records per body_name."""
    by_body = org_df["body_name"].value_counts().head(15)

    fig, ax = plt.subplots(figsize=(8, max(3, len(by_body) * 0.45)))
    bars = ax.barh(range(len(by_body)), by_body.values, color="#1e50a0", alpha=0.85)
    ax.set_yticks(range(len(by_body)))
    ax.set_yticklabels(by_body.index, fontsize=9)
    ax.invert_yaxis()

    for bar, val in zip(bars, by_body.values):
        ax.text(bar.get_width() + max(by_body.values) * 0.01,
                bar.get_y() + bar.get_height() / 2,
                f"{val:,}", va="center", ha="left", fontsize=8)

    ax.set_xlabel("Records")
    ax.set_title("Records by Sub-body", fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_tag_profile(org_df: pd.DataFrame, sys_df: pd.DataFrame, output_path: Path) -> None:
    """Bar chart comparing this org's tag profile vs. system baseline."""
    from collections import Counter

    def tag_rates(df):
        counts = Counter(t for tags in df["tags"] for t in tags)
        total = len(df)
        return {t: c / total for t, c in counts.items()} if total else {}

    org_rates = tag_rates(org_df)
    sys_rates = tag_rates(sys_df)

    # Show top tags by org rate, excluding asset-type tags
    skip_tags = {"agenda", "minutes", "packet", "notice", "document"}
    top_tags = sorted(
        [t for t in org_rates if t not in skip_tags],
        key=lambda t: org_rates[t],
        reverse=True,
    )[:15]

    if not top_tags:
        return

    x = np.arange(len(top_tags))
    width = 0.35
    org_vals = [org_rates.get(t, 0) * 100 for t in top_tags]
    sys_vals = [sys_rates.get(t, 0) * 100 for t in top_tags]

    fig, ax = plt.subplots(figsize=(10, 4))
    ax.bar(x - width/2, org_vals, width, label="This org", color="#1e50a0", alpha=0.85)
    ax.bar(x + width/2, sys_vals, width, label="System average", color="#aaaaaa", alpha=0.75)

    ax.set_xticks(x)
    ax.set_xticklabels(top_tags, rotation=40, ha="right", fontsize=8)
    ax.set_ylabel("% of records")
    ax.set_title("Tag Profile: This Org vs. System Baseline", fontweight="bold")
    ax.legend(fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_meeting_gap(org_df: pd.DataFrame, output_path: Path) -> None:
    """Timeline showing gaps between meetings (for a specific body)."""
    # Use the most active body (by record count)
    top_body = org_df["body_name"].value_counts().index[0] if len(org_df) else None
    if not top_body:
        return

    body_df = org_df[org_df["body_name"] == top_body].dropna(subset=["meeting_date"])
    if len(body_df) < 3:
        return

    dates = body_df["meeting_date"].sort_values()
    gaps = dates.diff().dt.days.dropna()

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 5))

    # Top: timeline dots
    ax1.scatter(dates, [1] * len(dates), s=20, color="#1e50a0", alpha=0.6)
    ax1.set_yticks([])
    ax1.set_ylabel("Meetings", fontsize=8)
    ax1.set_title(f"Meeting Timeline & Gaps — {top_body}", fontweight="bold")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.spines["left"].set_visible(False)

    # Bottom: gaps
    ax2.plot(dates.iloc[1:], gaps.values, color="#e05030", linewidth=1.5)
    ax2.axhline(gaps.median(), color="#888", linestyle="--", linewidth=1,
                label=f"Median: {gaps.median():.0f} days")
    ax2.set_ylabel("Days since last meeting")
    ax2.legend(fontsize=8)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.tight_layout()
    _savefig(fig, output_path)


# ── Analysis helpers ──────────────────────────────────────────────────────────

def _body_coverage(org_df: pd.DataFrame) -> pd.DataFrame:
    """Per-body: total records, last date, records in last 12 months, doc types present."""
    cutoff = pd.Timestamp.today() - pd.DateOffset(months=12)
    rows = []
    for body, grp in org_df.groupby("body_name"):
        dated = grp.dropna(subset=["meeting_date"])
        last_date = dated["meeting_date"].max()
        recent = grp[grp["meeting_date"] >= cutoff]
        asset_types = set(grp["asset_type"].dropna().str.lower().unique())
        rows.append({
            "body_name": body,
            "total": len(grp),
            "last_date": last_date,
            "last_12mo": len(recent),
            "has_agenda": "Y" if "agenda" in asset_types else "–",
            "has_minutes": "Y" if "minutes" in asset_types else "–",
        })
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values("total", ascending=False)


def _topic_signals(org_df: pd.DataFrame) -> pd.DataFrame:
    """Detected topic tags with record counts and most recent date."""
    from tools.analyze import TOPIC_TAGS
    rows = []
    for tag in TOPIC_TAGS:
        tagged = org_df[org_df["tags"].apply(lambda t: tag in t)]
        if len(tagged):
            last = tagged.dropna(subset=["meeting_date"])["meeting_date"].max()
            rows.append({"topic": tag, "records": len(tagged), "last_seen": last})
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values("records", ascending=False)


def _at_a_glance(org_df: pd.DataFrame) -> list[str]:
    """Return a list of LaTeX \\item strings for the at-a-glance section."""
    items = []
    six_months_ago = pd.Timestamp.today() - pd.DateOffset(months=6)
    last_date = org_df.dropna(subset=["meeting_date"])["meeting_date"].max()

    if pd.notna(last_date):
        if last_date >= six_months_ago:
            items.append(
                rf"\item \textbf{{Active:}} most recent record {last_date.strftime('%Y-%m-%d')}"
            )
        else:
            items.append(
                rf"\item \textbf{{Stale:}} last record was {last_date.strftime('%Y-%m-%d')} "
                r"— no data in 6+ months"
            )

    coverage = _body_coverage(org_df)
    if not coverage.empty:
        inactive = coverage[coverage["last_12mo"] == 0]
        if not inactive.empty:
            names = ", ".join(
                _tex_escape(str(b)) for b in inactive["body_name"].head(3)
            )
            suffix = "…" if len(inactive) > 3 else ""
            label = "body" if len(inactive) == 1 else "bodies"
            items.append(
                rf"\item \textbf{{Coverage gap:}} {len(inactive)} {label} with no records "
                rf"in the last 12 months: {names}{suffix}"
            )
        no_minutes = coverage[coverage["has_minutes"] == "–"]
        if not no_minutes.empty and len(no_minutes) < len(coverage):
            names = ", ".join(
                _tex_escape(str(b)) for b in no_minutes["body_name"].head(3)
            )
            suffix = "…" if len(no_minutes) > 3 else ""
            items.append(
                rf"\item \textbf{{No minutes:}} {names}{suffix}"
            )

    topics = _topic_signals(org_df)
    if not topics.empty:
        top = ", ".join(
            _tex_escape(r["topic"]) + rf" ({int(r['records'])})"
            for _, r in topics.head(5).iterrows()
        )
        items.append(rf"\item \textbf{{Topics detected:}} {top}")

    if not items:
        items.append(r"\item No notable signals detected.")
    return items


# ── LaTeX ─────────────────────────────────────────────────────────────────────

def _tex_escape(s: str) -> str:
    for old, new in [("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"),
                     ("$", r"\$"), ("#", r"\#"), ("_", r"\_"), ("{", r"\{"),
                     ("}", r"\}"), ("~", r"\textasciitilde{}"), ("^", r"\^{}"),
                     ("–", "--"), ("—", "---")]:
        s = s.replace(old, new)
    return s


def generate_latex(
    org_df: pd.DataFrame, sys_df: pd.DataFrame,
    slug: str, figs_dir: Path, output_tex: Path,
    since: str = None,
) -> None:
    place = org_df["place"].iloc[0] if len(org_df) else slug
    level = org_df["level"].iloc[0] if len(org_df) else ""
    total = len(org_df)
    dated = org_df["meeting_date"].notna().sum()
    first = org_df["meeting_date"].min()
    last = org_df["meeting_date"].max()
    bodies = org_df["body_name"].nunique()
    pdf_urls = org_df["url"].apply(lambda u: str(u or "").endswith(".pdf")).sum()
    extracted = org_df["has_extracted"].sum() if "has_extracted" in org_df.columns else 0

    figs_rel = figs_dir.name
    coverage = _body_coverage(org_df)
    topics = _topic_signals(org_df)
    glance_items = _at_a_glance(org_df)

    lines = [
        r"\documentclass[11pt,letterpaper]{article}",
        r"\usepackage[margin=1in]{geometry}",
        r"\usepackage{hyperref}",
        r"\usepackage{booktabs}",
        r"\usepackage{longtable}",
        r"\usepackage{graphicx}",
        r"\usepackage{titlesec}",
        r"\usepackage{parskip}",
        r"\usepackage{xcolor}",
        r"\usepackage{fancyhdr}",
        r"\usepackage{microtype}",
        r"\definecolor{ocblue}{RGB}{30,80,160}",
        r"\titleformat{\section}{\large\bfseries\color{ocblue}}{}{0em}{}[\titlerule]",
        r"\titleformat{\subsection}{\normalsize\bfseries}{}{0em}{}",
        r"\pagestyle{fancy}",
        r"\fancyhf{}",
        rf"\rhead{{\small {_tex_escape(str(place))}}}",
        r"\lhead{\small \textit{Org Report}}",
        r"\cfoot{\small \thepage}",
        r"\hypersetup{colorlinks=true,linkcolor=black,urlcolor=blue!60!black}",
        r"\begin{document}",
        "",
        r"\begin{center}",
        rf"{{\LARGE\bfseries\color{{ocblue}} {_tex_escape(str(place))}}}\\[6pt]",
        rf"{{\large {_tex_escape(str(level).title())} — {_tex_escape(slug)}}}\\[4pt]",
        rf"{{\small Generated {datetime.now().strftime('%B %d, %Y')}",
        (rf" \quad Filter: since {since}" if since else "") + r"}",
        r"\end{center}",
        r"\bigskip",
        "",
        # ── Summary ──────────────────────────────────────────────────────────
        r"\section{Summary}",
        r"\begin{center}",
        r"\begin{tabular}{lr}",
        r"\toprule",
        r"\textbf{Metric} & \textbf{Value} \\",
        r"\midrule",
        rf"Total records & {total:,} \\",
        rf"Dated records & {dated:,} ({100*dated//total if total else 0}\%) \\",
        rf"Date range & {first.strftime('%Y-%m-%d') if pd.notna(first) else '--'}"
        rf" -- {last.strftime('%Y-%m-%d') if pd.notna(last) else '--'} \\",
        rf"Sub-bodies tracked & {bodies} \\",
        rf"PDF-linked records & {pdf_urls:,} ({100*pdf_urls//total if total else 0}\%) \\",
        rf"PDF-extracted records & {extracted:,} \\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\end{center}",
        "",
        # ── At a Glance ───────────────────────────────────────────────────────
        r"\section{At a Glance}",
        r"\begin{itemize}",
    ] + glance_items + [
        r"\end{itemize}",
        "",
        # ── Activity Timeline ─────────────────────────────────────────────────
        r"\section{Activity Timeline}",
        r"\begin{center}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/activity_timeline.png}}",
        r"\end{center}",
        "",
        # ── Sub-bodies and Tag Profile ────────────────────────────────────────
        r"\section{Sub-bodies and Tag Profile}",
        r"\begin{center}",
        r"\begin{minipage}{0.46\textwidth}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/body_breakdown.png}}",
        r"\end{minipage}",
        r"\hfill",
        r"\begin{minipage}{0.50\textwidth}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/tag_profile.png}}",
        r"\end{minipage}",
        r"\end{center}",
        "",
        # ── Meeting Gaps ──────────────────────────────────────────────────────
        r"\section{Meeting Gaps}",
        r"\begin{center}",
        rf"\includegraphics[width=0.9\textwidth]{{{figs_rel}/meeting_gap.png}}",
        r"\end{center}",
        "",
    ]

    # ── Body Coverage Table ───────────────────────────────────────────────────
    if not coverage.empty:
        lines += [
            r"\section{Body Coverage}",
            r"\begin{center}",
            r"\begin{tabular}{lrrrcc}",
            r"\toprule",
            r"\textbf{Body} & \textbf{Records} & \textbf{Last 12mo} & \textbf{Last meeting} & \textbf{Agenda} & \textbf{Minutes} \\",
            r"\midrule",
        ]
        for _, row in coverage.iterrows():
            body = _tex_escape(str(row["body_name"])[:45])
            last = row["last_date"].strftime("%Y-%m-%d") if pd.notna(row["last_date"]) else "--"
            rec_12 = int(row["last_12mo"])
            # Highlight inactive bodies
            rec_12_str = rf"\textcolor{{red}}{{{rec_12}}}" if rec_12 == 0 else str(rec_12)
            lines.append(
                rf"{body} & {int(row['total']):,} & {rec_12_str} & {last} & {row['has_agenda']} & {row['has_minutes']} \\"
            )
        lines += [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]

    # ── Topic Signals ─────────────────────────────────────────────────────────
    if not topics.empty:
        lines += [
            r"\section{Topic Signals}",
            r"\begin{center}",
            r"\begin{tabular}{lrl}",
            r"\toprule",
            r"\textbf{Topic} & \textbf{Records} & \textbf{Last seen} \\",
            r"\midrule",
        ]
        for _, row in topics.iterrows():
            topic = _tex_escape(str(row["topic"]))
            last = row["last_seen"].strftime("%Y-%m-%d") if pd.notna(row["last_seen"]) else "--"
            lines.append(rf"{topic} & {int(row['records'])} & {last} \\")
        lines += [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]
    else:
        lines += [
            r"\section{Topic Signals}",
            r"\textit{No topic tags detected in this org's records.}",
            "",
        ]

    lines.append(r"\end{document}")
    output_tex.write_text("\n".join(lines))
    log.info("LaTeX written to %s", output_tex)


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    parser = argparse.ArgumentParser(description="OpenCommunity per-org report")
    parser.add_argument("--slug", required=True, help="org_slug to report on")
    parser.add_argument("--segment-dir", dest="segment_dir", required=True)
    parser.add_argument("--output", required=True, help="Output base path (e.g. reports/ada-township)")
    parser.add_argument("--since", help="Filter to records on/after YYYY-MM-DD")
    parser.add_argument("--no-compile", dest="no_compile", action="store_true")
    args = parser.parse_args()

    sys.path.insert(0, str(Path(__file__).parent.parent))
    from tools.analyze import load_df

    log.info("Loading data...")
    sys_df = load_df(args.segment_dir)
    org_df = sys_df[sys_df["org_slug"] == args.slug].copy()

    if org_df.empty:
        log.error("No records found for slug: %s", args.slug)
        available = sorted(sys_df["org_slug"].unique())
        log.error("Available slugs: %s", ", ".join(available))
        return 1

    if args.since:
        org_df = org_df[org_df["meeting_date"] >= args.since]

    log.info("Org: %s — %d records", args.slug, len(org_df))

    output_base = Path(args.output)
    output_base.parent.mkdir(parents=True, exist_ok=True)
    figs_dir = output_base.parent / (output_base.stem + "_figs")
    figs_dir.mkdir(parents=True, exist_ok=True)

    log.info("Generating figures → %s/", figs_dir)
    fig_activity_timeline(org_df, figs_dir / "activity_timeline.png")
    fig_body_breakdown(org_df, figs_dir / "body_breakdown.png")
    fig_tag_profile(org_df, sys_df, figs_dir / "tag_profile.png")
    fig_meeting_gap(org_df, figs_dir / "meeting_gap.png")

    output_tex = output_base.with_suffix(".tex")
    log.info("Generating LaTeX → %s", output_tex)
    generate_latex(org_df, sys_df, args.slug, figs_dir, output_tex, since=args.since)

    if not args.no_compile:
        if subprocess.run(["which", "pdflatex"], capture_output=True).returncode == 0:
            log.info("Compiling PDF...")
            result = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-output-directory",
                 ".", output_tex.name],
                capture_output=True, text=True, cwd=str(output_base.parent.resolve()),
            )
            if result.returncode == 0:
                log.info("PDF → %s", output_base.with_suffix(".pdf"))
            else:
                log.error("pdflatex failed")
        else:
            log.warning("pdflatex not found — .tex written but not compiled")

    return 0


if __name__ == "__main__":
    sys.exit(main())
