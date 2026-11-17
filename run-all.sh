#!/bin/bash
# Scraper Process Runner for OpenCommunity MI scrapes
# Usage: ./run-all.sh [start] [end|auto]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENCOMMUNITY="${SCRIPT_DIR}/opencommunity"
OUTPUT_DIR="${SCRIPT_DIR}/output/mi"
LOGS_DIR="${SCRIPT_DIR}/logs/mi-scraper"
REGISTRY="${OPENCOMMUNITY}/registry/mi.yaml"
RUN_PY="${OPENCOMMUNITY}/run.py"

# Create directories
mkdir -p "$OUTPUT_DIR" "$LOGS_DIR"

# Determine date range
START=${1:-$(date -d "2 years ago" +"%Y-%m-%d")}
END=${2:-$(grep -E '^\s*priority: 1' "$REGISTRY" | head -5 | while read line; do
    # Get bodies with priority 1 scrape their full history
    echo "2016-01-01"
done | tail -1 || echo "$(date -d "2 years ago" +"%Y-%m-%d")")}

# Count total bodies in Michigan
TOTAL_BODIES=$(grep -c '^\s*name:' "$REGISTRY" 2>/dev/null || echo "0")
echo "OpenCommunity MI Scraper Runner"
echo "================================="
echo "Registry: $REGISTRY"
echo "Total bodies: $TOTAL_BODIES"
echo "Date range: $START to $END"
echo ""

# Export for Python
export OPENCOMMUNITY_DATE_RANGE="${START}|${END}"

# Run selected slug or full run
if [ -n "$3" ]; then
    # Single body scrape
    SLUG="$3"
    echo "Scraping single body: $SLUG"
    cd "$OPENCOMMUNITY"
    python3 run.py --slug "${SLUG}" || true
else
    # Batch scrapes for top bodies
    echo "Batch scraping top priority Michigan bodies..."
    
    # Extract top 5-10 priority 1 & 2 bodies
    grep -B7 '^\s*priority: 1\|^\s*priority: 2' "$REGISTRY" | \
        grep -E '^\s*- name:' | \
        head -10 | \
        sed 's/.*name: "\(.*\)".*/\1/' | \
    while read BODY_NAME; do
        ORG_SLUG=$(grep -A7 "name: \"$BODY_NAME\"" "$REGISTRY" | grep org_slug | head -1 | sed 's/.*org_slug: "\(.*\)".*/\1/')
        
        mkdir -p "$OUTPUT_DIR/$ORG_SLUG"
        echo ""
        echo ">>> Scraping: $BODY_NAME ($ORG_SLUG)"
        echo "    Range: $START to $END"
        cd "$OPENCOMMUNITY"
        python3 run.py --slug "$ORG_SLUG" --start "$START" 2>&1 | tail -5 || true
        cd "$SCRIPT_DIR"
        
        # Check if any records were found
        RECORD_COUNT=$(ls "${OUTPUT_DIR}/${ORG_SLUG}"/*.jsonl 2>/dev/null | \
            head -1 | xargs wc -l < /dev/null 2>/dev/null | grep -o '[0-9]*' | tail -1 || echo "0")
        
        if [ -f "${OUTPUT_DIR}/${ORG_SLUG}/latest.jsonl" ]; then
            COUNT=$(grep -c '^\|' "${OUTPUT_DIR}/${ORG_SLUG}/latest.jsonl" 2>/dev/null || echo "unknown")
            echo ""
            echo "    Records found: $COUNT"
        fi
        
        # Brief pause between batch tasks
        sleep 2
    done
    
    echo ""
    echo "================================="
    echo "Batch scraping complete."
fi

echo "Scraper process finished."