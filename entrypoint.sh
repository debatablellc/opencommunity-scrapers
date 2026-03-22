#!/usr/bin/env bash
# entrypoint.sh
# OpenCommunity Project — scrape, extract, export
#
# Environment variables (all optional):
#   SCRAPE_SLUG      run only this org_slug
#   SCRAPE_PLACE     run only bodies in this place  (e.g. "Barry County")
#   SCRAPE_START     start date YYYY-MM-DD           (default: 90 days ago)
#   SCRAPE_END       end date   YYYY-MM-DD           (default: today)
#   OUTPUT_DIR       where to write outputs          (default: /output)
#   SEGMENT_DIR      segmented per-org output dir    (default: /output/mi)
#   EXTRACT_PDFS     run PDF extraction after scrape (default: true)
#   EXTRACT_MAX      max PDFs to extract per org     (default: 200)
#   EXPORT_FORMAT    duckdb | parquet | both | none  (default: both)
#   LOG_LEVEL        INFO | DEBUG | WARNING          (default: INFO)

set -euo pipefail

OUTPUT_DIR="${OUTPUT_DIR:-/output}"
SEGMENT_DIR="${SEGMENT_DIR:-/output/mi}"
LOG_LEVEL="${LOG_LEVEL:-INFO}"
EXTRACT_PDFS="${EXTRACT_PDFS:-true}"
EXTRACT_MAX="${EXTRACT_MAX:-200}"
EXPORT_FORMAT="${EXPORT_FORMAT:-both}"

# Default start date = 90 days ago
DEFAULT_START=$(python3 -c "
from datetime import date, timedelta
print((date.today() - timedelta(days=90)).isoformat())
")

SCRAPE_START="${SCRAPE_START:-$DEFAULT_START}"
SCRAPE_END="${SCRAPE_END:-$(date +%Y-%m-%d)}"

# ── build scrape argument list ────────────────────────────────────────────────
ARGS=("--start" "$SCRAPE_START" "--end" "$SCRAPE_END" "--segment-dir" "$SEGMENT_DIR")

[[ -n "${SCRAPE_SLUG:-}"  ]] && ARGS+=("--slug"  "$SCRAPE_SLUG")
[[ -n "${SCRAPE_PLACE:-}" ]] && ARGS+=("--place" "$SCRAPE_PLACE")

# ── output filename ───────────────────────────────────────────────────────────
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
SUFFIX=""
[[ -n "${SCRAPE_SLUG:-}"  ]] && SUFFIX="_${SCRAPE_SLUG}"
[[ -n "${SCRAPE_PLACE:-}" ]] && SUFFIX="_$(echo "$SCRAPE_PLACE" | tr ' ' '_' | tr '[:upper:]' '[:lower:]')"

OUTFILE="${OUTPUT_DIR}/opencommunity${SUFFIX}_${TIMESTAMP}.json"
LATEST="${OUTPUT_DIR}/opencommunity${SUFFIX}_latest.json"

mkdir -p "$OUTPUT_DIR" "$SEGMENT_DIR"

# ── 1. Scrape ─────────────────────────────────────────────────────────────────
echo "[$(date -Iseconds)] OpenCommunity scrape starting"
echo "  range  : $SCRAPE_START → $SCRAPE_END"
echo "  slug   : ${SCRAPE_SLUG:-ALL}"
echo "  place  : ${SCRAPE_PLACE:-ALL}"
echo "  out    : $OUTFILE"
echo "  segs   : $SEGMENT_DIR"

python3 -u run.py "${ARGS[@]}" --out "$OUTFILE"

ln -sf "$(basename "$OUTFILE")" "$LATEST"

ASSET_COUNT=$(python3 -c "
import json
try:
    print(len(json.load(open('$OUTFILE'))))
except: print('?')
")
echo "[$(date -Iseconds)] scrape done — $ASSET_COUNT records"

# ── 2. PDF extraction ─────────────────────────────────────────────────────────
if [[ "$EXTRACT_PDFS" == "true" ]]; then
    echo "[$(date -Iseconds)] PDF extraction starting (max $EXTRACT_MAX per org)"
    python3 -u -m extract.pdf_extract \
        --segment-dir "$SEGMENT_DIR" \
        --max-pdfs    "$EXTRACT_MAX"
    echo "[$(date -Iseconds)] PDF extraction done"
fi

# ── 3. Export ─────────────────────────────────────────────────────────────────
if [[ "$EXPORT_FORMAT" != "none" ]]; then
    EXPORT_BASE="${OUTPUT_DIR}/opencommunity${SUFFIX}"
    echo "[$(date -Iseconds)] exporting to $EXPORT_FORMAT → $EXPORT_BASE"
    python3 -u -m tools.export \
        --segment-dir "$SEGMENT_DIR" \
        --output      "$EXPORT_BASE" \
        --format      "$EXPORT_FORMAT"
    echo "[$(date -Iseconds)] export done"
fi

# ── summary ───────────────────────────────────────────────────────────────────
echo ""
echo "OpenCommunity run complete"
echo "  records   : $ASSET_COUNT"
echo "  json      : $OUTFILE"
[[ "$EXPORT_FORMAT" != "none" ]] && echo "  duckdb    : ${EXPORT_BASE}.duckdb"
[[ "$EXPORT_FORMAT" != "none" ]] && echo "  parquet   : ${EXPORT_BASE}.parquet"
echo ""
