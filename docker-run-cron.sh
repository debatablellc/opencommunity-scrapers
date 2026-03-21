#!/usr/bin/env bash
# docker-run-cron.sh
# ------------------
# Cron-friendly runner. Drop this in /etc/cron.d or call directly from
# crontab. Logs to /var/log/debatable-data.log with timestamps.
#
# ── Installation on your VM ───────────────────────────────────────────────────
#
#   1. Copy this project to your VM, e.g. /opt/debatable-data
#   2. Build the image once:
#        cd /opt/debatable-data && docker build -t debatable-data:latest .
#   3. Create the host output dir:
#        mkdir -p /var/data/debatable-data
#   4. Copy this script somewhere permanent:
#        cp docker-run-cron.sh /usr/local/bin/debatable-data-run
#        chmod +x /usr/local/bin/debatable-data-run
#   5. Add to crontab (crontab -e):
#
#        # Run full scrape every night at 2 AM
#        0 2 * * * /usr/local/bin/debatable-data-run >> /var/log/debatable-data.log 2>&1
#
#        # OR run individual bodies on staggered schedules:
#        30 1 * * * SCRAPE_SLUG=hastings-city-mi      /usr/local/bin/debatable-data-run >> /var/log/debatable-data.log 2>&1
#        45 1 * * * SCRAPE_SLUG=barry-county-mi        /usr/local/bin/debatable-data-run >> /var/log/debatable-data.log 2>&1
#        00 2 * * * SCRAPE_SLUG=grand-rapids-mi        /usr/local/bin/debatable-data-run >> /var/log/debatable-data.log 2>&1
#        15 2 * * * SCRAPE_SLUG=hastings-township-mi   /usr/local/bin/debatable-data-run >> /var/log/debatable-data.log 2>&1
#        30 2 * * * SCRAPE_SLUG=kent-county-mi         /usr/local/bin/debatable-data-run >> /var/log/debatable-data.log 2>&1
#
# ── Configuration ─────────────────────────────────────────────────────────────
#   Edit the variables below, or pass them as environment variables when
#   calling this script from cron.

IMAGE="${IMAGE:-debatable-data:latest}"

# Host directory where JSON output files will be written
HOST_OUTPUT_DIR="${HOST_OUTPUT_DIR:-/var/data/debatable-data}"

# Host path to the registry dir (allows editing michigan.yaml without rebuild)
# Set to "" to use the registry baked into the image
HOST_REGISTRY_DIR="${HOST_REGISTRY_DIR:-}"

# Scrape filters (empty = run all)
SCRAPE_SLUG="${SCRAPE_SLUG:-}"
SCRAPE_PLACE="${SCRAPE_PLACE:-}"
SCRAPE_START="${SCRAPE_START:-}"    # empty = 90-day default in entrypoint.sh
SCRAPE_END="${SCRAPE_END:-}"

# Log level
LOG_LEVEL="${LOG_LEVEL:-INFO}"

# ── prep ──────────────────────────────────────────────────────────────────────
set -euo pipefail
mkdir -p "$HOST_OUTPUT_DIR"

# ── build docker run args ─────────────────────────────────────────────────────
DOCKER_ARGS=(
    run --rm
    -v "${HOST_OUTPUT_DIR}:/output"
    -e "OUTPUT_DIR=/output"
    -e "LOG_LEVEL=${LOG_LEVEL}"
)

# Mount live registry if specified
if [[ -n "$HOST_REGISTRY_DIR" ]]; then
    DOCKER_ARGS+=(-v "${HOST_REGISTRY_DIR}:/app/registry:ro")
fi

# Pass optional env vars only when set
[[ -n "$SCRAPE_SLUG"  ]] && DOCKER_ARGS+=(-e "SCRAPE_SLUG=${SCRAPE_SLUG}")
[[ -n "$SCRAPE_PLACE" ]] && DOCKER_ARGS+=(-e "SCRAPE_PLACE=${SCRAPE_PLACE}")
[[ -n "$SCRAPE_START" ]] && DOCKER_ARGS+=(-e "SCRAPE_START=${SCRAPE_START}")
[[ -n "$SCRAPE_END"   ]] && DOCKER_ARGS+=(-e "SCRAPE_END=${SCRAPE_END}")

DOCKER_ARGS+=("$IMAGE")

# ── run ───────────────────────────────────────────────────────────────────────
echo "=== debatable-data $(date -Iseconds) ==="
docker "${DOCKER_ARGS[@]}"
echo "=== done $(date -Iseconds) ==="
