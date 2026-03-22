"""
tools/report_trends.py
-----------------------
Trend analysis and anomaly detection across all OpenCommunity bodies.

Generates a LaTeX report with:
  - Planning commission activity trend over time (per org)
  - Topic tag trends: data-center, moratorium, zoning, development
  - Meeting frequency trend (is activity increasing system-wide?)
  - Seasonal patterns (which months are busiest?)
  - Tag co-occurrence heatmap
  - Anomaly months: unusually high/low activity per org
  - Historical record density chart (2001–present)

Usage
-----
  python -m tools.report_trends --segment-dir output/mi --output reports/trends
  python -m tools.report_trends --segment-dir output/mi --output reports/trends --since 2020-01-01

Dependencies: pandas, numpy, matplotlib, scikit-learn, scipy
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
from scipy import stats

log = logging.getLogger(__name__)


def _savefig(fig, path: Path, dpi: int = 150) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


# ── Figures ───────────────────────────────────────────────────────────────────

def fig_pc_activity_trend(df: pd.DataFrame, output_path: Path) -> None:
    """Quarterly planning commission records per org — shows which orgs are active."""
    dated = df.dropna(subset=["meeting_date"]).copy()
    pc_df = dated[dated["tags"].apply(lambda t: "planning-commission" in t)]

    if pc_df.empty:
        log.warning("No planning-commission records found")
        return

    pc_df = pc_df.copy()
    pc_df["quarter"] = pc_df["meeting_date"].dt.to_period("Q").dt.to_timestamp()

    by_org_q = pc_df.groupby(["org_slug", "quarter"]).size().unstack(fill_value=0)

    # Top 8 orgs by total PC records
    top_orgs = by_org_q.sum(axis=1).nlargest(8).index.tolist()

    fig, ax = plt.subplots(figsize=(13, 5))
    colors = plt.cm.tab10(np.linspace(0, 1, len(top_orgs)))

    for org, color in zip(top_orgs, colors):
        series = by_org_q.loc[org].rolling(2, min_periods=1).mean()
        ax.plot(series.index, series.values, label=org, color=color,
                linewidth=1.5, alpha=0.85)

    ax.set_ylabel("Records per quarter (2Q rolling avg)")
    ax.set_title("Planning Commission Activity by Org — Quarterly Trend", fontweight="bold")
    ax.legend(fontsize=7, ncol=2, loc="upper left", framealpha=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_topic_trends(df: pd.DataFrame, output_path: Path) -> None:
    """Quarterly count of key topic tags — shows policy trend over time."""
    topic_tags = [
        ("zoning",        "#1e50a0"),
        ("development",   "#30a050"),
        ("data-center",   "#e05030"),
        ("moratorium",    "#c04080"),
        ("tax-abatement", "#e0a020"),
        ("housing",       "#8040c0"),
        ("environment",   "#20a090"),
    ]

    dated = df.dropna(subset=["meeting_date"]).copy()
    dated["quarter"] = dated["meeting_date"].dt.to_period("Q").dt.to_timestamp()

    fig, axes = plt.subplots(3, 3, figsize=(13, 9), sharex=True)
    axes = axes.flatten()

    for idx, (tag, color) in enumerate(topic_tags):
        ax = axes[idx]
        has_tag = dated[dated["tags"].apply(lambda t: tag in t)]
        if has_tag.empty:
            ax.text(0.5, 0.5, f"No records\ntagged\n{tag}", ha="center", va="center",
                    transform=ax.transAxes, fontsize=9, color="#888")
            ax.set_title(tag, fontsize=9, fontweight="bold")
            continue

        by_q = has_tag.groupby("quarter").size()
        # Linear trend
        x = np.arange(len(by_q))
        slope, intercept, r, p, se = stats.linregress(x, by_q.values)
        trend = intercept + slope * x

        ax.bar(by_q.index, by_q.values, color=color, alpha=0.7, width=80)
        ax.plot(by_q.index, trend, color="#333", linewidth=1.5, linestyle="--")
        ax.set_title(f"{tag} (slope={slope:+.2f}/Q)", fontsize=8, fontweight="bold")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.tick_params(labelsize=7)

    # Hide unused subplots
    for idx in range(len(topic_tags), len(axes)):
        axes[idx].set_visible(False)

    fig.suptitle("Topic Tag Trends — Quarterly Records with Linear Trend",
                 fontweight="bold", fontsize=11)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_system_growth(df: pd.DataFrame, output_path: Path) -> None:
    """Annual record count with cumulative total — shows project growth and coverage gaps."""
    dated = df.dropna(subset=["meeting_date"]).copy()
    dated["year"] = dated["meeting_date"].dt.year

    by_year = dated.groupby("year").size()
    cumulative = by_year.cumsum()

    fig, ax1 = plt.subplots(figsize=(12, 4))
    ax2 = ax1.twinx()

    ax1.bar(by_year.index, by_year.values, color="#1e50a0", alpha=0.75, label="Annual records")
    ax2.plot(cumulative.index, cumulative.values, color="#e05030", linewidth=2.5,
             marker="o", markersize=4, label="Cumulative total")

    ax1.set_xlabel("Year")
    ax1.set_ylabel("Records per year", color="#1e50a0")
    ax2.set_ylabel("Cumulative records", color="#e05030")
    ax1.set_title("Historical Record Coverage — System Wide", fontweight="bold")
    ax1.tick_params(axis="y", labelcolor="#1e50a0")
    ax2.tick_params(axis="y", labelcolor="#e05030")
    ax1.spines["top"].set_visible(False)

    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, fontsize=9, loc="upper left")

    fig.tight_layout()
    _savefig(fig, output_path)


def fig_seasonal_pattern(df: pd.DataFrame, output_path: Path) -> None:
    """Average records by month-of-year — reveals seasonal government activity patterns."""
    dated = df.dropna(subset=["meeting_date"]).copy()
    dated["month"] = dated["meeting_date"].dt.month
    dated["month_name"] = dated["meeting_date"].dt.strftime("%b")

    # Average records per month-of-year across all years
    monthly_avg = dated.groupby("month").size() / dated["meeting_date"].dt.year.nunique()
    months_ordered = pd.Series(
        [monthly_avg.get(m, 0) for m in range(1, 13)],
        index=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"],
    )

    fig, ax = plt.subplots(figsize=(10, 4))
    colors = ["#e05030" if v == months_ordered.max() else "#1e50a0" for v in months_ordered]
    bars = ax.bar(months_ordered.index, months_ordered.values, color=colors, alpha=0.85)
    ax.axhline(months_ordered.mean(), color="#888", linestyle="--", linewidth=1,
               label=f"Mean: {months_ordered.mean():.0f}")

    ax.set_ylabel("Avg records per year")
    ax.set_title("Seasonal Pattern — Average Records by Month", fontweight="bold")
    ax.legend(fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_tag_cooccurrence(df: pd.DataFrame, output_path: Path) -> None:
    """Heatmap of tag co-occurrence — which tags appear together?"""
    from tools.analyze import tag_cooccurrence, TOPIC_TAGS, BODY_TYPE_TAGS

    focus_tags = TOPIC_TAGS + ["planning-commission", "zba", "township-board", "city-council", "county-board"]
    matrix = tag_cooccurrence(df, min_count=5)

    # Restrict to focus tags that exist in matrix
    available = [t for t in focus_tags if t in matrix.index]
    if not available:
        return
    sub = matrix.loc[available, available]

    # Normalize by diagonal (self-frequency) for readability
    diag = np.diag(sub.values).astype(float)
    diag[diag == 0] = 1
    normalized = sub.values / diag[:, None]

    fig, ax = plt.subplots(figsize=(10, 8))
    im = ax.imshow(normalized, cmap="Blues", vmin=0, vmax=1, aspect="auto")

    ax.set_xticks(range(len(available)))
    ax.set_yticks(range(len(available)))
    ax.set_xticklabels(available, rotation=45, ha="right", fontsize=8)
    ax.set_yticklabels(available, fontsize=8)

    # Annotate cells with co-occurrence count
    for i in range(len(available)):
        for j in range(len(available)):
            val = int(sub.iloc[i, j])
            if val > 0:
                ax.text(j, i, f"{val}", ha="center", va="center",
                        fontsize=6, color="black" if normalized[i, j] < 0.5 else "white")

    plt.colorbar(im, ax=ax, label="Co-occurrence rate", shrink=0.7)
    ax.set_title("Tag Co-occurrence (normalized by tag frequency)", fontweight="bold")
    fig.tight_layout()
    _savefig(fig, output_path)


def fig_anomaly_map(df: pd.DataFrame, output_path: Path) -> None:
    """Scatter: anomalous months per org — shows irregular activity."""
    from tools.analyze import meeting_frequency_anomalies

    anomalies = meeting_frequency_anomalies(df)
    if anomalies.empty:
        return

    surges = anomalies[anomalies["direction"] == "surge"]
    gaps = anomalies[anomalies["direction"] == "gap"]

    orgs = sorted(anomalies["org_slug"].unique())
    org_y = {org: i for i, org in enumerate(orgs)}

    fig, ax = plt.subplots(figsize=(13, max(4, len(orgs) * 0.5)))

    def month_to_date(m):
        try:
            return pd.Period(m, "M").to_timestamp()
        except Exception:
            return None

    for _, row in surges.iterrows():
        dt = month_to_date(str(row["month"]))
        if dt:
            ax.scatter(dt, org_y[row["org_slug"]], s=max(20, abs(row["z_score"]) * 30),
                       color="#e05030", alpha=0.7, zorder=3)

    for _, row in gaps.iterrows():
        dt = month_to_date(str(row["month"]))
        if dt:
            ax.scatter(dt, org_y[row["org_slug"]], s=max(20, abs(row["z_score"]) * 30),
                       color="#1e50a0", alpha=0.5, marker="v", zorder=3)

    ax.set_yticks(range(len(orgs)))
    ax.set_yticklabels(orgs, fontsize=7)
    ax.set_xlabel("Month")
    ax.set_title("Activity Anomalies by Org (red=surge, blue=gap, size=|Z-score|)",
                 fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    _savefig(fig, output_path)


# ── LaTeX ─────────────────────────────────────────────────────────────────────

def _tex_escape(s: str) -> str:
    for old, new in [("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"),
                     ("$", r"\$"), ("#", r"\#"), ("_", r"\_"), ("{", r"\{"),
                     ("}", r"\}"), ("~", r"\textasciitilde{}"), ("^", r"\^{}"),
                     ("–", "--"), ("—", "---")]:
        s = s.replace(old, new)
    return s


def generate_latex(df: pd.DataFrame, figs_dir: Path, output_tex: Path, since: str = None) -> None:
    from tools.analyze import meeting_frequency_anomalies

    anomalies = meeting_frequency_anomalies(df)
    figs_rel = figs_dir.name

    dated = df.dropna(subset=["meeting_date"])
    years = dated["meeting_date"].dt.year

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
        r"\lhead{\small \textit{Trend Analysis}}",
        r"\cfoot{\small \thepage}",
        r"\begin{document}",
        "",
        r"\begin{center}",
        r"{\LARGE\bfseries\color{ocblue} OpenCommunity Project}\\[6pt]",
        r"{\large Trend Analysis Report}\\[4pt]",
        rf"{{\small Generated {datetime.now().strftime('%B %d, %Y')}",
        (rf" \quad Filter: since {since}" if since else "") + r"}",
        r"\end{center}",
        r"\bigskip",
        "",
        r"\section{Historical Record Coverage}",
        r"\begin{center}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/system_growth.png}}",
        r"\end{center}",
        "",
        r"\section{Planning Commission Activity Trend}",
        r"\begin{center}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/pc_activity_trend.png}}",
        r"\end{center}",
        "",
        r"\section{Topic Tag Trends}",
        r"Quarterly record counts per topic tag with linear trend line. A positive slope indicates increasing discussion of that topic over time.",
        r"\begin{center}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/topic_trends.png}}",
        r"\end{center}",
        "",
        r"\section{Seasonal Patterns}",
        r"\begin{center}",
        rf"\includegraphics[width=0.8\textwidth]{{{figs_rel}/seasonal_pattern.png}}",
        r"\end{center}",
        "",
        r"\section{Tag Co-occurrence}",
        r"How often tags appear together across all records. Values normalized by each tag's total frequency.",
        r"\begin{center}",
        rf"\includegraphics[width=0.85\textwidth]{{{figs_rel}/tag_cooccurrence.png}}",
        r"\end{center}",
        "",
        r"\section{Activity Anomalies}",
        r"Months with statistically anomalous (Z-score $>$ 2.5) meeting activity per org.",
        r"\begin{center}",
        rf"\includegraphics[width=\textwidth]{{{figs_rel}/anomaly_map.png}}",
        r"\end{center}",
        "",
    ]

    if not anomalies.empty:
        lines += [
            r"\subsection{Top Anomalous Months}",
            r"\begin{center}",
            r"\begin{tabular}{llrrl}",
            r"\toprule",
            r"\textbf{Org} & \textbf{Month} & \textbf{Records} & \textbf{Z} & \textbf{Type} \\",
            r"\midrule",
        ]
        for _, row in anomalies.head(20).iterrows():
            slug = _tex_escape(str(row["org_slug"]))
            month = str(row["month"])
            count = int(row["count"])
            z = float(row["z_score"])
            direction = str(row["direction"])
            lines.append(rf"\texttt{{{slug}}} & {month} & {count} & {z:.2f} & {direction} \\")
        lines += [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]

    lines.append(r"\end{document}")
    output_tex.write_text("\n".join(lines))
    log.info("LaTeX written to %s", output_tex)


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    parser = argparse.ArgumentParser(description="OpenCommunity trend analysis report")
    parser.add_argument("--segment-dir", dest="segment_dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--since", help="Filter to records on/after YYYY-MM-DD")
    parser.add_argument("--no-compile", dest="no_compile", action="store_true")
    args = parser.parse_args()

    sys.path.insert(0, str(Path(__file__).parent.parent))
    from tools.analyze import load_df

    log.info("Loading data...")
    df = load_df(args.segment_dir)

    if args.since:
        df = df[df["meeting_date"] >= args.since]
        log.info("Filtered to %d records since %s", len(df), args.since)

    output_base = Path(args.output)
    output_base.parent.mkdir(parents=True, exist_ok=True)
    figs_dir = output_base.parent / (output_base.stem + "_figs")
    figs_dir.mkdir(parents=True, exist_ok=True)

    log.info("Generating figures → %s/", figs_dir)
    fig_system_growth(df, figs_dir / "system_growth.png")
    fig_pc_activity_trend(df, figs_dir / "pc_activity_trend.png")
    fig_topic_trends(df, figs_dir / "topic_trends.png")
    fig_seasonal_pattern(df, figs_dir / "seasonal_pattern.png")
    fig_tag_cooccurrence(df, figs_dir / "tag_cooccurrence.png")
    fig_anomaly_map(df, figs_dir / "anomaly_map.png")

    output_tex = output_base.with_suffix(".tex")
    log.info("Generating LaTeX → %s", output_tex)
    generate_latex(df, figs_dir, output_tex, since=args.since)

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
