#!/usr/bin/env bash
# entrypoint.sh
# Reads env vars, runs run.py, writes a timestamped JSON file to /output,
# and keeps a stable *_latest.json symlink so downstream consumers always
# know where to look.
#
# Environment variables (all optional):
#   SCRAPE_SLUG    run only this org_slug
#   SCRAPE_PLACE   run only bodies in this place  (e.g. "Barry County")
#   SCRAPE_START   start date YYYY-MM-DD           (default: 90 days ago)
#   SCRAPE_END     end date   YYYY-MM-DD           (default: today)
#   OUTPUT_DIR     where to write flat JSON        (default: /output)
#   OUTPUT_PREFIX  filename prefix                 (default: debatable-data)
#   SEGMENT_DIR    if set, also write segmented output here
#                  → {SEGMENT_DIR}/{level}/{org_slug}/meetings.json
#                  e.g. SEGMENT_DIR=/output/mi
#   LOG_LEVEL      INFO | DEBUG | WARNING          (default: INFO)

set -euo pipefail

OUTPUT_DIR="${OUTPUT_DIR:-/output}"
OUTPUT_PREFIX="${OUTPUT_PREFIX:-debatable-data}"
LOG_LEVEL="${LOG_LEVEL:-INFO}"

# Default start date = 90 days ago
DEFAULT_START=$(python3 -c "
from datetime import date, timedelta
print((date.today() - timedelta(days=90)).isoformat())
")

SCRAPE_START="${SCRAPE_START:-$DEFAULT_START}"
SCRAPE_END="${SCRAPE_END:-$(date +%Y-%m-%d)}"

# ── build argument list ───────────────────────────────────────────────────────
ARGS=("--start" "$SCRAPE_START" "--end" "$SCRAPE_END")

[[ -n "${SCRAPE_SLUG:-}"  ]] && ARGS+=("--slug"  "$SCRAPE_SLUG")
[[ -n "${SCRAPE_PLACE:-}" ]] && ARGS+=("--place" "$SCRAPE_PLACE")

# ── output filename ───────────────────────────────────────────────────────────
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
SUFFIX=""
[[ -n "${SCRAPE_SLUG:-}"  ]] && SUFFIX="_${SCRAPE_SLUG}"
[[ -n "${SCRAPE_PLACE:-}" ]] && SUFFIX="_$(echo "$SCRAPE_PLACE" | tr ' ' '_' | tr '[:upper:]' '[:lower:]')"

OUTFILE="${OUTPUT_DIR}/${OUTPUT_PREFIX}${SUFFIX}_${TIMESTAMP}.json"
LATEST="${OUTPUT_DIR}/${OUTPUT_PREFIX}${SUFFIX}_latest.json"

mkdir -p "$OUTPUT_DIR"

# ── run ───────────────────────────────────────────────────────────────────────
echo "[$(date -Iseconds)] debatable-data starting"
echo "  range  : $SCRAPE_START → $SCRAPE_END"
echo "  slug   : ${SCRAPE_SLUG:-ALL}"
echo "  place  : ${SCRAPE_PLACE:-ALL}"
echo "  output : $OUTFILE"

SEGMENT_ARGS=()
[[ -n "${SEGMENT_DIR:-}" ]] && SEGMENT_ARGS+=("--segment-dir" "$SEGMENT_DIR")

python3 -u run.py "${ARGS[@]}" --out "$OUTFILE" "${SEGMENT_ARGS[@]}"

# Stable latest symlink
ln -sf "$(basename "$OUTFILE")" "$LATEST"

# Summary
ASSET_COUNT=$(python3 -c "
import json
try:
    data = json.load(open('$OUTFILE'))
    print(len(data))
except Exception as e:
    print('?', e)
")

echo "[$(date -Iseconds)] done"
echo "  assets : $ASSET_COUNT"
echo "  file   : $OUTFILE"
echo "  latest : $LATEST"
