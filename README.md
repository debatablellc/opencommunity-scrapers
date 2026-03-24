# OpenCommunity

> **Not a developer?** Start here: [docs/for-newcomers.md](docs/for-newcomers.md)
> **Want to use the tools?** See: [docs/user-guide.md](docs/user-guide.md)

---

In March 2026, three companies filed applications to build data centers in Cascade Township, Michigan. The township board voted on a 6-month construction moratorium. The vote happened. The applicants were named in the meeting packet. Nobody covered it.

OpenCommunity found it automatically.

This project watches every city council, township board, county commission, and school board in West Michigan so you don't have to. When something important happens — a moratorium passes, a tax abatement is proposed, a $215 million development is approved — it surfaces automatically and gets turned into a publishable story brief.

**What it is:** A scraper pipeline that collects, normalizes, and extracts text from government meeting records across 50+ Michigan jurisdictions. Built for [debatable](https://opencommunityproject.org), a local civic news brand.

**What you get:** Meeting agendas, packets, and minutes — with extracted case numbers, applicant names, dollar amounts, vote records, and public comment text — queryable as a single dataset in DuckDB or Parquet, updated twice daily.

**What you can do with it:** Search across all 50 bodies at once, generate social media posts and email newsletters automatically, get notified when something notable happens, or just download the data and ask your own questions.

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)
**License:** MIT

---

### Get started in 3 commands

```bash
pip install -r requirements.txt

# Interactive search — no technical knowledge needed
python3 -m tools.search --interactive --segment-dir output/mi

# Generate this week's news brief
python3 -m tools.digest --segment-dir output/mi --since 7
```

See [docs/for-newcomers.md](docs/for-newcomers.md) for the full introduction, or [docs/user-guide.md](docs/user-guide.md) for all tools.

---

## What this data can tell you

Local governments make the decisions that shape where people live — zoning approvals, tax abatements, special use permits. The records are legally public. They're posted online. Most of them go unread, because tracking 23 different bodies across 23 different portals is work nobody has time for.

With the full corpus queryable:

- Which townships discussed moratoriums in the same quarter a large operator filed for permits
- Bodies that haven't posted minutes in six months — a transparency gap only visible when you can see all of them at once
- How planning commissions vote by body over time, once vote records are extracted from PDFs
- Every record mentioning a specific applicant name, parcel, or case number across all jurisdictions

After PDF extraction, you're querying the primary source — case numbers, applicant names, vote records with mover and seconder, public comment text by named speaker.

This is the local layer. Paired with [OpenStates](https://openstates.org/) (state legislation — PA 198 tax abatements, zoning preemption bills) and [GDELT](https://www.gdeltproject.org/) (global news patterns from communities that faced the same decisions years earlier), it becomes a full vertical slice through a policy question: what is this community actually deciding, in what context, with what precedent?

---

## Current coverage — Michigan

**67 registered bodies | 14,000+ meeting records**

| County | Bodies active | Records |
|---|---|---|
| Kent County | 30 | ~13,000 |
| Barry County | 6 | ~3,000 |
| Statewide (CivicEngage, BoardDocs, BoardBook) | 22 | varies |

<details>
<summary>Full Kent County body list</summary>

**County**
- Kent County Board of Commissioners (OnBase)
- Kent County Road Commission (Revize CMS)

**Cities**
- Grand Rapids City Commission (PrimeGov)
- East Grand Rapids City Commission (CivicEngage)
- City of Kentwood (Revize CMS)
- City of Wyoming — 16 sub-bodies (DNN)
- City of Grandville (Ameriscan DoD)
- City of Rockford (Revize CMS)
- City of Lowell (Revize CMS)

**Townships**
- Cascade Charter Township — 10 sub-bodies (MuniCMS)
- Ada Township — 6 sub-bodies (Ameriscan DoD)
- Alpine Charter Township (Revize CMS)
- Byron Township — 3 sub-bodies (Ameriscan DoD)
- Caledonia Charter Township (CivicEngage)
- Gaines Charter Township (Revize CMS)
- Grand Rapids Charter Township (Revize CMS)
- Nelson Township (Static HTML)
- Algoma Township (CivicWeb)
- Cannon Township (CivicWeb)
- Grattan Township (CivicWeb)
- Lowell Charter Township (CivicWeb)
- Plainfield Charter Township (CivicClerk)

**Schools**
- Grand Rapids Public Schools (BoardDocs)
- Forest Hills Public Schools (BoardBook)
- Northview Public Schools (BoardDocs)
- Cedar Springs Public Schools (BoardBook)
- Byron Center Public Schools (BoardBook)
- East Grand Rapids Public Schools (Google Drive)

</details>

<details>
<summary>Barry County body list</summary>

- Barry County Board of Commissioners — 97 sub-bodies (Revize CMS)
- Barry County Road Commission (WordPress)
- City of Hastings (WordPress)
- Hastings Charter Township (Static HTML)
- Thornapple Kellogg Schools (BoardDocs)
- Delton Kellogg Schools (BoardDocs)
- Hastings Area Schools — *pending Thrillshare folder-traversal fix*

</details>

**Platform support** — any body on these platforms can be added with a 6-line YAML entry:

| Platform | Used by |
|---|---|
| CivicEngage | Municipalities statewide |
| CivicClerk (Granicus) | Plainfield Twp and many others |
| CivicWeb (iCompass) | Algoma, Cannon, Grattan, Lowell Charter townships |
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
pip install -r requirements.txt

# Run all bodies (last 30 days)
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
| Revize CMS (Kentwood, Alpine, Gaines, Rockford, Lowell, GR Township) | Yes | CDN-hosted PDFs |
| MuniCMS (Cascade Township) | Yes | .aspx URLs serve PDFs |
| CivicWeb (Algoma, Cannon, Grattan, Lowell Charter) | Yes | Direct PDF links |
| CivicClerk (Plainfield Township) | Yes | Granicus CDN direct download |
| Static HTML / WordPress (Hastings bodies, Nelson Twp) | Yes | Direct links |
| Google Drive (East Grand Rapids PS) | Yes | export=download URL |
| PrimeGov (Grand Rapids) | Yes | `/Public/CompiledDocument?meetingTemplateId=ID` — no auth required |
| OnBase (Kent County) | Yes | `/DownloadFileBytes/` endpoint — direct PDF, no session required |
| DNN (Wyoming) | Yes | `AttachmentDownload` URLs return PDFs directly |
| BoardDocs (school boards) | No | Requires auth |

---

## Data center tracking

Tags applied at scrape time from document titles: `data-center`, `moratorium`, `tax-abatement`, `energy`, `ai`, `broadband`.

After extraction: planning case numbers, applicant names, parcel addresses, vote records, public comment text.

All major West Michigan bodies now support full PDF extraction — Grand Rapids (PrimeGov), Kent County (OnBase), and Wyoming (DNN) were fixed in March 2026 by identifying direct PDF endpoints that bypass the JS-rendered portal layer.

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

**Custom site** — write a scraper in `scrapers/direct/` and register it in `DIRECT_SCRAPERS` in `run.py`. See `scrapers/direct/hastings_township.py` for the simplest example (static HTML) or `scrapers/direct/east_grand_rapids_public_schools.py` for parsing an embedded document list.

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

| Document | Audience | Contents |
|---|---|---|
| [`docs/for-newcomers.md`](docs/for-newcomers.md) | Everyone | What OpenCommunity is, real story examples, how to get started |
| [`docs/user-guide.md`](docs/user-guide.md) | All users | Complete guide to every tool: search, digest, alert, feed, reports, DuckDB queries |
| [`docs/project-overview.pdf`](docs/project-overview.pdf) | Everyone | Project overview, coverage, and roadmap (PDF) |
| [`docs/technical-reference.pdf`](docs/technical-reference.pdf) | Developers | Output schema, tag vocabulary, PDF extraction, platform internals, CLI reference (PDF) |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Contributors | How to add a new body (YAML) or write a new scraper |
| [`ROADMAP.md`](ROADMAP.md) | Contributors | Open issues, good first PRs, near-term priorities |

## Examples

Pre-generated examples from the March 2026 dataset:

| File | What it is |
|---|---|
| [`examples/newsletter.pdf`](examples/newsletter.pdf) | Story-forward PDF newsletter (LaTeX compiled) |
| [`examples/digest_newsletter.html`](examples/digest_newsletter.html) | HTML email newsletter with debatable branding |
| [`examples/digest_social.txt`](examples/digest_social.txt) | Social media posts, ready to paste |
| [`examples/digest_brief.txt`](examples/digest_brief.txt) | Internal news briefing (terminal format) |

---

## Contributing

OpenCommunity grows by contribution. The platform scrapers (CivicEngage, CivicClerk, CivicWeb, BoardDocs, PrimeGov) are already built — adding a new community is a YAML entry.

Areas where help is most needed:
- **Michigan townships** not yet covered — Vergennes, Solon, Oakfield, Sparta Township, and others in Kent County
- **Thrillshare folder traversal** — the scraper connects but needs to walk the folder API to find board meeting files (affects Hastings Area Schools)
- **Walker city** — CivicEngage JS-rendered SPA; standard scraper incompatible
- **BoardDocs PL school districts** — 7 Kent County districts publish meeting docs on their own websites rather than BoardDocs; each needs a direct scraper
- **State expansion** — the platform scrapers work anywhere; only the registry is state-specific
- **Vote attribution** — connecting extracted vote records to named officials across time

Issues and PRs welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

---

## License

MIT. Data produced by the scrapers is sourced from public government records.
