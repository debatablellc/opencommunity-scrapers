# User Guide

Complete reference for all OpenCommunity tools. Whether you want to search the data, generate newsletter content, get alerts, or run the full pipeline — this is the guide.

**Website:** [opencommunityproject.org](https://opencommunityproject.org)

---

## Table of contents

1. [Quick start](#quick-start)
2. [Searching the data](#searching-the-data)
3. [News digest and social media posts](#news-digest-and-social-media-posts)
4. [Alerts and new-item detection](#alerts-and-new-item-detection)
5. [Activity feed](#activity-feed)
6. [PDF extraction](#pdf-extraction)
7. [Reports — newsletter PDF](#reports--newsletter-pdf)
8. [Reports — analytics overview](#reports--analytics-overview)
9. [Data center tracking](#data-center-tracking)
10. [DuckDB and SQL](#duckdb-and-sql)
11. [Running the scrapers](#running-the-scrapers)
12. [Exporting data](#exporting-data)
13. [Automated pipeline (GitHub Actions)](#automated-pipeline-github-actions)
14. [Output schema reference](#output-schema-reference)
15. [Tag vocabulary](#tag-vocabulary)

---

## Quick start

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# Run all scrapers (last 30 days)
python3 run.py --segment-dir output/mi --start $(date -d '30 days ago' +%Y-%m-%d)

# Extract text from PDFs
python3 -m extract.pdf_extract --segment-dir output/mi

# Generate a news briefing
python3 -m tools.digest --segment-dir output/mi --since 14

# Search interactively
python3 -m tools.search --interactive --segment-dir output/mi
```

---

## Searching the data

`tools/search.py` — search across all meeting records by text, tags, date, place, or any combination.

### Interactive mode (recommended for non-technical users)

```bash
python3 -m tools.search --interactive --segment-dir output/mi
```

Just type what you're looking for in plain English:

```
> data centers last month
> moratorium votes
> what happened in cascade township this year
> broadband minutes
> school board agendas last 30 days
> planning commission packets in kent county
> tax abatement this week
```

Type `help` to see all available topics and examples. Type `quit` to exit.

### Command-line search

```bash
# Text search
python3 -m tools.search --segment-dir output/mi --query "data center"

# Tag filter
python3 -m tools.search --segment-dir output/mi --tags moratorium

# Multiple tags (OR logic — any of these)
python3 -m tools.search --segment-dir output/mi --tags data-center moratorium ai

# Multiple tags (AND logic — all of these)
python3 -m tools.search --segment-dir output/mi --tags planning-commission zoning --all-tags

# Date range
python3 -m tools.search --segment-dir output/mi --tags data-center --since 2026-01-01

# Filter by place
python3 -m tools.search --segment-dir output/mi --query "moratorium" --place "Cascade"

# Filter by government level
python3 -m tools.search --segment-dir output/mi --tags planning-commission --level township

# Filter by document type
python3 -m tools.search --segment-dir output/mi --tags county-board --asset-type minutes

# Sort by relevance (TF-IDF) instead of date
python3 -m tools.search --segment-dir output/mi --query "special use permit" --sort relevance

# Show more results
python3 -m tools.search --segment-dir output/mi --tags energy --limit 100

# Export results
python3 -m tools.search --segment-dir output/mi --tags data-center --format json --output results.json
python3 -m tools.search --segment-dir output/mi --tags data-center --format csv --output results.csv
```

### Saved search profiles

Run a complex search regularly? Save it as a named profile:

```bash
# Save a profile
python3 -m tools.search --segment-dir output/mi \
  --tags data-center moratorium planning-commission \
  --save-profile dc-watch

# Run it later
python3 -m tools.search --segment-dir output/mi --load-profile dc-watch

# List saved profiles
python3 -m tools.search --list-profiles
```

Profiles are stored in `~/.opencommunity/search_profiles.json`.

### Search options reference

| Option | Description |
|---|---|
| `--query TEXT` | Free-text search on title and body name |
| `--tags TAG [TAG...]` | Filter by tags (OR logic) |
| `--all-tags` | Require ALL tags (AND logic) |
| `--slug ORG_SLUG` | Filter to one organization |
| `--level` | `county` / `city` / `township` / `school` |
| `--place TEXT` | Partial match on place name |
| `--asset-type` | `agenda` / `minutes` / `packet` / `notice` / `document` |
| `--since YYYY-MM-DD` | Records on or after this date |
| `--until YYYY-MM-DD` | Records on or before this date |
| `--sort` | `date` (default) or `relevance` (TF-IDF) |
| `--limit N` | Max results (default: 50) |
| `--format` | `table` (default), `json`, `csv` |
| `--output FILE` | Write to file instead of stdout |
| `--wide` | Wider table columns |

---

## News digest and social media posts

`tools/digest.py` — the primary workflow tool for **debatable**. Takes meeting data and produces publishable copy: terminal briefing, social media posts, and HTML email newsletter.

Automatically groups records by story category, pulls substance from extracted PDF content (case numbers, applicant names, dollar amounts, vote results, public comments), and formats it for each output type.

### Terminal briefing (internal use)

```bash
# Last 14 days (default)
python3 -m tools.digest --segment-dir output/mi

# Last 30 days
python3 -m tools.digest --segment-dir output/mi --since 30

# Since a specific date
python3 -m tools.digest --segment-dir output/mi --since-date 2026-03-01

# Only genuinely new items (items not in the alert checkpoint)
python3 -m tools.digest --segment-dir output/mi --checkpoint output/alert_state.json --new-only
```

### Social media posts

One post per story, ready to paste into Facebook groups or NextDoor. Includes place, applicant names, dollar amounts, vote results, source URL, and hashtags.

```bash
# Print to terminal
python3 -m tools.digest --segment-dir output/mi --format social

# Save to file
python3 -m tools.digest --segment-dir output/mi --format social --output output/social_posts.txt

# New items only (won't repeat posts you've already made)
python3 -m tools.digest --segment-dir output/mi --format social \
  --checkpoint output/alert_state.json --new-only \
  --output output/social_posts.txt

# Limit to top N posts
python3 -m tools.digest --segment-dir output/mi --format social --max-posts 5
```

### HTML email newsletter

Structured HTML email with debatable branding, story cards grouped by topic, transparency scorecard. Works in all email clients.

```bash
# Save newsletter
python3 -m tools.digest --segment-dir output/mi --format html --output output/newsletter.html

# Custom title
python3 -m tools.digest --segment-dir output/mi --format html \
  --title "Kent County Civic Watch — Week of March 24, 2026" \
  --output output/newsletter.html

# Open in browser to preview
open output/newsletter.html
```

### Generate all formats at once

```bash
python3 -m tools.digest --segment-dir output/mi --format all --output output/digest
# Produces: output/digest_brief.txt, output/digest_social.txt, output/digest_newsletter.html
```

### From an alert JSON file

If you've already run `tools.alert` and have `output/alert_new_items.json`, you can feed that directly:

```bash
python3 -m tools.digest --alert-file output/alert_new_items.json --format social
```

### Digest options reference

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--alert-file FILE` | Use pre-generated alert JSON instead |
| `--checkpoint FILE` | Alert checkpoint file for `--new-only` |
| `--new-only` | Only include items new since last checkpoint |
| `--since N` | Look back N days (default: 14) |
| `--since-date YYYY-MM-DD` | Look back to this date |
| `--min-score N` | Minimum newsworthiness score (default: 2) |
| `--max-posts N` | Max social posts (default: 8) |
| `--format` | `text`, `social`, `html`, `all` |
| `--output PATH` | Output file (or base path for `all`) |
| `--title TEXT` | Custom title for the digest |

### How scoring works

Each record is scored for newsworthiness based on its tags and extracted content:

| Signal | Points |
|---|---|
| `data-center` tag | 12 |
| `moratorium` tag | 10 |
| `ai` tag | 9 |
| `tax-abatement` tag | 7 |
| `ordinance` tag | 6 |
| `energy` or `broadband` tag | 5 each |
| Has extracted case records | +5 |
| Has vote records | +3 |
| Has dollar amounts | +2 |
| Has public comments | +1–4 |

Records scoring below 2 are filtered out.

---

## Alerts and new-item detection

`tools/alert.py` — finds records that are new since the last run, scores them for notability, and emits the results. Designed to drive the debatable social media posting workflow.

### Check for new items

```bash
# Preview new items (don't mark as seen)
python3 -m tools.alert --segment-dir output/mi

# Check and mark as seen (updates checkpoint)
python3 -m tools.alert --segment-dir output/mi --save

# JSON output (for integration with other tools)
python3 -m tools.alert --segment-dir output/mi --save --format json --output output/new_items.json
```

### Upcoming meeting reminders

```bash
# Meetings with published agendas in the next 2 days
python3 -m tools.alert --segment-dir output/mi --mode upcoming

# Extend window to 7 days
python3 -m tools.alert --segment-dir output/mi --mode upcoming --within-days 7

# All bodies, not just high-interest ones
python3 -m tools.alert --segment-dir output/mi --mode upcoming --all-tags
```

### Combined: new items + upcoming

```bash
python3 -m tools.alert --segment-dir output/mi --mode both --save \
  --format json --output output/alert_combined.json
```

### Filter by interest

```bash
# Only alert on specific topics
python3 -m tools.alert --segment-dir output/mi --interests data-center ai moratorium

# All items regardless of tags
python3 -m tools.alert --segment-dir output/mi --all-tags

# Only high-score items (score ≥ 8)
python3 -m tools.alert --segment-dir output/mi --min-score 8
```

### Alert options reference

| Option | Description |
|---|---|
| `--checkpoint FILE` | State file (default: `output/alert_state.json`) |
| `--save` | Mark all current items as seen after reporting |
| `--mode` | `new` (default), `upcoming`, `both` |
| `--within-days N` | Upcoming meeting window (default: 2) |
| `--interests TAG [TAG...]` | Limit to these interest tags |
| `--all-tags` | Report all items regardless of tags |
| `--since YYYY-MM-DD` | Ignore items before this date |
| `--min-score N` | Minimum alert score |
| `--format` | `text` (default), `json` |
| `--output FILE` | Write to file |

### Alert scoring

Items are scored based on tags:

| Tag | Score |
|---|---|
| `data-center` | 10 |
| `ai` | 9 |
| `moratorium` | 8 |
| `tax-abatement` | 6 |
| `energy` | 4 |
| `broadband` | 3 |
| `zoning` | 2 |
| `development` | 1 |
| `public-hearing` | 1 |

Items with score > 0 are marked `is_notable: true` in the output.

---

## Activity feed

`tools/feed.py` — browse recent activity across all covered bodies, filter by interest, export as JSON or RSS.

```bash
# Latest 30 records
python3 -m tools.feed --segment-dir output/mi

# Filter to data center and AI topics
python3 -m tools.feed --segment-dir output/mi --interests data-center ai moratorium

# Weekly digest grouped by org
python3 -m tools.feed --segment-dir output/mi --mode digest --period week

# RSS feed file
python3 -m tools.feed --segment-dir output/mi \
  --format rss \
  --feed-title "West Michigan Data Center & AI Watch" \
  --output output/dc_watch.rss

# JSON output (for integration)
python3 -m tools.feed --segment-dir output/mi --interests data-center --format json

# Limit results
python3 -m tools.feed --segment-dir output/mi --limit 100
```

### Feed modes

| Mode | Description |
|---|---|
| `recent` | Most recent N records (default) |
| `digest` | Records grouped by org, highlights notable items |
| `watch` | Continuous poll — re-runs every 60s looking for new records |

---

## PDF extraction

`extract/pdf_extract.py` — downloads PDFs and extracts structured content: case numbers, applicant names, dollar amounts, vote records, public comment text.

After extraction, records gain an `extracted` field with this structure:
```json
{
  "page_count": 22,
  "cases": [
    {
      "case_number": "26-0042",
      "applicant": "Example Computing LLC",
      "address": "7200 Cascade Rd SE",
      "requested_action": "Special Use Permit — data center computing campus"
    }
  ],
  "vote_records": [
    { "mover": "Smith", "seconder": "Jones", "yeas": 5, "nays": 2, "result": "MOTION CARRIED" }
  ],
  "dollar_amounts": [
    { "amount": "$2,400,000", "context": "approved brownfield plan" }
  ],
  "public_comments": [
    { "name": "Jane Resident", "topic": "expressed concerns about traffic", "sentiment": "opposed" }
  ]
}
```

### Run extraction

```bash
# Extract from all orgs in the segment directory
python3 -m extract.pdf_extract --segment-dir output/mi

# Limit to 50 PDFs (faster, for testing)
python3 -m extract.pdf_extract --segment-dir output/mi --max-pdfs 50

# Single org
python3 -m extract.pdf_extract --input output/mi/township/cascade-township-mi/meetings.json

# Specific document types only
python3 -m extract.pdf_extract --segment-dir output/mi --asset-types minutes packet

# Test a single URL
python3 -m extract.pdf_extract --url https://example.gov/minutes-march-2026.pdf --asset-type minutes

# Skip PDFs already extracted (only process new ones)
python3 -m extract.pdf_extract --segment-dir output/mi --skip-existing
```

### Which bodies support extraction

| Platform | PDF accessible | How |
|---|---|---|
| Ameriscan DoD (Ada, Byron, Grandville) | ✅ | Direct PDF URLs |
| Revize CMS (Kentwood, Alpine, Gaines, Rockford, Lowell, GR Township) | ✅ | CDN-hosted PDFs |
| MuniCMS (Cascade Township) | ✅ | `.aspx` URLs serve PDFs directly |
| CivicWeb (Algoma, Cannon, Grattan, Lowell Charter) | ✅ | Direct PDF links |
| CivicClerk / Granicus (Plainfield Township) | ✅ | CDN direct download |
| Static HTML / WordPress (Hastings, Nelson Township) | ✅ | Direct links |
| Google Drive (East Grand Rapids PS) | ✅ | `export=download` URL |
| PrimeGov (Grand Rapids) | ✅ | `/Public/CompiledDocument?meetingTemplateId=ID` — no auth required |
| OnBase (Kent County) | ✅ | `/DownloadFileBytes/` endpoint — no session required |
| DNN (Wyoming) | ✅ | `AttachmentDownload` URLs return PDFs directly |
| BoardDocs (school boards) | ❌ | Requires auth |

---

## Reports — newsletter PDF

`tools/report_newsletter.py` — generates a story-forward LaTeX newsletter PDF. Includes a debatable masthead, story cards with extracted substance, upcoming meetings calendar, and transparency scorecard.

```bash
# Generate newsletter PDF
python3 -m tools.report_newsletter --segment-dir output/mi --output reports/newsletter

# Filter to recent records only
python3 -m tools.report_newsletter --segment-dir output/mi \
  --since 2026-03-01 \
  --output reports/newsletter

# Custom title
python3 -m tools.report_newsletter --segment-dir output/mi \
  --title "Kent County Civic Watch — March 2026" \
  --output reports/kent-county-march

# Generate .tex only (don't compile to PDF)
python3 -m tools.report_newsletter --segment-dir output/mi \
  --output reports/newsletter \
  --no-compile
```

Outputs `reports/newsletter.tex` and `reports/newsletter.pdf`. Requires pdflatex (`apt install texlive-latex-recommended texlive-latex-extra texlive-fonts-recommended`).

See the example: [`examples/newsletter.pdf`](../examples/newsletter.pdf)

---

## Reports — analytics overview

`tools/report_overview.py` — data analytics report with charts and tables. Different from the newsletter: this is an internal analysis tool, not a reader-facing document.

Includes: monthly activity timeline, tag frequency bar chart, coverage heatmap, asset type distribution, data center trend, anomaly detection, notable records by TF-IDF score.

```bash
# Generate overview report
python3 -m tools.report_overview --segment-dir output/mi --output reports/overview

# Filter to recent data
python3 -m tools.report_overview --segment-dir output/mi \
  --since 2026-01-01 \
  --output reports/overview

# Generate .tex only
python3 -m tools.report_overview --segment-dir output/mi --output reports/overview --no-compile
```

---

## Data center tracking

`tools/datacenter_report.py` — focused report on data center and AI infrastructure activity across all covered bodies.

```bash
# All data center activity
python3 -m tools.datacenter_report --segment-dir output/mi

# Since a specific date
python3 -m tools.datacenter_report --segment-dir output/mi --since 2024-01-01

# Moratoriums only
python3 -m tools.datacenter_report --segment-dir output/mi --tag moratorium

# Machine-readable JSON
python3 -m tools.datacenter_report --segment-dir output/mi --format json --output dc_report.json
```

---

## DuckDB and SQL

After running `tools/export.py` (or downloading the pre-built `opencommunity.duckdb`), you can query the entire dataset with SQL.

```bash
# Export first
python3 -m tools.export --segment-dir output/mi --output output/opencommunity --format both

# Open in DuckDB CLI
duckdb output/opencommunity.duckdb
```

### Pre-built views

| View | What it contains |
|---|---|
| `planning_records` | All planning commission records |
| `dc_activity` | Records tagged data-center, moratorium, tax-abatement, or energy |
| `extracted_records` | Records with extracted PDF content |

### Useful queries

```sql
-- Everything tagged data-center, most recent first
SELECT body_name, meeting_date, title
FROM dc_activity
ORDER BY meeting_date DESC;

-- Bodies that haven't posted minutes in 90+ days
SELECT org_slug, MAX(meeting_date) AS last_minutes
FROM meetings
WHERE list_contains(tags, 'minutes')
GROUP BY org_slug
HAVING last_minutes < CURRENT_DATE - INTERVAL 90 DAYS
ORDER BY last_minutes;

-- Tag frequency across all records
SELECT UNNEST(tags) AS tag, COUNT(*) AS n
FROM meetings
GROUP BY tag
ORDER BY n DESC;

-- What tags co-occur most with data-center?
SELECT co_tag, COUNT(*) n
FROM (
  SELECT UNNEST(tags) AS co_tag
  FROM meetings
  WHERE list_contains(tags, 'data-center')
)
GROUP BY co_tag
ORDER BY n DESC;

-- Planning commission votes by body
SELECT body_name, json_extract_string(v, '$.result') AS result, COUNT(*) n
FROM (
  SELECT body_name, UNNEST(json_extract(vote_records, '$[*]')) AS v
  FROM extracted_records
  WHERE vote_records IS NOT NULL
)
GROUP BY body_name, result
ORDER BY body_name, n DESC;

-- All records from a specific org
SELECT meeting_date, asset_type, title, url
FROM meetings
WHERE org_slug = 'cascade-township-mi'
ORDER BY meeting_date DESC;

-- Dollar amounts above $1M across all extracted records
SELECT body_name, meeting_date, title, cases
FROM extracted_records
WHERE cases IS NOT NULL
ORDER BY meeting_date DESC;

-- Records with public comments
SELECT body_name, meeting_date,
       json_array_length(public_comments) AS comment_count
FROM extracted_records
WHERE public_comments IS NOT NULL
ORDER BY comment_count DESC;
```

### Using with Python (pandas / polars)

```python
import duckdb
import pandas as pd

con = duckdb.connect("output/opencommunity.duckdb")

# Load into pandas
df = con.execute("SELECT * FROM dc_activity").df()

# Or use Parquet directly
df = pd.read_parquet("output/opencommunity.parquet")
```

---

## Running the scrapers

`run.py` — the main scraper runner. Pulls meeting records from all registered bodies.

```bash
# Run everything (last 30 days)
python3 run.py --segment-dir output/mi --start $(date -d '30 days ago' +%Y-%m-%d)

# Single org
python3 run.py --slug cascade-township-mi --segment-dir output/mi

# Single county (all bodies in that county)
python3 run.py --place "Kent County" --segment-dir output/mi

# Date range
python3 run.py --start 2026-01-01 --end 2026-03-31 --segment-dir output/mi

# Historical pull (all available data)
python3 run.py --start 2015-01-01 --segment-dir output/mi

# Write to a single JSON file instead of segmented output
python3 run.py --out all_records.json
```

### Full pipeline (scrape → extract → export → digest)

```bash
START=$(date -d '14 days ago' +%Y-%m-%d)

python3 run.py --start $START --segment-dir output/mi && \
python3 -m extract.pdf_extract --segment-dir output/mi && \
python3 -m tools.export --segment-dir output/mi --output output/opencommunity --format both && \
python3 -m tools.digest --segment-dir output/mi --since 14 --format all --output output/digest
```

---

## Exporting data

`tools/export.py` — exports the segmented JSON to DuckDB and/or Parquet.

```bash
# Export to both formats
python3 -m tools.export --segment-dir output/mi --output output/opencommunity --format both

# DuckDB only
python3 -m tools.export --segment-dir output/mi --output output/opencommunity --format duckdb

# Parquet only
python3 -m tools.export --segment-dir output/mi --output output/opencommunity --format parquet
```

Outputs: `output/opencommunity.duckdb`, `output/opencommunity.parquet`

---

## Automated pipeline (GitHub Actions)

The workflow in `.github/workflows/scrape.yml` runs automatically at 6 AM and 6 PM UTC.

Each run:
1. **Scrapes** all registered bodies (last 30 days)
2. **Extracts** PDFs (up to 200 per run)
3. **Exports** to DuckDB + Parquet
4. **Alerts** — finds new items, generates alert JSON and upcoming meetings
5. **Generates digest** — social posts, HTML newsletter, text briefing
6. **Generates feeds** — RSS and JSON activity feeds
7. **Uploads artifacts** — all outputs available for download from the Actions tab

### Downloadable artifacts from each run

After each workflow run, open the Actions tab on GitHub and find the latest run. Under "Artifacts" you'll find:

- `opencommunity.duckdb` — full queryable database
- `opencommunity.parquet` — flat file for pandas/Excel
- `alert_new_items.json` — new notable items since last run
- `alert_upcoming.json` — meetings with published agendas in the next 3 days
- `digest_social.txt` — ready-to-paste social media posts
- `newsletter.html` — HTML email newsletter
- `dc_ai_feed.rss` — RSS feed for data center / AI activity

### Manual run

Trigger a run from the Actions tab with custom options:
- `slug` — run only one organization
- `place` — run only one county or city
- `start` — custom start date
- `extract_pdfs` — set to `false` to skip PDF extraction (faster)

### Enabling webhook notifications

The workflow includes a `Notify` step that sends the alert payload to a webhook URL when new notable items are found. To enable it:

1. Add `DEBATABLE_WEBHOOK_URL` to your repository secrets (Settings → Secrets)
2. Uncomment the `curl` line in the `Notify if notable items found` step

---

## Output schema reference

Each record in `meetings.json` (and in DuckDB/Parquet) has these fields:

| Field | Type | Description |
|---|---|---|
| `org_slug` | string | Unique org identifier, e.g. `cascade-township-mi` |
| `body_name` | string | Full name of the governing body |
| `place` | string | Municipality name |
| `state` | string | State abbreviation (`mi`) |
| `level` | string | `county` / `city` / `township` / `school` |
| `asset_type` | string | `agenda` / `minutes` / `packet` / `notice` / `document` |
| `meeting_date` | string | `YYYY-MM-DD` |
| `title` | string | Document title |
| `url` | string | Direct URL to the PDF or document |
| `source_url` | string | URL of the listing page it was found on |
| `scraped_at` | string | ISO 8601 timestamp of scrape |
| `tags` | list | Auto-assigned topic and body-type tags |
| `extracted` | object | Structured content from PDF extraction (when available) |

### The `extracted` object

| Field | Type | Description |
|---|---|---|
| `page_count` | int | Number of pages in the document |
| `cases` | list | Planning/zoning cases with case number, applicant, address, action |
| `vote_records` | list | Votes with mover, seconder, yeas, nays, result |
| `dollar_amounts` | list | Dollar figures with context |
| `public_comments` | list | Named speakers with topic and sentiment |
| `summary` | string | Short summary of document content (when generated) |
| `known_actors` | list | Recognized organizations with label |

---

## Tag vocabulary

Tags are auto-assigned at scrape time from document titles, body names, and extracted text. Two types:

### Body type tags

| Tag | What it means |
|---|---|
| `planning-commission` | Planning commission document |
| `zba` | Zoning Board of Appeals |
| `township-board` | Township board of trustees |
| `city-council` | City council / commission |
| `county-board` | County board of commissioners |
| `school-board` | School board of education |
| `dda` | Downtown Development Authority |
| `bra` | Brownfield Redevelopment Authority |
| `parks-commission` | Parks and recreation commission |
| `roads` | Road commission |

### Topic tags

| Tag | What it means |
|---|---|
| `data-center` | Data center, computing campus, server farm |
| `moratorium` | Development moratorium, construction halt |
| `ai` | Artificial intelligence, machine learning infrastructure |
| `tax-abatement` | Tax abatement, NEZ, PA 198 |
| `broadband` | Broadband, internet, fiber, connectivity |
| `energy` | Solar, RNG, utility-scale energy, battery storage |
| `zoning` | Rezoning, special use permit, variance |
| `ordinance` | Ordinance adoption or amendment |
| `development` | New construction, site plan, PUD |
| `housing` | Residential development, affordable housing |
| `budget` | Budget approval, appropriations |
| `public-safety` | Police, fire, EMS, emergency services |
| `environment` | Environmental review, PFAS, wetlands |
| `public-hearing` | Scheduled public hearing |
| `special-use` | Special use / land use permit |

### Asset tags

`agenda`, `minutes`, `packet`, `notice`, `document` — match the `asset_type` field.

---

## Tips and patterns

**Find the week's top stories fast:**
```bash
python3 -m tools.digest --segment-dir output/mi --since 7 --format social
```

**Check if a specific applicant or company appears anywhere:**
```bash
python3 -m tools.search --segment-dir output/mi --query "Round Hill Development" --sort relevance
```

**Monitor a specific township weekly:**
```bash
python3 -m tools.search --segment-dir output/mi \
  --slug cascade-township-mi \
  --since $(date -d '7 days ago' +%Y-%m-%d) \
  --save-profile cascade-weekly
```

**Find bodies that may be dodging transparency requirements:**
```bash
duckdb output/opencommunity.duckdb -c "
SELECT org_slug, MAX(meeting_date) AS last_minutes
FROM meetings
WHERE list_contains(tags, 'minutes')
GROUP BY org_slug
HAVING last_minutes < CURRENT_DATE - INTERVAL 90 DAYS
ORDER BY last_minutes;"
```

**Generate this week's newsletter for a specific county:**
```bash
python3 -m tools.digest --segment-dir output/mi --since 7 --format html \
  --title "Kent County Civic Watch" \
  --output output/kent-county-newsletter.html
```

**Run a full refresh and generate everything:**
```bash
python3 run.py --start $(date -d '14 days ago' +%Y-%m-%d) --segment-dir output/mi
python3 -m extract.pdf_extract --segment-dir output/mi
python3 -m tools.export --segment-dir output/mi --output output/opencommunity --format both
python3 -m tools.digest --segment-dir output/mi --format all --output output/digest
python3 -m tools.report_newsletter --segment-dir output/mi --output reports/newsletter
```
