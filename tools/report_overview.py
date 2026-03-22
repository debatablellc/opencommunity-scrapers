"""
tools/report_overview.py
-------------------------
System-wide overview report for all OpenCommunity bodies.

Generates a LaTeX report (compiles to PDF if pdflatex is available) with:
  - Coverage table: records, date range, body count per org
  - Monthly activity timeline chart (all orgs combined)
  - Tag frequency bar chart
  - Asset type distribution
  - Date coverage heatmap (org × year)
  - Anomaly months (unusually high/low activity)
  - Notable records by TF-IDF score

Usage
-----
  python -m tools.report_overview --segment-dir output/mi --output reports/overview
  python -m tools.report_overview --segment-dir output/mi --output reports/overview --no-compile
  python -m tools.report_overview --segment-dir output/mi --output reports/overview --since 2023-01-01

Outputs
-------
  reports/overview.tex       LaTeX source
  reports/overview_figs/     Matplotlib figures (PNG)
  reports/overview.pdf       Compiled PDF (if pdflatex available)

Dependencies: pandas, numpy, matplotlib, scikit-learn
"""
from __future__ import annotations

import argparse
import logging
import os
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

# ── Figure generation ─────────────────────────────────────────────────────────

STYLE_COLORS = [
    "#1e50a0", "#e05030", "#30a050", "#e0a020", "#8040c0",
    "#20a0c0", "#c04080", "#60a020", "#c07020", "#4080c0",
]


def _savefig(fig, path: Path, dpi: int = 150) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def fig_monthly_activity(df: pd.DataFrame, output_path: Path) -> None:
    """Bar chart: total records per month, colored by level."""
    dated = df.dropna(subset=["meeting_date"]).copy()
    dated["month"] = dated["meeting_date"].dt.to_period("M").dt.to_timestamp()

    levels = ["county", "city", "township", "school"]
    colors = {"county": "#1e50a0", "city": "#30a050", "township": "#e0a020", "school": "#c04080"}

    monthly = dated.groupby(["month", "level"]).size().unstack(fill_value=0)
    for lv in levels:
        if lv not in monthly.columns:
            monthly[lv] = 0
    monthly = monthly[levels]

    fig, ax = plt.subplots(figsize=(14, 4))
    bottom = np.zeros(len(monthly))
    for lv in levels:
        vals = monthly[lv].values
        ax.bar(range(len(monthly)), vals, bottom=bottom,
               color=colors[lv], label=lv.title(), width=0.85, alpha=0.9)
        bottom += vals

    # X-axis: show year labels at year boundaries
    months = monthly.index.tolist()
    year_ticks = [i for i, m in enumerate(months) if m.month == 1]
    ax.set_xticks(year_ticks)
    ax.set_xticklabels([months[i].year for i in year_ticks], fontsize=9)
    ax.set_xlim(-0.5, len(monthly) - 0.5)

    ax.set_ylabel("Records per month")
    ax.set_title("Meeting Records by Month — All Bodies", fontweight="bold", pad=10)
    ax.legend(loc="upper left", framealpha=0.8, fontsize=9)
    ax.yaxis.set_major_locator(mticker.MaxNLocator(integer=True))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_tag_frequency(df: pd.DataFrame, output_path: Path, top_n: int = 20) -> None:
    """Horizontal bar chart of top tag frequencies."""
    from collections import Counter
    counts = Counter(t for tags in df["tags"] for t in tags)
    top = pd.Series(counts).nlargest(top_n)

    fig, ax = plt.subplots(figsize=(8, 6))
    bars = ax.barh(range(len(top)), top.values, color="#1e50a0", alpha=0.85)
    ax.set_yticks(range(len(top)))
    ax.set_yticklabels(top.index[::-1] if False else top.index, fontsize=9)
    ax.invert_yaxis()

    for bar, val in zip(bars, top.values):
        ax.text(bar.get_width() + max(top.values) * 0.01, bar.get_y() + bar.get_height() / 2,
                f"{val:,}", va="center", ha="left", fontsize=8)

    ax.set_xlabel("Record count")
    ax.set_title(f"Top {top_n} Tags by Frequency", fontweight="bold", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_coverage_heatmap(df: pd.DataFrame, output_path: Path) -> None:
    """Heatmap: org × year, showing record count (color = density)."""
    dated = df.dropna(subset=["meeting_date"]).copy()
    dated["year"] = dated["meeting_date"].dt.year

    pivot = dated.groupby(["org_slug", "year"]).size().unstack(fill_value=0)
    # Sort by total records descending
    pivot = pivot.loc[pivot.sum(axis=1).sort_values(ascending=False).index]

    fig, ax = plt.subplots(figsize=(14, 7))
    im = ax.imshow(pivot.values, aspect="auto", cmap="Blues", interpolation="nearest")

    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels(pivot.columns, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(pivot.index, fontsize=7)

    plt.colorbar(im, ax=ax, label="Records per year", shrink=0.6)
    ax.set_title("Record Coverage by Org and Year", fontweight="bold", pad=10)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_asset_type_pie(df: pd.DataFrame, output_path: Path) -> None:
    """Pie chart: asset type distribution."""
    counts = df["asset_type"].value_counts()
    colors = ["#1e50a0", "#30a050", "#e0a020", "#c04080", "#8040c0"]

    fig, ax = plt.subplots(figsize=(6, 5))
    wedges, texts, autotexts = ax.pie(
        counts.values,
        labels=counts.index,
        autopct="%1.1f%%",
        colors=colors[:len(counts)],
        startangle=140,
    )
    for t in autotexts:
        t.set_fontsize(9)
    ax.set_title("Records by Asset Type", fontweight="bold", pad=10)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_dc_trend(df: pd.DataFrame, output_path: Path) -> None:
    """Quarterly trend of data center related tags."""
    dc_tags = ["data-center", "moratorium", "tax-abatement", "energy"]
    dated = df.dropna(subset=["meeting_date"]).copy()
    dated["quarter"] = dated["meeting_date"].dt.to_period("Q").dt.to_timestamp()

    tag_colors = {
        "data-center": "#1e50a0",
        "moratorium": "#e05030",
        "tax-abatement": "#e0a020",
        "energy": "#30a050",
    }

    fig, ax = plt.subplots(figsize=(12, 4))
    any_data = False

    for tag in dc_tags:
        has_tag = dated[dated["tags"].apply(lambda t: tag in t)]
        if has_tag.empty:
            continue
        by_q = has_tag.groupby("quarter").size()
        if by_q.sum() == 0:
            continue
        ax.plot(by_q.index, by_q.values, marker="o", markersize=4,
                label=tag, color=tag_colors.get(tag, "#666"), linewidth=2)
        any_data = True

    if not any_data:
        ax.text(0.5, 0.5, "No data center related records found\n(run PDF extraction to surface more)",
                ha="center", va="center", transform=ax.transAxes, fontsize=11, color="#888")

    ax.set_ylabel("Records per quarter")
    ax.set_title("Data Center Activity Trend by Quarter", fontweight="bold", pad=10)
    ax.legend(fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    _savefig(fig, output_path)


# ── LaTeX generation ──────────────────────────────────────────────────────────

def _tex_escape(s: str) -> str:
    """Escape special LaTeX characters in plain text."""
    replacements = [
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"),
        ("_", r"\_"), ("{", r"\{"), ("}", r"\}"),
        ("~", r"\textasciitilde{}"), ("^", r"\^{}"),
    ]
    for old, new in replacements:
        s = s.replace(old, new)
    return s


def generate_latex(df: pd.DataFrame, figs_dir: Path, output_tex: Path, since: str = None) -> None:
    """Generate the LaTeX report source."""
    from tools.analyze import body_summary, tag_frequencies, meeting_frequency_anomalies, tfidf_notable, DC_TAGS

    summary = body_summary(df)
    tags = tag_frequencies(df)
    anomalies = meeting_frequency_anomalies(df)
    notable = tfidf_notable(df, n=15)

    total = len(df)
    dated = df["meeting_date"].notna().sum()
    orgs = df["org_slug"].nunique()
    bodies = df["body_name"].nunique()
    dc_records = df[df["tags"].apply(lambda t: bool(set(t) & DC_TAGS))].shape[0]

    date_from = df["meeting_date"].min()
    date_to = df["meeting_date"].max()

    figs_rel = figs_dir.name  # relative path from tex file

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
        r"\rhead{\small OpenCommunity Project}",
        r"\lhead{\small \textit{Overview Report}}",
        r"\cfoot{\small \thepage}",
        r"\hypersetup{colorlinks=true,linkcolor=black,urlcolor=blue!60!black}",
        r"\begin{document}",
        "",
        r"\begin{center}",
        r"{\LARGE\bfseries\color{ocblue} OpenCommunity Project}\\[6pt]",
        r"{\large Dataset Overview Report}\\[4pt]",
        rf"{{\small Generated {datetime.now().strftime('%B %d, %Y')}",
        (rf" \quad Filter: since {since}" if since else "") + r"}",
        r"\end{center}",
        r"\bigskip",
        "",
        r"\section{Dataset Summary}",
        "",
        r"\begin{center}",
        r"\begin{tabular}{lrr}",
        r"\toprule",
        r"\textbf{Metric} & \textbf{Value} & \textbf{Notes} \\",
        r"\midrule",
        rf"Total records & {total:,} & All orgs, all asset types \\",
        rf"Dated records & {dated:,} & {100*dated//total}\% have a parseable meeting date \\",
        rf"Date range & {date_from.strftime('%Y-%m-%d') if pd.notna(date_from) else '--'} -- {date_to.strftime('%Y-%m-%d') if pd.notna(date_to) else '--'} & Earliest to latest \\",
        rf"Active bodies & {orgs} & Unique org\_slugs \\",
        rf"Unique sub-bodies & {bodies} & Unique body\_name values \\",
        rf"DC-related records & {dc_records} & Tagged data-center, moratorium, tax-abatement, or energy \\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\end{center}",
        "",
        r"\section{Monthly Activity}",
        "",
        r"\begin{center}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/monthly_activity.png}}",
        r"\end{center}",
        "",
        r"\section{Coverage by Organization}",
        "",
        r"\begin{longtable}{llrrrl}",
        r"\toprule",
        r"\textbf{Org} & \textbf{Level} & \textbf{Records} & \textbf{\%~Dated} & \textbf{PC} & \textbf{Date Range} \\",
        r"\midrule",
        r"\endhead",
    ]

    for _, row in summary.sort_values("records", ascending=False).iterrows():
        slug = _tex_escape(str(row["org_slug"]))
        level = str(row["level"])
        records = int(row["records"])
        pct = f"{row['pct_dated']:.0f}\\%"
        pc = int(row["pc_records"])
        first = row["first_date"].strftime("%Y-%m") if pd.notna(row["first_date"]) else "--"
        last = row["last_date"].strftime("%Y-%m") if pd.notna(row["last_date"]) else "--"
        date_range = f"{first} -- {last}"
        lines.append(rf"\texttt{{{slug}}} & {level} & {records:,} & {pct} & {pc} & {date_range} \\")

    lines += [
        r"\bottomrule",
        r"\end{longtable}",
        "",
        r"\section{Record Coverage Heatmap}",
        "",
        r"\begin{center}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/coverage_heatmap.png}}",
        r"\end{center}",
        "",
        r"\section{Tag Frequency and Asset Types}",
        "",
        r"\begin{center}",
        r"\begin{minipage}{0.55\textwidth}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/tag_frequency.png}}",
        r"\end{minipage}",
        r"\hfill",
        r"\begin{minipage}{0.40\textwidth}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/asset_type_pie.png}}",
        r"\end{minipage}",
        r"\end{center}",
        "",
        r"\section{Data Center Activity Trend}",
        "",
        r"\begin{center}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/dc_trend.png}}",
        r"\end{center}",
        "",
    ]

    # Anomalies
    if not anomalies.empty:
        lines += [
            r"\section{Activity Anomalies}",
            r"Months with unusually high or low meeting activity (Z-score $> 2.5$):",
            "",
            r"\begin{center}",
            r"\begin{tabular}{llrrl}",
            r"\toprule",
            r"\textbf{Org} & \textbf{Month} & \textbf{Records} & \textbf{Z-score} & \textbf{Direction} \\",
            r"\midrule",
        ]
        for _, row in anomalies.head(15).iterrows():
            slug = _tex_escape(str(row["org_slug"]))
            month = str(row["month"])
            count = int(row["count"])
            z = float(row["z_score"])
            direction = str(row["direction"])
            lines.append(rf"\texttt{{{slug}}} & {month} & {count} & {z:.2f} & {direction} \\")
        lines += [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]

    # Notable records
    if not notable.empty:
        lines += [
            r"\section{Notable Records (TF-IDF Specificity)}",
            r"Records with the most specific/unusual titles relative to the corpus:",
            "",
            r"\begin{center}",
            r"\begin{tabular}{llp{7cm}}",
            r"\toprule",
            r"\textbf{Date} & \textbf{Org} & \textbf{Title} \\",
            r"\midrule",
        ]
        for _, row in notable.head(12).iterrows():
            date = row["meeting_date"].strftime("%Y-%m-%d") if pd.notna(row["meeting_date"]) else "--"
            slug = _tex_escape(str(row["org_slug"]))
            title = _tex_escape(str(row["title"])[:90])
            lines.append(rf"{date} & \texttt{{{slug}}} & {title} \\")
        lines += [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]

    lines += [r"\end{document}"]

    output_tex.write_text("\n".join(lines))
    log.info("LaTeX written to %s", output_tex)


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    parser = argparse.ArgumentParser(description="OpenCommunity system-wide overview report")
    parser.add_argument("--segment-dir", dest="segment_dir", required=True)
    parser.add_argument("--output", required=True,
                        help="Output base path (e.g. reports/overview → overview.tex, overview.pdf)")
    parser.add_argument("--since", help="Only include records on/after this date (YYYY-MM-DD)")
    parser.add_argument("--no-compile", dest="no_compile", action="store_true",
                        help="Generate .tex only, do not run pdflatex")
    args = parser.parse_args()

    # Import here so the module can be used without installing analyze deps
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from tools.analyze import load_df

    log.info("Loading data from %s", args.segment_dir)
    df = load_df(args.segment_dir)

    if args.since:
        df = df[df["meeting_date"] >= args.since]
        log.info("Filtered to %d records since %s", len(df), args.since)

    output_base = Path(args.output)
    output_base.parent.mkdir(parents=True, exist_ok=True)
    figs_dir = output_base.parent / (output_base.stem + "_figs")
    figs_dir.mkdir(parents=True, exist_ok=True)

    log.info("Generating figures → %s/", figs_dir)
    fig_monthly_activity(df, figs_dir / "monthly_activity.png")
    fig_tag_frequency(df, figs_dir / "tag_frequency.png")
    fig_coverage_heatmap(df, figs_dir / "coverage_heatmap.png")
    fig_asset_type_pie(df, figs_dir / "asset_type_pie.png")
    fig_dc_trend(df, figs_dir / "dc_trend.png")

    output_tex = output_base.with_suffix(".tex")
    log.info("Generating LaTeX → %s", output_tex)
    generate_latex(df, figs_dir, output_tex, since=args.since)

    if not args.no_compile:
        if not subprocess.run(["which", "pdflatex"], capture_output=True).returncode == 0:
            log.warning("pdflatex not found — .tex file written but not compiled to PDF")
            log.warning("Install TeX Live: apt install texlive-latex-recommended texlive-fonts-recommended")
        else:
            log.info("Compiling PDF...")
            result = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-output-directory",
                 ".", output_tex.name],
                capture_output=True, text=True, cwd=str(output_base.parent.resolve()),
            )
            if result.returncode == 0:
                pdf_path = output_base.with_suffix(".pdf")
                log.info("PDF written → %s", pdf_path)
            else:
                log.error("pdflatex failed:\n%s", result.stdout[-2000:])

    log.info("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
