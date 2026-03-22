# OpenCommunity

In March 2026, OpenCommunity flagged Grandville Planning Commission actively drafting a data center zoning amendment — surfaced automatically from a meeting packet, without anyone knowing to look for it. A query across all 23 covered bodies showed three other townships had mentioned data centers or moratoriums in the previous 90 days. Two had already voted.

This is what local government transparency looks like when the data is actually accessible.

OpenCommunity collects agendas, minutes, packets, and public notices from county boards, city commissions, townships, and school districts — normalizes everything into a single schema — and exports to DuckDB and Parquet. 13,000+ records across 23 Michigan governments, queryable in seconds.

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)
**License:** MIT

---

## What this data can tell you

Local governments make the decisions that shape where people live — who gets a rezoning, what tax breaks a developer receives, whether a data center can be built near a school. The records are public. They're posted online. Most of them go unread, because tracking 23 different bodies across 23 different CMSes is work nobody has time for.

With the full corpus queryable:

- Which townships discussed moratoriums in the same quarter a large operator filed for permits
- Bodies that haven't posted minutes in six months — a transparency gap visible only when you can see all of them at once
- How planning commissions vote by body over time, once vote records are extracted from PDFs
- Every record mentioning a specific applicant name, parcel, or case number across all jurisdictions

After PDF extraction, you're querying the primary source — case numbers, applicant names, vote records with mover and seconder, public comment text by named speaker.

This is the local layer. Paired with [OpenStates](https://openstates.org/) (state legislation — PA 198 tax abatements, zoning preemption bills) and [GDELT](https://www.gdeltproject.org/) (global news — what happened in Ireland and the Netherlands when they approved the same facilities a decade ago), it becomes a full vertical slice through a policy question: what is this community actually deciding, in what context, with what precedent?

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

**Platform support** — any body on these platforms can be added with a 6-line YAML entry:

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

# Historical pull
python run.py --start 2020-01-01 --segment-dir output/mi
```

### Docker (zero setup)

```bash
docker build -t opencommunity-scrapers:latest .

# Run everything: scrape → extract PDFs → export DuckDB + Parquet
docker run --rm \
  -v $(pwd)/output:/output \
  opencommunity-scrapers:latest

# Scoped run
docker run --rm \
  -v $(pwd)/output:/output \
  -e SCRAPE_PLACE="Barry County" \
  -e SCRAPE_START=2024-01-01 \
  opencommunity-scrapers:latest
```

Environment variables: `SCRAPE_SLUG`, `SCRAPE_PLACE`, `SCRAPE_START`, `SCRAPE_END`, `EXTRACT_PDFS`, `EXTRACT_MAX`, `EXPORT_FORMAT`.

### Docker Compose (recommended for local dev)

```bash
docker compose run --rm scraper
```

Edit `docker-compose.yml` to set scope, dates, and export format without rebuilding.

---

## Outputs

### 1. Per-org segmented JSON

```
output/mi/
  county/kent-county-mi/meetings.json
  city/grand-rapids-mi/meetings.json
  township/ada-township-mi/meetings.json
  school/forest-hills-public-schools-mi/meetings.json
```

### 2. DuckDB database

```
output/opencommunity.duckdb
```

Pre-built views:

```sql
-- All planning commission records
SELECT body_name, meeting_date, title FROM planning_records ORDER BY meeting_date DESC;

-- Data center activity
SELECT body_name, meeting_date, title FROM dc_activity ORDER BY meeting_date DESC;

-- Records with extracted PDF content
SELECT body_name, COUNT(*) FROM extracted_records GROUP BY 1;

-- Tag frequency across all records
SELECT UNNEST(tags) AS tag, COUNT(*) AS n FROM meetings GROUP BY 1 ORDER BY 2 DESC;
```

### 3. Parquet file

```
output/opencommunity.parquet
```

Works with Pandas, Polars, DuckDB, Spark, or any analytics tool.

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
    ]
  }
}
```

See `normalize/tagger.py` for the full tag vocabulary.

---

## PDF extraction

For accessible PDFs (served from direct URLs without authentication), a second pass extracts structured content:

```bash
python -m extract.pdf_extract --segment-dir output/mi

# Single org
python -m extract.pdf_extract --input output/mi/township/ada-township-mi/meetings.json

# Test a single URL
python -m extract.pdf_extract --url https://example.com/minutes.pdf --asset-type minutes
```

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

The pipeline has first-class support for tracking data center activity through local government channels. West Michigan is seeing the same pattern — hyperscale AI facilities proposed in rapid succession, in townships whose zoning ordinances predate the technology — that Ireland, the Netherlands, and Northern Virginia worked through a decade ago, often without adequate standards in place before approvals were granted.

Tags applied at scrape time from document titles: `data-center`, `moratorium`, `tax-abatement`, `energy`.

After extraction: planning case numbers, applicant names, parcel addresses, vote records, public comment text.

```bash
# All DC activity
python -m tools.datacenter_report --segment-dir output/mi

# Since a date
python -m tools.datacenter_report --segment-dir output/mi --since 2024-01-01

# Moratoriums only
python -m tools.datacenter_report --segment-dir output/mi --tag moratorium

# Machine-readable JSON
python -m tools.datacenter_report --segment-dir output/mi --format json
```

See [`docs/data-center-context.md`](docs/data-center-context.md) for the policy context: costs, benefits, questions every community should be asking, and how the local/state/global layers connect.

---

## Analysis examples

```sql
-- Bodies with data center agenda items, most recent first
SELECT DISTINCT body_name, meeting_date, title
FROM dc_activity ORDER BY meeting_date DESC;

-- Planning commission votes by body and result
SELECT body_name, result, COUNT(*) n
FROM (
  SELECT body_name, json_extract_string(v, '$.result') AS result
  FROM (
    SELECT body_name, UNNEST(json_extract(vote_records, '$[*]')) AS v
    FROM extracted_records WHERE vote_records IS NOT NULL
  )
)
GROUP BY 1, 2 ORDER BY 1, 3 DESC;

-- What co-occurs with 'data-center' in tags?
SELECT co_tag, COUNT(*) n
FROM (SELECT UNNEST(tags) AS co_tag FROM meetings WHERE list_contains(tags, 'data-center'))
GROUP BY 1 ORDER BY 2 DESC;

-- Bodies that haven't posted minutes in 6+ months
SELECT org_slug, MAX(meeting_date) last_minutes
FROM meetings WHERE list_contains(tags, 'minutes')
GROUP BY 1
HAVING last_minutes < CURRENT_DATE - INTERVAL 6 MONTHS
ORDER BY last_minutes;
```

---

## Adding a body

**Supported platform** — add to `registry/michigan.yaml`:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  level: township
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2
```

**Custom site** — write a scraper in `scrapers/direct/` and register it in `DIRECT_SCRAPERS` in `run.py`. See `scrapers/direct/hastings_township.py` for the simplest example.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide.

---

## Scheduled runs

```bash
# Weekly cron: scrape → extract → export
0 6 * * 1 cd /opt/opencommunity-scrapers && \
  python run.py --start $(date -d '14 days ago' +%Y-%m-%d) --segment-dir output/mi && \
  python -m extract.pdf_extract --segment-dir output/mi && \
  python -m tools.export --segment-dir output/mi --output output/opencommunity --format both
```

---

## Docs

| Document | Contents |
|---|---|
| [`docs/data-center-context.md`](docs/data-center-context.md) | West Michigan data center debate: costs, benefits, community responses, local/state/global context |
| [`docs/project-overview.pdf`](docs/project-overview.pdf) | What OpenCommunity is, why it matters, coverage and roadmap |
| [`docs/technical-reference.pdf`](docs/technical-reference.pdf) | Output schema, tag vocabulary, PDF extraction, platform internals, DuckDB/Parquet export, CLI reference |
| [`docs/contributor-guide.pdf`](docs/contributor-guide.pdf) | How to add a body, write a scraper, extend the tag vocabulary |

---

## Contributing

OpenCommunity grows by contribution. The platform scrapers (CivicEngage, BoardDocs, PrimeGov) are already built — adding a new community is a YAML entry.

Areas where help is most needed:
- **Michigan townships** not yet covered — Vergennes, Solon, Oakfield, Sparta, Nelson, Assyria, and others
- **Thrillshare platform scraper** — adds Hastings Area Schools and other Apptegy sites
- **State expansion** — the platform scrapers work anywhere; only the registry is state-specific
- **Vote attribution** — connecting extracted vote records to named officials across time

Issues and PRs welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

---

## License

MIT. Data produced by the scrapers is sourced from public government records.
