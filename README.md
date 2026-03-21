# debatable-data — Barry / Kent County Scrapers

Python scrapers for local government meeting data in Hastings, Barry County, and Grand Rapids / Kent County, Michigan.

## Quick start

```bash
pip install -r requirements.txt

# Run everything
python run.py --out output.json

# Run just Hastings bodies
python run.py --place Hastings --out hastings.json

# Run Barry County, last 90 days
python run.py --place "Barry County" --start 2026-01-01

# Run a single body
python run.py --slug hastings-township-mi
```

## Project layout

```
debatable-data/
├── run.py                          ← entrypoint, reads registry + runs scrapers
├── requirements.txt
├── normalize/
│   └── schema.py                   ← MeetingAsset dataclass (shared output format)
├── scrapers/
│   ├── platforms/
│   │   └── primegov.py             ← Grand Rapids (JSON API, works for any PrimeGov body)
│   └── direct/
│       ├── barry_county.py         ← Barry County custom PHP site
│       ├── hastings_city.py        ← City of Hastings WordPress site
│       ├── hastings_township.py    ← Hastings Charter Township static site
│       └── kent_county.py          ← Kent County OnBase/AgendaOnline
└── registry/
    └── michigan.yaml               ← contribution interface — add a body here
```

## Adding a new body

1. Add an entry to `registry/michigan.yaml` (3–6 lines of YAML).
2. If it's on a known platform (PrimeGov, BoardDocs, etc.) you're done.
3. If it's a custom site, add a scraper module in `scrapers/direct/` and register it in `DIRECT_SCRAPERS` in `run.py`.

## What each scraper returns

Every scraper returns `list[MeetingAsset]`. Each asset has:

| Field | Example |
|---|---|
| `org_slug` | `"hastings-city-mi"` |
| `body_name` | `"Hastings Planning Commission"` |
| `place` | `"Hastings"` |
| `asset_type` | `"agenda"` / `"minutes"` / `"notice"` |
| `meeting_date` | `"2026-02-03"` |
| `title` | `"Hastings Planning Commission Agenda 2026-02-03"` |
| `url` | `"https://www.hastingsmi.gov/wp-content/uploads/..."` |
| `source_url` | page the document was found on |

The document URLs are the **document discovery layer** — exactly what civic-scraper provides for CivicPlus bodies. PDF content extraction (individual agenda items, vote records) is the next phase, handled by `parsers/agenda_pdf.py` (not yet built — use pdfplumber).

## Platform notes

| Body | Platform | Strategy |
|---|---|---|
| Grand Rapids | PrimeGov | Direct JSON API — structured data, no PDF needed |
| Kent County | OnBase | HTML scrape of AgendaOnline listing |
| Barry County | Custom PHP | httpx + BeautifulSoup on meeting materials page |
| City of Hastings | WordPress | Board pages + WP REST API for notices |
| Hastings Township | Static HTML | Simple PDF link extraction from /minutes.html |

## Scraping school districts (next step)

Hastings Area Schools and Thornapple Kellogg both likely use BoardDocs.
Check: `https://go.boarddocs.com/mi/<district_id>/Board.nsf/Public`
If confirmed, add to registry with `platform: boarddocs` and build
`scrapers/platforms/boarddocs.py` — one scraper serves all districts.

---

## Docker

### Build

```bash
docker build -t debatable-data:latest .
```

### Run manually (one-shot)

```bash
# All bodies, last 90 days, dump JSON to ./data/output/
docker run --rm \
  -v $(pwd)/data/output:/output \
  debatable-data:latest

# Just Barry County
docker run --rm \
  -v $(pwd)/data/output:/output \
  -e SCRAPE_PLACE="Barry County" \
  debatable-data:latest

# Single body + custom date range
docker run --rm \
  -v $(pwd)/data/output:/output \
  -e SCRAPE_SLUG=hastings-township-mi \
  -e SCRAPE_START=2026-01-01 \
  debatable-data:latest
```

### Run with docker compose (dev / manual)

```bash
docker compose run --rm scraper
docker compose run --rm -e SCRAPE_PLACE=Hastings scraper
```

### Output files

Every run writes two files to the mounted output directory:

```
/output/debatable-data_20260320_020001.json   ← timestamped archive
/output/debatable-data_latest.json            ← stable symlink, always the newest run
```

Your downstream consumer (Perl app, database loader, etc.) should always read `*_latest.json`. The timestamped files are kept for 30 days then rotated by the cron script.

---

## Cron setup on your VM

### 1. Copy the project to your VM

```bash
git clone <your-repo> /opt/debatable-data
cd /opt/debatable-data
docker build -t debatable-data:latest .
```

### 2. Create the output directory

```bash
sudo mkdir -p /var/data/debatable-data
sudo chown $USER:$USER /var/data/debatable-data
```

### 3. Test a manual run

```bash
OUTPUT_DIR=/var/data/debatable-data \
  /opt/debatable-data/cron/docker-run-cron.sh
```

### 4. Add crontab entries

```bash
crontab -e
```

Paste the lines you want:

```cron
# Full scrape nightly at 2 AM
0 2 * * * /opt/debatable-data/cron/docker-run-cron.sh >> /var/log/debatable-data.log 2>&1

# Hastings-only every 6 hours (for faster turnaround on local community)
0 */6 * * * SCRAPE_PLACE="Hastings" /opt/debatable-data/cron/docker-run-cron.sh >> /var/log/debatable-data-hastings.log 2>&1
```

### 5. Re-build after registry changes

When you add a new body to `michigan.yaml`:

```bash
cd /opt/debatable-data
git pull
docker build -t debatable-data:latest .
```

The registry is also mounted live in docker-compose so you can edit it without rebuilding during dev.

### Environment variable reference

| Variable | Default | Description |
|---|---|---|
| `SCRAPE_SLUG` | _(all)_ | Run only this `org_slug` |
| `SCRAPE_PLACE` | _(all)_ | Run only bodies in this place |
| `SCRAPE_START` | 90 days ago | Earliest meeting date to fetch |
| `SCRAPE_END` | today | Latest meeting date to fetch |
| `OUTPUT_DIR` | `/output` (container), `/var/data/debatable-data` (cron script) | Where JSON files are written |
| `OUTPUT_PREFIX` | `debatable-data` | Filename prefix |
| `KEEP_DAYS` | `30` | Days of timestamped files to retain before rotation |
| `LOG_LEVEL` | `INFO` | Python logging level (`DEBUG`, `INFO`, `WARNING`) |
| `IMAGE` | `debatable-data:latest` | Docker image to run (cron script) |

---

## Docker / cron deployment

### Build once

```bash
cd /opt/debatable-data
docker build -t debatable-data:latest .
```

### Run manually

```bash
# Everything, last 90 days → ~/debatable-data/output/
docker compose run --rm scraper

# Single body
docker compose run --rm -e SCRAPE_SLUG=hastings-city-mi scraper

# Custom date range
docker compose run --rm -e SCRAPE_START=2026-01-01 -e SCRAPE_END=2026-03-31 scraper
```

### Install for cron on your VM

```bash
# 1. Build the image
docker build -t debatable-data:latest .

# 2. Create host output dir
mkdir -p /var/data/debatable-data

# 3. Install the cron runner
cp docker-run-cron.sh /usr/local/bin/debatable-data-run
chmod +x /usr/local/bin/debatable-data-run

# 4. Add to crontab (crontab -e):
#    0 2 * * * /usr/local/bin/debatable-data-run >> /var/log/debatable-data.log 2>&1
```

### Output files

Each run writes two files to the host output dir:

```
/var/data/debatable-data/
  debatable-data_20260320_020015.json   ← timestamped archive
  debatable-data_latest.json            ← stable symlink, always current
```

To narrow output by body, pass `SCRAPE_SLUG` — the symlink then carries
the slug:
```
debatable-data_hastings-city-mi_20260320_020015.json
debatable-data_hastings-city-mi_latest.json
```

### Re-deploy after editing scrapers

```bash
docker build -t debatable-data:latest .   # rebuild
# cron picks up the new image automatically on next run
```

### Edit michigan.yaml without rebuilding

Mount the registry directory live (already set in docker-compose.yml):
```yaml
volumes:
  - ./registry:/app/registry:ro
```
Or set `HOST_REGISTRY_DIR=/opt/debatable-data/registry` in
`docker-run-cron.sh` and the cron job will use it too.
