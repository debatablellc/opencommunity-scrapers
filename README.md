# OpenCommunity Project

**A unified, normalized data feed for local government meeting records.**

opencommunity-scrapers collects agendas, minutes, packets, and public notices from county boards, city commissions, townships, and school districts — normalizes everything into a single JSON schema — and exports to DuckDB and Parquet for data analysis.

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)
**License:** MIT

---

## What this is

Local governments publish consequential decisions — rezonings, permit applications, tax abatements, votes — across hundreds of municipal websites in incompatible formats. Most are buried behind different CMSes, PDF portals, and agenda systems.

OpenCommunity scrapers these sources and produces:

- **A normalized JSON record** for every meeting document: agenda, minutes, packet, notice
- **Structured tags** applied at scrape time: body type, topic keywords, asset type
- **PDF content extraction**: planning/zoning cases, vote records, public comments extracted from document text
- **DuckDB + Parquet export** for data analysis — query 13,000+ records with SQL in seconds

The output schema is stable and designed to be the same whether the source is a Michigan township using Ameriscan Documents-on-Demand or a California city using Legistar.

---

## Current coverage — Michigan (Kent & Barry County)

**23 bodies | 13,000+ meeting records | 140+ sub-bodies**

| County | Bodies | Records | Planning Commission Records |
|---|---|---|---|
| Kent County | 16 (incl. Grandville) | ~10,000+ | ~1,800+ |
| Barry County | 7 | ~3,000+ | ~300+ |

<details>
<summary>Full body list</summary>

**Kent County**
- Kent County Board of Commissioners
- Grand Rapids City Commission (PrimeGov)
- East Grand Rapids City Commission (CivicEngage)
- City of Kentwood (Revize CMS)
- City of Wyoming — 16 sub-bodies (DNN)
- City of Grandville (Ameriscan DoD)
- City of Rockford (Revize CMS)
- City of Lowell (Revize CMS)
- Cascade Charter Township — 10 sub-bodies (MuniCMS)
- Ada Township — 6 sub-bodies (Ameriscan DoD)
- Alpine Charter Township (Revize CMS)
- Byron Township — 3 sub-bodies (Ameriscan DoD)
- Caledonia Charter Township (CivicEngage)
- Gaines Charter Township (Revize CMS)
- Grand Rapids Public Schools (BoardDocs)
- Forest Hills Public Schools (BoardBook)

**Barry County**
- Barry County Board of Commissioners — 97 sub-bodies (Revize CMS)
- Barry County Road Commission (WordPress)
- City of Hastings (WordPress)
- Hastings Charter Township (Static HTML)
- Thornapple Kellogg Schools (BoardDocs)
- Delton Kellogg Schools (BoardDocs)
- Hastings Area Schools — *pending Thrillshare scraper*

</details>

**Platform support** (any body on these platforms can be added in minutes):

| Platform | Used by |
|---|---|
| CivicEngage | Municipalities statewide |
| PrimeGov | Grand Rapids, larger cities |
| BoardDocs | School boards, county commissions |
| BoardBook | School boards |
| Ameriscan Documents-on-Demand | Townships, smaller cities |
| Revize CMS | Cities and townships |
| MuniCMS | Cascade Township and similar |

---

## Quick start

### Python (local)

```bash
pip install httpx beautifulsoup4 pyyaml pdfplumber duckdb pyarrow

# Run all bodies (last 90 days)
python run.py --segment-dir output/mi

# Run a single body
python run.py --slug ada-township-mi --segment-dir output/mi

# Run a county
python run.py --place "Kent County" --segment-dir output/mi

# Run with a full date range (first-time historical pull)
python run.py --start 2020-01-01 --segment-dir output/mi
```

### Docker (zero setup)

```bash
# Build
docker build -t opencommunity-scrapers:latest .

# Run everything: scrape → extract PDFs → export DuckDB + Parquet
docker run --rm \
  -v $(pwd)/output:/output \
  opencommunity-scrapers:latest

# Single body
docker run --rm \
  -v $(pwd)/output:/output \
  -e SCRAPE_SLUG=ada-township-mi \
  opencommunity-scrapers:latest

# Single county
docker run --rm \
  -v $(pwd)/output:/output \
  -e SCRAPE_PLACE="Barry County" \
  opencommunity-scrapers:latest

# Date range
docker run --rm \
  -v $(pwd)/output:/output \
  -e SCRAPE_START=2024-01-01 \
  opencommunity-scrapers:latest

# Skip PDF extraction (faster, just meeting metadata)
docker run --rm \
  -v $(pwd)/output:/output \
  -e EXTRACT_PDFS=false \
  opencommunity-scrapers:latest
```

### Docker Compose (recommended for local dev)

```bash
docker compose run --rm scraper
```

Edit `docker-compose.yml` to set `SCRAPE_PLACE`, `SCRAPE_SLUG`, or date ranges without rebuilding.

---

## Outputs

Every run produces three output types:

### 1. Per-org segmented JSON

```
output/mi/
  county/kent-county-mi/meetings.json
  city/grand-rapids-mi/meetings.json
  township/ada-township-mi/meetings.json
  school/forest-hills-public-schools-mi/meetings.json
  ...
```

Each `meetings.json` is a list of records conforming to the output schema below.

### 2. DuckDB database

```
output/opencommunity.duckdb
```

Query with `duckdb` CLI or any DuckDB client. Pre-built views:

```sql
-- All planning commission records
SELECT body_name, meeting_date, title FROM planning_records ORDER BY meeting_date DESC;

-- Data center activity (after PDF extraction)
SELECT body_name, meeting_date, title FROM dc_activity ORDER BY meeting_date DESC;

-- Records with extracted PDF content
SELECT body_name, COUNT(*) FROM extracted_records GROUP BY 1;

-- Tag frequency
SELECT tag, COUNT(*) AS n FROM (SELECT UNNEST(tags) AS tag FROM meetings) GROUP BY 1 ORDER BY 2 DESC;

-- Planning commission records by org
SELECT org_slug, COUNT(*) FROM meetings
WHERE list_contains(tags, 'planning-commission')
GROUP BY 1 ORDER BY 2 DESC;
```

### 3. Parquet file

```
output/opencommunity.parquet
```

Works directly with Pandas, Polars, DuckDB, Spark, or any analytics tool:

```python
import pandas as pd
df = pd.read_parquet("output/opencommunity.parquet")
print(df[df["tags"].apply(lambda t: "planning-commission" in t)])
```

```python
import polars as pl
df = pl.read_parquet("output/opencommunity.parquet")
df.filter(pl.col("tags").list.contains("data-center"))
```

---

## Output schema

```json
{
  "org_slug":     "ada-township-mi",
  "body_name":    "Ada Township Planning Commission",
  "place":        "Ada Township",
  "state":        "mi",
  "level":        "township",
  "asset_type":   "packet",
  "meeting_date": "2026-03-17",
  "title":        "Ada Township Planning Commission Packet — 2026-03-17",
  "url":          "https://adatwpmi.documents-on-demand.com/Document/abc123/pc-packet-03172026.pdf",
  "source_url":   "https://adatwpmi.documents-on-demand.com/",
  "scraped_at":   "2026-03-21T10:00:00Z",
  "tags":         ["packet", "planning-commission", "zoning"]
}
```

`asset_type`: `agenda` | `minutes` | `packet` | `notice` | `document`

After PDF extraction, records gain an `extracted` field:

```json
{
  "extracted": {
    "page_count": 22,
    "cases": [
      {
        "case_number": "26-0042",
        "applicant":   "Example Computing LLC",
        "address":     "7200 Cascade Rd SE",
        "parcel":      "41-18-28-200-001",
        "requested_action": "Special Use Permit — data center computing campus",
        "topics":      ["data-center", "special-use"]
      }
    ],
    "vote_records": [
      { "mover": "Smith", "seconder": "Jones", "yeas": 4, "nays": 2, "result": "MOTION CARRIED" }
    ],
    "public_comments": [
      { "name": "Jane Resident", "address": "123 Main St", "topic": "expressed concerns about noise and water use" }
    ],
    "agenda_items": [
      { "section": "New Business", "number": "2", "item": "Data Centers Amendment Discussion" }
    ]
  }
}
```

See `normalize/tagger.py` for the full tag vocabulary.

---

## PDF extraction

Most meeting records link to PDFs. For accessible PDFs (those not behind authentication or JavaScript rendering), the extraction pipeline parses document text and adds structured content to each record:

```bash
# Run after scraping
python -m extract.pdf_extract --segment-dir output/mi

# Single org
python -m extract.pdf_extract --input output/mi/township/ada-township-mi/meetings.json

# Test a single URL
python -m extract.pdf_extract --url https://example.com/minutes.pdf --asset-type minutes
```

**PDF accessibility by platform:**

| Platform | PDF accessible | Notes |
|---|---|---|
| Ameriscan DoD (Ada, Byron, Grandville) | Yes | Direct PDF URLs |
| Revize CMS (Kentwood, Alpine, Gaines, Rockford, Lowell) | Yes | CDN-hosted PDFs |
| MuniCMS (Cascade Township) | Yes | .aspx URLs serve PDFs |
| Static HTML / WordPress (Hastings bodies) | Yes | Direct links |
| BoardDocs (school boards) | No | Requires auth |
| PrimeGov (Grand Rapids) | No | JS-rendered |
| OnBase (Kent County) | No | Session auth required |
| DNN (Wyoming) | No | JS-rendered |

---

## Data center tracking

The pipeline has first-class support for tracking data center activity in local government records. This is the current focus for West Michigan — hyperscale AI data centers are being proposed across Kent County townships, with the same global pattern appearing in Ireland, the Netherlands, Northern Virginia, and Singapore.

**At scrape time** (from document titles and body names):
- `data-center` — agendas mentioning data centers, server farms, hyperscale computing
- `moratorium` — discussions of temporary permit pauses
- `tax-abatement` — PA 198 Industrial Facilities Exemptions, MEGA credits
- `energy` — megawatt-scale discussions, substation upgrades

**After PDF extraction** (from document text):
- Planning case numbers: applicant, address, parcel, requested action
- Case topics tagged: `data-center`, `rezoning`, `special-use`, `site-plan`, `variance`
- Vote records with mover/seconder and result
- Public comment text from named speakers

**Generate a report:**

```bash
# All DC activity
python -m tools.datacenter_report --segment-dir output/mi

# Recent only
python -m tools.datacenter_report --segment-dir output/mi --since 2024-01-01

# Moratoriums only
python -m tools.datacenter_report --segment-dir output/mi --tag moratorium

# Machine-readable JSON
python -m tools.datacenter_report --segment-dir output/mi --format json

# Query via DuckDB after export
duckdb output/opencommunity.duckdb \
  "SELECT body_name, meeting_date, title FROM dc_activity ORDER BY meeting_date DESC"
```

---

## Adding a body

**If it's on a supported platform**, add an entry to `registry/michigan.yaml`:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  level: township
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2
```

**If it's a custom site**, write a scraper in `scrapers/direct/` and register it in `DIRECT_SCRAPERS` in `run.py`. See `scrapers/direct/hastings_township.py` for the simplest example.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide.

---

## Scheduled runs

### cron

```bash
# Every Monday at 6am — scrape + extract + export
0 6 * * 1 cd /opt/opencommunity-scrapers && python run.py --start $(date -d '14 days ago' +%Y-%m-%d) --segment-dir output/mi && python -m extract.pdf_extract --segment-dir output/mi && python -m tools.export --segment-dir output/mi --output output/opencommunity --format both
```

### Docker cron

```bash
# Build once
docker build -t opencommunity-scrapers:latest .

# Run weekly (add to system crontab or use your scheduler)
0 6 * * 1 docker run --rm \
  -v /data/opencommunity:/output \
  -e SCRAPE_START=$(date -d '14 days ago' +%Y-%m-%d) \
  opencommunity-scrapers:latest
```

---

## Analysis examples

After running the full pipeline, the DuckDB file enables fast SQL analysis:

```bash
# Open interactive DuckDB shell
duckdb output/opencommunity.duckdb

# Record counts by body
SELECT org_slug, COUNT(*) n FROM meetings GROUP BY 1 ORDER BY 2 DESC;

# All planning commission records since 2024
SELECT body_name, meeting_date, title
FROM planning_records
WHERE meeting_date >= '2024-01-01'
ORDER BY meeting_date DESC;

# How many records have been PDF-extracted?
SELECT org_slug, COUNT(*) extracted
FROM extracted_records GROUP BY 1 ORDER BY 2 DESC;

# Bodies with data center activity
SELECT DISTINCT body_name, meeting_date, title
FROM dc_activity
ORDER BY meeting_date DESC;

# Tag co-occurrence: what usually appears with 'data-center'?
SELECT co_tag, COUNT(*) n
FROM (SELECT UNNEST(tags) AS co_tag FROM meetings WHERE list_contains(tags, 'data-center'))
GROUP BY 1 ORDER BY 2 DESC;

# Voting patterns in extracted minutes
SELECT body_name, result, COUNT(*) n
FROM (
  SELECT body_name, json_extract_string(v, '$.result') AS result
  FROM (
    SELECT body_name, UNNEST(json_extract(vote_records, '$[*]')) AS v
    FROM extracted_records WHERE vote_records IS NOT NULL
  )
)
GROUP BY 1, 2 ORDER BY 1, 3 DESC;
```

---

## Docs

| Document | Contents |
|---|---|
| [`docs/data-center-context.md`](docs/data-center-context.md) | West Michigan AI data center debate: costs, benefits, community responses, how to engage |
| [`docs/project-overview.pdf`](docs/project-overview.pdf) | What is OpenCommunity, why it matters, coverage and roadmap |
| [`docs/technical-reference.pdf`](docs/technical-reference.pdf) | Output schema, tag vocabulary, PDF extraction, platform internals, DuckDB/Parquet export, CLI reference |
| [`docs/contributor-guide.pdf`](docs/contributor-guide.pdf) | How to add a body, write a scraper, extend the tag vocabulary |

---

## Contributing

OpenCommunity grows by community contribution. Every township Planning Commission added is public infrastructure for the people who live there.

We especially want help with:
- **Adding Michigan townships** not yet covered (Vergennes, Solon, Oakfield, Sparta, Nelson, Assyria, etc.)
- **Building the Thrillshare platform scraper** (needed for Hastings Area Schools and other Apptegy sites)
- **Expanding to other states** — the platform scrapers (CivicEngage, BoardDocs, PrimeGov) work anywhere; only the registry entries are state-specific
- **Improving keyword detection** for data center permit applications, tax abatements, moratoriums
- **Connecting vote records to named officials** so votes can be attributed by person over time

See [CONTRIBUTING.md](CONTRIBUTING.md). Issues and PRs welcome.

---

## License

MIT. Data produced by the scrapers is sourced from public government records.
