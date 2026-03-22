"""
tools/analyze.py
----------------
Shared data loading and analysis functions for OpenCommunity reporting scripts.

All report scripts import from this module. Not a CLI tool itself.

Dependencies: pandas, numpy, scikit-learn, scipy
"""
from __future__ import annotations

import json
import glob
import logging
from datetime import date
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from scipy import stats

log = logging.getLogger(__name__)

# ── Data loading ──────────────────────────────────────────────────────────────

def load_df(segment_dir: str | Path) -> pd.DataFrame:
    """Load all meetings.json files into a single DataFrame.

    Infers 'level' from directory structure (segment_dir/level/slug/meetings.json).
    """
    segment_dir = Path(segment_dir)
    rows = []
    for f in sorted(segment_dir.glob("*/*/meetings.json")):
        parts = f.parts
        level = parts[-3]  # county, city, township, school
        try:
            records = json.loads(f.read_text())
        except Exception as e:
            log.warning("Failed to load %s: %s", f, e)
            continue
        for r in records:
            r.setdefault("level", level)
            rows.append(r)

    if not rows:
        raise ValueError(f"No meetings.json files found under {segment_dir}")

    df = pd.DataFrame(rows)

    # Parse dates
    df["meeting_date"] = pd.to_datetime(df["meeting_date"], errors="coerce")
    df["year"] = df["meeting_date"].dt.year
    df["year_month"] = df["meeting_date"].dt.to_period("M")
    df["year_quarter"] = df["meeting_date"].dt.to_period("Q")

    # Normalize tags — ensure list type
    df["tags"] = df["tags"].apply(lambda t: t if isinstance(t, list) else [])

    # Extracted fields
    df["has_extracted"] = df.get("extracted", pd.Series([None]*len(df))).notna()
    df["page_count"] = df.get("extracted", pd.Series([{}]*len(df))).apply(
        lambda x: x.get("page_count") if isinstance(x, dict) else None
    )

    log.info("Loaded %d records from %d orgs", len(df), df["org_slug"].nunique())
    return df


# ── Activity analysis ─────────────────────────────────────────────────────────

def activity_by_period(df: pd.DataFrame, freq: str = "ME") -> pd.Series:
    """Records per time period. freq: 'ME'=month, 'QE'=quarter, 'YE'=year."""
    return df.dropna(subset=["meeting_date"]).groupby(
        df["meeting_date"].dt.to_period(freq[0])
    ).size().rename("count")


def activity_by_org_period(df: pd.DataFrame, freq: str = "YE") -> pd.DataFrame:
    """Records per (org_slug, period) — for stacked/grouped charts."""
    dated = df.dropna(subset=["meeting_date"])
    dated = dated.copy()
    dated["period"] = dated["meeting_date"].dt.to_period(freq[0])
    return dated.groupby(["org_slug", "period"]).size().reset_index(name="count")


def body_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Per-org summary stats."""
    def agg(g):
        dated = g.dropna(subset=["meeting_date"])
        return pd.Series({
            "records":       len(g),
            "dated":         len(dated),
            "pct_dated":     100 * len(dated) / len(g) if len(g) else 0,
            "first_date":    dated["meeting_date"].min(),
            "last_date":     dated["meeting_date"].max(),
            "level":         g["level"].iloc[0],
            "place":         g["place"].iloc[0],
            "unique_bodies": g["body_name"].nunique(),
            "pc_records":    g["tags"].apply(lambda t: "planning-commission" in t).sum(),
            "zba_records":   g["tags"].apply(lambda t: "zba" in t).sum(),
            "has_extracted": g["has_extracted"].sum(),
            "pdf_urls":      g["url"].apply(lambda u: str(u).endswith(".pdf")).sum(),
        })
    return df.groupby("org_slug").apply(agg).reset_index()


# ── Tag analysis ──────────────────────────────────────────────────────────────

def tag_frequencies(df: pd.DataFrame) -> pd.Series:
    """Tag → count across all records, sorted descending."""
    from collections import Counter
    counts = Counter(t for tags in df["tags"] for t in tags)
    return pd.Series(counts, name="count").sort_values(ascending=False)


def tag_cooccurrence(df: pd.DataFrame, min_count: int = 10) -> pd.DataFrame:
    """Tag co-occurrence matrix (how often tags appear together)."""
    from itertools import combinations
    from collections import Counter

    # Filter to tags appearing at least min_count times
    freq = tag_frequencies(df)
    common_tags = freq[freq >= min_count].index.tolist()

    co = Counter()
    for tags in df["tags"]:
        relevant = [t for t in tags if t in common_tags]
        for a, b in combinations(sorted(relevant), 2):
            co[(a, b)] += 1

    # Build symmetric matrix
    matrix = pd.DataFrame(0, index=common_tags, columns=common_tags)
    for (a, b), count in co.items():
        matrix.loc[a, b] = count
        matrix.loc[b, a] = count
    # Diagonal = self-frequency
    for t in common_tags:
        matrix.loc[t, t] = int(freq[t])

    return matrix


def tag_trend(df: pd.DataFrame, tags: list[str], freq: str = "QE") -> pd.DataFrame:
    """Monthly/quarterly record counts for specific tags — for trend charts."""
    dated = df.dropna(subset=["meeting_date"]).copy()
    dated["period"] = dated["meeting_date"].dt.to_period(freq[0])
    rows = []
    for tag in tags:
        has_tag = dated[dated["tags"].apply(lambda t: tag in t)]
        by_period = has_tag.groupby("period").size().rename(tag)
        rows.append(by_period)
    result = pd.concat(rows, axis=1).fillna(0)
    result.index = result.index.to_timestamp()
    return result


# ── TF-IDF notable records ─────────────────────────────────────────────────────

def tfidf_notable(df: pd.DataFrame, n: int = 20, min_df: int = 2) -> pd.DataFrame:
    """Find the most unusual/notable records by TF-IDF score on titles.

    High TF-IDF score = title contains rare words relative to the corpus.
    These tend to be specific agenda items vs. generic 'Regular Meeting' noise.
    """
    df = df.copy()
    titles = df["title"].fillna("").astype(str)

    try:
        vec = TfidfVectorizer(
            min_df=min_df, max_df=0.7,
            ngram_range=(1, 2),
            stop_words="english",
        )
        tfidf_matrix = vec.fit_transform(titles)
        # Score = mean TF-IDF of non-zero terms (document "specificity")
        scores = np.asarray(tfidf_matrix.mean(axis=1)).flatten()
        df["tfidf_score"] = scores
    except Exception:
        df["tfidf_score"] = 0.0

    return df.nlargest(n, "tfidf_score")[
        ["org_slug", "body_name", "meeting_date", "title", "tags", "url", "tfidf_score"]
    ]


# ── Anomaly detection ─────────────────────────────────────────────────────────

def meeting_frequency_anomalies(df: pd.DataFrame, z_threshold: float = 2.5) -> pd.DataFrame:
    """Detect months with unusually high or low meeting activity per org.

    Uses Z-score within each org's monthly count series.
    Returns rows with |z| > z_threshold.
    """
    dated = df.dropna(subset=["meeting_date"]).copy()
    dated["month"] = dated["meeting_date"].dt.to_period("M")
    monthly = dated.groupby(["org_slug", "month"]).size().reset_index(name="count")

    results = []
    for slug, group in monthly.groupby("org_slug"):
        if len(group) < 6:  # need enough history
            continue
        counts = group["count"].values.astype(float)
        z = stats.zscore(counts)
        anomalies = group[np.abs(z) > z_threshold].copy()
        anomalies["z_score"] = z[np.abs(z) > z_threshold]
        anomalies["direction"] = anomalies["z_score"].apply(
            lambda x: "surge" if x > 0 else "gap"
        )
        results.append(anomalies)

    if not results:
        return pd.DataFrame()
    return pd.concat(results).sort_values("z_score", key=abs, ascending=False)


def seasonal_pattern(df: pd.DataFrame) -> pd.DataFrame:
    """Average records by month-of-year across all orgs — reveals seasonal patterns."""
    dated = df.dropna(subset=["meeting_date"])
    by_month = dated.groupby(dated["meeting_date"].dt.month).size()
    by_month.index = pd.to_datetime(by_month.index, format="%m").strftime("%b")
    return by_month.rename("avg_records")


# ── Helpers ───────────────────────────────────────────────────────────────────

TOPIC_TAGS = [
    "data-center", "moratorium", "tax-abatement", "energy",
    "zoning", "development", "housing", "ordinance",
    "environment", "budget", "public-safety", "public-hearing",
]

BODY_TYPE_TAGS = [
    "planning-commission", "zba", "township-board", "city-council",
    "county-board", "school-board", "roads", "dda", "bra", "parks-commission",
]

ASSET_TAGS = ["agenda", "minutes", "packet", "notice", "document"]

DC_TAGS = {"data-center", "moratorium", "tax-abatement", "energy"}
