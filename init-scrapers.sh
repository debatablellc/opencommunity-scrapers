#!/bin/bash
# OpenCommunity Scraper Process Setup & Initialization
# Usage: ./init-scrapers.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="${SCRIPT_DIR}"
OPENCOMMUNITY="${BASE}/opencommunity"
OUTPUT_DIR="${BASE}/output"
LOGS_DIR="${BASE}/logs"
SCRAPERS_CONFIG="${OPENCOMMUNITY}/registry/mi.yaml"

echo "=========================================="
echo "OpenCommunity Michigan Scraper Processes"
echo "=========================================="
echo ""
echo "Initializing scraper directories..."

# Create directory structure
mkdir -p \
    "${OUTPUT_DIR}/mi" \
    "${OUTPUT_DIR}/mi/archive" \
    "${LOGS_DIR}" \
    "${LOGS_DIR}/scraper-processes" \
    "${LOGS_DIR}/batch-runs"

echo "✓ Directory structure created"
echo ""

# Check if registry exists
if [ ! -f "$SCRAPERS_CONFIG" ]; then
    echo "ERROR: Registry file not found: ${SCRAPERS_CONFIG}"
    exit 1
fi

TOTAL_BODIES=$(grep -c '^\s*name:' "$SCRAPERS_CONFIG" 2>/dev/null || echo "0")
echo "Registry found: ${SCRAPERS_CONFIG}"
echo "Total Michigan bodies in registry: $TOTAL_BODIES"
echo ""

echo "Creating process tracking files..."

# Initialize process tracker
cat > "${LOGS_DIR}/scraper-processes/.tracker" << 'TRACKER_EOF'
# Scraper Process Tracker
# Format: slug|status|last_run|record_count|notes
# status: pending | running | completed | failed | skipped
TRACKER_EOF

echo "✓ Process tracker initialized"

echo ""
echo "Creating batch run templates..."

# Create batch run template for priority 1 bodies
cat > "${LOGS_DIR}/batch-runs/priority-1-template.txt" << 'BATCH_EOF'
# Priority 1 Batch Run Template
# Bodies with high traffic / high importance
# Format: BODY_NAME > START_DATE > END_DATE
BATCH_EOF

echo "✓ Batch templates created"

# Create run script
cat > "${BASE}/opencommunity/run-mi-scraper.sh" << 'RUNSCRAP_EOF'
#!/bin/bash
# Run a single Michigan scraper body
# Usage: ./run-mi-scraper.sh <org_slug> <start_date> <end_date>

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUTPUT_DIR="${SCRIPT_DIR}/output/mi"
LOGS_DIR="${SCRIPT_DIR}/logs/mi-scraper"
REGISTRY="${SCRIPT_DIR}/opencommunity/registry/mi.yaml"

SLUG=${1:-}
START=${2:-$(date -d "3 years ago" +"%Y-%m-%d")}
END=${3:-$(date +"%Y-%m-%d")}

if [ -z "$SLUG" ]; then
    echo "Usage: $0 <org_slug> [start_date] [end_date]"
    echo ""
    echo "Examples:"
    echo "  $0 grand-rapids-mi          (uses latest date range)"
    echo "  $0 ottawa-county-mi 2023-01-01"
    echo "  $0 detroit-mi 2020-06-01 2024-12-31"
    exit 1
fi

mkdir -p "$OUTPUT_DIR/$SLUG"
LOGFILE="${LOGS_DIR}/${SLUG}.log"

echo "=== Scraper Process: $SLUG ===" > "$LOGFILE"
echo "Start: $START, End: $END" >> "$LOGFILE"
echo "Date: $(date)" >> "$LOGFILE"
echo "" >> "$LOGFILE"

cd "${SCRIPT_DIR}/opencommunity"
python3 run.py --slug "$SLUG" --start "$START" --end "$END" 2>&1 | tee -a "$LOGFILE"

# Update tracker
STATUS="completed"
COUNT=$(ls "${OUTPUT_DIR}/${SLUG}"/*.jsonl 2>/dev/null | head -1 | xargs grep -c '^\|' 2>/dev/null || echo "unknown")
echo "$SLUG|$STATUS|$(date +%Y-%m-%d|%H:%M:%S)|$COUNT|" >> "${LOGS_DIR}/scraper-processes/.tracker"

echo "" >> "$LOGFILE"
echo "=== Process Complete ===" >> "$LOGFILE"

echo "Scraper finished for: $SLUG"
RUNSCRAP_EOF
chmod +x "${BASE}/opencommunity/run-mi-scraper.sh"

echo "✓ Run script created: ${BASE}/opencommunity/run-mi-scraper.sh"
echo ""

# Create batch runner
cat > "${BASE}/opencommunity/batch-run.sh" << 'BATCHEOF'
#!/bin/bash
# Batch scrape Michigan bodies
# Usage: ./batch-run.sh <range>

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REGISTRY="${SCRIPT_DIR}/registry/mi.yaml"
TRACKER="${SCRIPT_DIR}/logs/mi-scraper/scraper-processes/.tracker"
STATUS_FILE="${SCRIPT_DIR}/logs/mi-scraper/status.txt"

RANGE=${1:-"all"}

echo "Batch Run: ${RANGE}"
echo "Date: $(date)" > "${STATUS_FILE}"
echo "" >> "${STATUS_FILE}"

if [ "$RANGE" == "priority1" ]; then
    echo "Scraping priority 1 bodies..."
    # Extract first 10 priority 1 or priority 2 bodies
    grep -B7 '^\s*priority: 1\|^\s*priority: 2' "$REGISTRY" | \
        grep -E '^\s*- name:' | \
        head -10 | \
        sed 's/.*name: "\(.*\)".*/\1/' | \
    while read BODY_NAME; do
        STATUS=$(grep "org_slug:" <<< "PLACEHOLDER" || echo "")
        
        # Get org_slug for this body
        ORG_SLUG=$(grep -A6 "name: \"${BODY_NAME}\"" "$REGISTRY" | grep org_slug | head -1 | sed 's/.*org_slug: "\(.*\)".*/\1/')
        
        if [ -z "$ORG_SLUG" ]; then
            echo "Could not find slug for: $BODY_NAME"
            sleep 2
            continue
        fi
        
        echo ">>> Scraping: $BODY_NAME ($ORG_SLUG)"
        mkdir -p "${STATUS_DIR:-$SCRIPT_DIR}/output/mi/$ORG_SLUG"
        
        # Determine date range based on priority
        PRIORITY=$(grep -A10 "name: \"${BODY_NAME}\"" "$REGISTRY" | grep 'priority:' | head -1)
        START=$(date -d "5 years ago" +"%Y-%m-%d")
        if [[ "$PRIORITY" == *"priority: 1"* ]]; then
            END=$(date +"%Y-%m-%d")
        elif [[ "$PRIORITY" == *"priority: 2"* ]]; then
            END=$(date -d "365 days ago" +"%Y-%m-%d")
        else
            END=$(date -d "2 years ago" +"%Y-%m-%d")
        fi
        
        echo "Range: $START to $END"
        
        # Run the scraper
        cd "${SCRIPT_DIR}/opencommunity"
        python3 run.py --slug "$ORG_SLUG" --start "$START" 2>&1 | \
            grep -E '^(Scraping|Wrote records|Found)'\| tail -5 || true
        
        COUNT=$(ls "${STATUS_DIR:-$SCRIPT_DIR}/output/mi/$ORG_SLUG"/*.jsonl 2>/dev/null \
            | head -1 2>/dev/null \
            | xargs grep -c '^\|' 2>/dev/null \
            || echo "0")
        
        echo "Records: $COUNT" >> "${STATUS_FILE}"
        
        # Add to tracker
        [ -n "$ORG_SLUG" ] && {
            STATUS="completed"
            [ "$COUNT" == "0" ] && STATUS="completed (no data)" || STATUS="completed ($COUNT records)"
            echo "$ORG_SLUG|$STATUS|$(date +"%Y-%m-%d")|0|" >> "${SCRIPT_DIR}/logs/mi-scraper/scraper-processes/.tracker"
        }
        
        sleep 2
    done
    
elif [ "$RANGE" == "top10" ]; then
    echo "Scraping top bodies by priority..."
    # Top 10 bodies from registry
    grep -B7 '^\s*priority:' "$REGISTRY" | \
        grep -E '^\s*- name:' | \
        head -10 | \
        sed 's/.*name: "\(.*\)".*/\1/' | \
    while read BODY_NAME; do
        ORG_SLUG=$(grep -A6 "name: \"${BODY_NAME}\"" "$REGISTRY" | grep org_slug | head -1 | sed 's/.*org_slug: "\(.*\)".*/\1/')
        
        if [ -z "$ORG_SLUG" ]; then
            continue
        fi
        
        echo ">>> Scraping: $BODY_NAME ($ORG_SLUG)"
        mkdir -p "${STATUS_DIR:-$SCRIPT_DIR}/output/mi/$ORG_SLUG"
        
        START=$(date -d "3 years ago" +"%Y-%m-%d")
        END=$(date +"%Y-%m-%d")
        
        cd "${SCRIPT_DIR}/opencommunity"
        python3 run.py --slug "$ORG_SLUG" --start "$START" 2>&1 | \
            grep -E '^(Scraping|Wrote records)'\| tail -3 || true
        
        sleep 1
    done

fi

echo "" >> "${STATUS_FILE}"
echo "Batch run complete." >> "${STATUS_FILE}"
BATCHEOF
chmod +x "${BASE}/opencommunity/batch-run.sh"

echo "✓ Batch runner created: ${BASE}/opencommunity/batch-run.sh"
echo ""

# Create README for scraper processes
cat > "${LOGS_DIR}/README.md" << 'README_EOF'
# Michigan Scraper Processes Directory

This directory contains all running and scheduled scraper processes.

## Process Files

- `.tracker` - Current status of all scrapers (slug|status|last_run|count|notes)
- `p1-*.log` - Priority 1 body scrapes
- `p2-*.log` - Priority 2 body scrapes  
- `p3-*.log` - Lower priority bodies
- `batch-{date}.log` - Batch run logs

## Status Summary

Run this to see all scraper statuses:
```bash
grep -v '^#' "${LOGS_DIR}/.tracker" | awk -F'|' '{printf "%-45s | %-10s | %s\n", $1, $2, $3}'
```

## Quick Actions

Start a priority 1 scrape:
```bash
cd /home/trent/opencommunity
./run-mi-scraper.sh grand-rapids-mi
```

Run top bodies batch:
```bash
./batch-run.sh top10
```

View all running processes:
```bash
grep -v '^#' "${LOGS_DIR}/.tracker" | awk '{printf "%s\t%s\t%s\n", $1, $2, $3}'
```

README_EOF

echo "✓ Documentation created"
echo ""

# Display summary
cat >> "${STATUS_FILE}" << EOF
Initial setup complete at $(date)
==========================================
Registry: ${SCRAPERS_CONFIG}
Total bodies: $TOTAL_BODIES
Output directory: ${OUTPUT_DIR}/mi
Log directory: ${LOGS_DIR}/scraper-processes/

To start a scraper:
  ./run-mi-scraper.sh <org_slug> [start] [end]

Examples:
  ./run-mi-scraper.sh grand-rapids-mi
  ./run-mi-scraper.sh ottawa-county-mi 2023-01-01
  ./batch-run.sh top10

To view status:
  cat ${LOGS_DIR}/.tracker | grep -v '^#'

EOF

echo "Status summary file created."
echo ""
echo "=========================================="
echo "All scraper processes initialized!"
echo "=========================================="