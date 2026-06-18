# User Guide

Everything you can do with OpenCommunity — from a two-minute quick start to DuckDB queries to the full automated pipeline. No prior experience required for the first half; the second half is for developers.

**New here?** Start with [`docs/for-newcomers.md`](for-newcomers.md) — it explains what this project does and why it matters before diving into commands.

**Website:** [opencommunityproject.org](https://opencommunityproject.org)

---

## Table of contents

1. [For non-technical collaborators](#for-non-technical-collaborators)
2. [Stories from the data — what we've already found](#stories-from-the-data--what-weve-already-found)
3. [Newsroom workflow — team roles and cadence](#newsroom-workflow--team-roles-and-cadence)
4. [Adding a new locality to the registry](#adding-a-new-locality-to-the-registry)
5. [Quick start](#quick-start)
6. [Searching the data](#searching-the-data)
7. [News digest and social media posts](#news-digest-and-social-media-posts)
8. [Alerts and new-item detection](#alerts-and-new-item-detection)
9. [Activity feed](#activity-feed)
10. [PDF extraction](#pdf-extraction)
11. [Reports — newsletter PDF](#reports--newsletter-pdf)
12. [Reports — analytics overview](#reports--analytics-overview)
13. [Reports — roll call tracker](#reports--roll-call-tracker)
14. [Reports — dollar tracker](#reports--dollar-tracker)
15. [Reports — journalist beat sheet](#reports--journalist-beat-sheet)
16. [Reports — transparency scorecard](#reports--transparency-scorecard)
17. [Reports — upcoming meeting calendar](#reports--upcoming-meeting-calendar)
18. [Data center tracking](#data-center-tracking)
17. [DuckDB and SQL](#duckdb-and-sql)
18. [Running the scrapers](#running-the-scrapers)
19. [Exporting data](#exporting-data)
20. [Automated pipeline (GitHub Actions)](#automated-pipeline-github-actions)
21. [Output schema reference](#output-schema-reference)
22. [Tag vocabulary](#tag-vocabulary)

---

## For non-technical collaborators

You don't need to run code to use this. This section explains what the project produces and how to get value from it without touching the command line.

### What this project does (plain English)

OpenCommunity automatically reads the meeting records — agendas, minutes, and packets — from 43 government bodies across West Michigan and beyond. It finds documents about data centers, tax breaks, zoning changes, AI policy, broadband, budgets, and school board decisions, extracts the substance from them, and formats it ready to post.

Think of it like having a research assistant who reads every single government document published in the region and flags anything that matters.

**What it produces:**

| Output | What it is | Who uses it |
|---|---|---|
| Social media posts | Ready-to-paste Facebook/NextDoor posts | Social posters |
| HTML newsletter | Email-ready civic briefing with stories | Newsletter editors |
| Beat sheet | Reporter's notebook with story leads, FOIA tips | Writers/journalists |
| Roll call tracker | Who voted how on every contested vote | Accountability reporters |
| Dollar tracker | Every public dollar approved this month | Finance/budget reporters |
| Alert notifications | "Something happened you should cover" | Everyone |

### The three things you can do right now

**Option 1: Download this week's ready-made outputs from GitHub Actions**

Go to the GitHub repository → Actions tab → pick the most recent successful run → scroll to Artifacts at the bottom. Download:
- `digest_social.txt` — copy-paste social media posts, ready to go
- `newsletter.html` — open in a browser, then copy into Mailchimp or email
- `beats.html` — story leads with FOIA tips for each topic
- `votes.html` — every contested vote from the last two weeks
- `money.html` — biggest dollar amounts approved this month

No code required. Runs automatically twice a day.

**Option 2: Ask someone technical to run a one-liner for you**

Give this to a technical collaborator:
```bash
python3 -m tools.digest --segment-dir output/mi --format all --output output/digest
```
This produces: social posts, an HTML newsletter, and a text briefing. The whole pipeline runs in about a minute.

**Option 3: Research a specific story angle**

If you have a story tip — say, "I heard the township is approving a huge data center" — give this query to a technical collaborator:
```bash
python3 -m tools.search --interactive --segment-dir output/mi
```
Then type what you're looking for:
```
> data center cascade township
> tax abatement this year
> planning commission last 30 days
```

### How to read the digest output

The digest formats content in a consistent pattern. Here's what each part means:

```
[DATA-CENTER] MORATORIUM — Cascade Charter Township
Cascade Township Board — March 11, 2026
Ordinance No. 002-2026: 6-month moratorium on data center permits.
Applicants affected: Finko LLC, Round Hill Development, Kraft Street Partners LLC.
4 recent documents | 3 extracted | Score: 22

🔗 https://www.cascadetwp.com/...
#CascadeTownship #DataCenter #Moratorium #WestMichigan
```

- **[DATA-CENTER] MORATORIUM** — the topic tags (what makes this notable)
- **Cascade Charter Township** — which government body acted
- **March 11, 2026** — when the meeting happened
- The text below is extracted directly from the actual meeting documents
- **Score: 22** — newsworthiness score (higher = bigger story)
- The hashtags are ready to include when posting

### What to do with a social media post

Copy the text, paste into:
- **Facebook community groups** — "Kent County Neighbors", local city groups, township pages
- **NextDoor** — your local neighborhood, tagged to the relevant city/township
- **Twitter/X** — shorten if needed; the hashtags are already included
- **Mastodon / Bluehost / Threads** — works as-is

**Posting tips:**
- Add 1-2 sentences of your own context: "I went to this meeting and..." or "This is why this matters to you..."
- Link to the source document — the `🔗` URL goes directly to the PDF
- For school board posts, tag the school district's Facebook page
- For township posts, tag the township's official page so they see it

### What to post and when

| Day | Recommended action |
|---|---|
| Monday | Check weekend alert file; post any notable weekend agenda items |
| Tuesday | Run beat sheet; write follow-ups on Tuesday night board meetings |
| Wednesday | Dollar tracker + roll call: anything surprising from this week's votes |
| Thursday | Check for Friday/weekend upcoming meetings; post agendas |
| Friday | Weekly social digest; newsletter draft for weekend send |

---

## Stories from the data — what we've already found

These are confirmed story leads from the March 2026 data run. Each one is sourced directly from government documents.

### 🏭 Cascade Township: 6-month data center moratorium

**What happened:** Cascade Township Board adopted Ordinance No. 002-2026 on March 11, 2026 — a 6-month moratorium on all data center permit applications. A subcommittee was created to draft permanent zoning language for the Planning Commission.

**Named applicants in the same period:** Finko LLC, Round Hill Development, Kraft Street Partners LLC.

**Why it matters:** Data centers consume massive amounts of power and water. They can change the character of a community, drive up utility costs, and generate significant tax revenue — or not, depending on the deal. The moratorium means the township is buying time to decide. Residents deserve to know who's applying and what they're proposing.

**How to find more:**
```bash
python3 -m tools.search --segment-dir output/mi --slug cascade-township-mi --tags data-center moratorium
python3 -m tools.report_beat --segment-dir output/mi --beat data-centers
```

---

### 🏗 Ada Township: $215 million planned development approved

**What happened:** Ada Township Planning Commission approved Final PUD for a $215M project on November 20, 2025. Applicants: PVM District Development / Mosaic Properties / Oxbow Ada LLC. A separate $12M community project was approved the same month.

**Why it matters:** Ada Township is one of the wealthiest communities in West Michigan. Decisions here affect land use, traffic, and tax base for the entire Cascade/Ada corridor.

**How to find more:**
```bash
python3 -m tools.search --segment-dir output/mi --slug ada-township-mi --tags development
python3 -m tools.report_money --segment-dir output/mi --tag development --since 2025-10-01
```

---

### 🛜 Berrien County: Active broadband task force

**What happened:** Berrien County has been holding monthly broadband task force meetings January–March 2026 working toward county-wide broadband expansion.

**Why it matters:** Rural broadband is one of the most consequential infrastructure decisions in Michigan right now. Federal dollars are available, but the allocation decisions are being made at the county level with little public attention.

**How to find more:**
```bash
python3 -m tools.search --segment-dir output/mi --slug berrien-county-mi --tags broadband
```

---

### 📋 Grattan Township: Unusual double-meeting pattern

**What happened:** Grattan Township has been holding BOTH a regular AND a special Planning Commission meeting every month since September 2025 — 7+ months straight. This is highly unusual.

**Why it matters:** Townships only call special meetings when there's something big under review that can't wait. Seven consecutive months suggests a large, contested application being carefully processed. This is the kind of pattern that goes completely unnoticed without systematic data collection.

**Story angle:** What application is driving this? File a FOIA request with Grattan Township for all Planning Commission applications filed since August 2025.

**How to find more:**
```bash
python3 -m tools.search --segment-dir output/mi --slug grattan-township-mi
```

---

### 🏫 Transparency gap: 7 school districts not publishing minutes

**What happened:** Seven school districts in our dataset have published agendas but zero minutes from September 2025 through March 2026. One (West Bloomfield) held 4 special meetings in 2026 with no published outcomes.

**The districts:** Detroit PSCD, Northview PS, West Bloomfield SD, Grand Rapids PS, Thornapple Kellogg, Troy SD, Berkley SD.

**Why it matters:** Open Meetings Act requires minutes to be available. A school board that meets but doesn't publish minutes is creating an accountability gap — especially during special meetings, where controversial decisions often happen.

**Story angle:** Contact each district's FOIA coordinator. Compare minutes publication rates. The contrast between school districts that consistently publish and those that don't is itself a story.

---

### ⚡ Cascade Township: Solar/energy zoning overhaul

**What happened:** February 11, 2026 — Cascade Township adopted a major rewrite of its zoning ordinance covering utility-scale solar, battery energy storage, and wireless communication towers. New rules include $1M–$2M liability requirements. Strong public comment favored land preservation.

**Why it matters:** Michigan townships are the front line for renewable energy siting decisions. This ordinance will shape what gets built in Cascade Township for the next decade.

---

### 💰 Cascade Township: $940K PFAS road grant

**What happened:** Cascade Township received a $940K grant for road repairs in the "Burger Plat" area related to PFAS contamination. The PFAS Citizens Committee has been meeting since October 2025.

**Why it matters:** PFAS contamination is a statewide health emergency. This is one of relatively few townships with an active citizens committee specifically for PFAS.

---

## Newsroom workflow — team roles and cadence

### Team roles

You don't need a large team. Here's how to run a lean, impactful local news operation with OpenCommunity data.

| Role | What they do | Time commitment |
|---|---|---|
| **Data runner** | Runs the pipeline twice a week, downloads artifacts from GitHub Actions | 30 min/week |
| **Editor** | Reviews beat sheet, picks which stories to pursue, assigns posts | 1 hr/week |
| **Social poster** | Takes digest output, adds personal context, posts to Facebook/NextDoor groups | 2-3 hr/week |
| **Writer** | Turns beat sheet leads into short articles (200-400 words) | Variable |
| **Locality researcher** | Adds new municipalities to the registry (6-line YAML entries) | 1 hr/locality |
| **Verifier** | Spot-checks data against source documents | 1 hr/week |

A team of 3 (data runner + editor + social poster) can cover a county with the automation doing most of the heavy lifting.

### Weekly cadence

```
MONDAY
  □ Data runner: download latest artifacts from GitHub Actions
  □ Editor: review beat sheet and alerts
  □ Editor: assign any breaking items to social poster

TUESDAY–THURSDAY (most board meetings happen Tuesday nights)
  □ Social poster: post digest items to relevant community groups
  □ Social poster: post "Upcoming meeting" alerts for Wednesday/Thursday meetings
  □ Writer: follow up on beat sheet leads (call the township, request FOIA)

FRIDAY
  □ Data runner: run full weekly pipeline (optional, Actions does this automatically)
  □ Editor: curate newsletter draft from digest HTML
  □ Social poster: "week in local government" recap post

ONGOING
  □ Locality researcher: add one new municipality per week
  □ Verifier: spot-check 3-5 records against source documents
```

### The social posting workflow in detail

1. **Download** `digest_social.txt` from GitHub Actions artifacts
2. **Review** each post — does it make sense? is the date accurate? is there anything to add?
3. **Find the right Facebook groups** — search for "[City Name] Neighbors", "[Township Name] Community", "[County Name] News", local NextDoor neighborhoods
4. **Post with context** — add 1-2 sentences of your own: "This is happening in your backyard..." or "I checked the source document and here's what it says..."
5. **Link to source** — include the direct URL to the PDF (in the `🔗` line)
6. **Engage** — stay in the thread and answer questions; link to the full beat sheet for follow-up

### The newsletter workflow

1. Download `newsletter.html` from GitHub Actions artifacts
2. Open in a browser to preview
3. Copy-paste into Mailchimp, Substack, or Beehiiv
4. Add your own editorial intro (2-3 sentences)
5. Send to your list or post publicly

### Story development pipeline

When a social post or alert item looks like a bigger story:

1. **Run the beat sheet** for the relevant topic:
   ```bash
   python3 -m tools.report_beat --segment-dir output/mi --beat data-centers --format html
   ```
2. **Search for all related records:**
   ```bash
   python3 -m tools.search --segment-dir output/mi --query "cascade data center" --sort relevance
   ```
3. **Read the source documents** — click the `🔗` link to open the actual PDF
4. **Note open questions** — beat sheet flags meetings with no minutes published
5. **Draft FOIA requests** — beat sheet includes suggested records to request
6. **Attend the next meeting** — beat sheet shows when the next related meeting is scheduled
7. **Follow up** — check back in next week's run for new records from the same org

---

## Adding a new locality to the registry

Anyone can add a new government body to OpenCommunity. If the body uses one of our supported platforms, it takes about 6 lines of YAML and 10 minutes.

### Step 1: Identify the platform

Go to the government body's website and find their meeting agenda/minutes page. Look at the URL:

| URL pattern | Platform | Works? |
|---|---|---|
| `yourtown.gov/AgendaCenter` | CivicEngage | ✅ Works great |
| `go.boarddocs.com/mi/XXXX/Board.nsf/Public` | BoardDocs | ✅ Works (no PDF download auth) |
| `meetings.boardbook.org/Public/Organization/NNNN` | BoardBook | ✅ Works |
| `TENANT.portal.civicclerk.com` | CivicClerk/Granicus | ✅ Works |
| `yourtown.civicweb.net/portal` | CivicWeb/iCompass | ✅ Works |
| `yourdistrict.primegov.com` | PrimeGov | ✅ Works |
| Uses a custom CMS with PDF links | Direct scraper | ⚠️ Needs custom code |
| JavaScript single-page app | SPA | ❌ Not yet supported |

### Step 2: Write the registry entry

Open `registry/michigan.yaml` and add your entry to the appropriate section. Here's a template for CivicEngage (the most common):

```yaml
- name: "City of Yourtown City Council"
  org_slug: "yourtown-mi"
  place: "Yourtown"
  level: city                        # county | city | township | school
  platform: civicengage
  platform_url: "https://www.yourtown.gov/AgendaCenter"
  priority: 2                        # 1=high traffic, 2=medium, 3=low
  notes: >
    Brief description of the body and what's notable about it.
```

For BoardDocs, find the board code in the URL (`go.boarddocs.com/mi/BOARDCODE/Board.nsf/...`):

```yaml
- name: "Yourtown School District Board of Education"
  org_slug: "yourtown-schools-mi"
  place: "Yourtown"
  level: school
  platform: boarddocs
  platform_url: "https://go.boarddocs.com/mi/yourtown/Board.nsf/Public"
  priority: 2
  notes: >
    BoardDocs. Board code: mi/yourtown.
```

### Step 3: Test it

```bash
python3 run.py --slug yourtown-mi --segment-dir output/mi
cat output/mi/city/yourtown-mi/meetings.json | python3 -m json.tool | head -50
```

You should see JSON records with dates, titles, and URLs. If you get 0 records, check the platform_url and notes field.

### Step 4: Submit a pull request

1. Fork the repository on GitHub
2. Add your entry to `registry/michigan.yaml`
3. Test that it returns records
4. Open a pull request with a title like: "Add Yourtown City (CivicEngage)"

### Locality research checklist

Before submitting, verify:
- [ ] The platform_url loads in a browser and shows meeting documents
- [ ] The URL pattern matches a supported platform
- [ ] The org_slug is unique (check existing entries)
- [ ] The `level` is correct (`county`, `city`, `township`, or `school`)
- [ ] The `place` matches how the community appears in Michigan records
- [ ] You've run the scraper and confirmed it returns records
- [ ] The notes field includes anything useful for future contributors

### Platforms by priority for West Michigan expansion

The following are high-value localities not yet in the registry. Community researchers can verify the platform URL and submit entries:

| Community | County | What to look for |
|---|---|---|
| Walker City | Kent | CivicEngage SPA — may need custom scraper |
| Plainfield Charter Township schools | Kent | Each district uses their own site |
| Holland Charter Township | Ottawa | CivicEngage likely at `hollandtwp.org` |
| Coopersville | Ottawa | Check `cityofcoopersville.com` |
| City of Hudsonville | Ottawa | Check for CivicEngage or BoardBook |
| City of Allegan | Allegan | Check `cityofallegan.net` |
| Saugatuck Township | Allegan | Shoreline communities, active zoning |
| Lakeshore schools | Ottawa/Muskegon | Multiple districts on BoardDocs |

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

# RECOMMENDED: incremental run (only recent + not yet extracted + resumable)
python3 -m extract.pdf_extract --segment-dir output/mi \
    --since-days 30 --skip-existing --delay 1.0 \
    --max-pages 40 --global-max 200 \
    --checkpoint output/extract_checkpoint.json

# Limit to 50 PDFs per org (faster, for testing)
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

### Resource management (important for large runs)

PDF extraction can be slow and memory-intensive. If you ran out of system resources, use these flags:

| Flag | Default | What it does |
|---|---|---|
| `--delay SECS` | `0.5` | Sleep between downloads. Use `1.5` on shared/slow systems. |
| `--since-days N` | none | Only process records from last N days. **Best way to reduce scope.** |
| `--since-date DATE` | none | Only records on/after `YYYY-MM-DD`. |
| `--global-max N` | `0` (unlimited) | Hard stop after N total PDFs across all orgs. |
| `--max-pages N` | `0` (unlimited) | Cap pages per PDF. Use `40` — covers most agendas/minutes. Large packets can be 200+ pages. |
| `--checkpoint FILE` | none | Save progress to JSON. If the run crashes or is killed, restart with the same flag and it skips already-done URLs. |
| `--skip-existing` | off | Skip records that already have `extracted` content. |

**For a system that ran out of memory:**
```bash
# Start small and work up
python3 -m extract.pdf_extract --segment-dir output/mi \
    --since-days 14 \          # Only last 2 weeks
    --skip-existing \           # Don't re-process
    --max-pages 40 \            # Cap page count per PDF
    --global-max 50 \           # Stop after 50 total
    --delay 2.0 \               # Be gentle on the server
    --checkpoint output/extract_checkpoint.json   # Resume if killed
```

**For a full historical extraction (run overnight):**
```bash
python3 -m extract.pdf_extract --segment-dir output/mi \
    --skip-existing \
    --max-pages 40 \
    --global-max 1000 \
    --delay 1.0 \
    --checkpoint output/extract_checkpoint.json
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

## Reports — roll call tracker

`tools/report_votes.py` — surfaces every recorded vote from extracted PDF minutes, with a focus on accountability: who dissented? what failed? which officials vote against the crowd?

Works best after PDF extraction. Pulls from the `extracted.vote_records` field.

```bash
# All votes (last 90 days) to terminal
python3 -m tools.report_votes --segment-dir output/mi

# Split votes only (the story-worthy ones)
python3 -m tools.report_votes --segment-dir output/mi --split-only

# HTML report
python3 -m tools.report_votes --segment-dir output/mi --format html --output reports/votes.html

# Single organization
python3 -m tools.report_votes --segment-dir output/mi --org cascade-township-mi

# Custom date window
python3 -m tools.report_votes --segment-dir output/mi --since 2026-01-01
```

The terminal output shows:
- **Split votes** — all non-unanimous votes with yea/nay counts and dissenter names
- **Failed / denied** — motions that didn't pass
- **Dissent tally** — cross-body ranking of who votes no most often
- **Unanimous votes** — grouped by body for context

The HTML output adds color-coded badges (SPLIT, FAILED, UNANIMOUS) and is easy to scan for story leads.

### Vote tracker options

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--since YYYY-MM-DD` | Only votes from meetings on/after this date (default: 90 days) |
| `--org ORG_SLUG` | Filter to one organization |
| `--split-only` | Only show contested votes |
| `--format` | `text` (default), `html` |
| `--output FILE` | Write to file (default: stdout) |

---

## Reports — dollar tracker

`tools/report_money.py` — aggregates all dollar amounts extracted from meeting documents across all covered bodies. Answers: "how much public money is being approved right now, and where?"

Picks up dollar amounts from `extracted.dollar_amounts` (PDF extraction) and also does a lightweight regex pass on document titles to catch amounts that weren't PDF-extracted.

```bash
# All amounts (last 90 days) to terminal
python3 -m tools.report_money --segment-dir output/mi

# HTML report
python3 -m tools.report_money --segment-dir output/mi --format html --output reports/money.html

# Focus on tax abatements
python3 -m tools.report_money --segment-dir output/mi --tag tax-abatement

# Custom date window
python3 -m tools.report_money --segment-dir output/mi --since 2026-01-01

# Only amounts above $1M
python3 -m tools.report_money --segment-dir output/mi --min-amount 1000000
```

The output shows:
- **Largest individual amounts** — ranked list with context (which document, which body, which date)
- **By organization** — total dollar activity tracked per community
- **By topic tag** — which beats are the most financially active

> **Note:** Totals are additive across documents and may include duplicates (e.g. a budget line that appears in both an agenda and minutes). Use for leads and relative comparison, not as authoritative accounting.

### Dollar tracker options

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--since YYYY-MM-DD` | Only amounts from meetings on/after this date (default: 90 days) |
| `--tag TAG` | Filter to records with this tag |
| `--min-amount N` | Minimum dollar value to include (default: 1000) |
| `--format` | `text` (default), `html` |
| `--output FILE` | Write to file |

---

## Reports — journalist beat sheet

`tools/report_beat.py` — a structured reporter's notebook. For each topic beat, generates a working document with: recent records, open questions, story angles, and suggested FOIA requests.

This is the "what should I be following up on?" tool. It's journalist-facing, not reader-facing.

```bash
# Data center beat to terminal
python3 -m tools.report_beat --segment-dir output/mi --beat data-centers

# All beats as HTML (the most useful form)
python3 -m tools.report_beat --segment-dir output/mi --beat all --format html --output reports/beats.html

# Multiple specific beats
python3 -m tools.report_beat --segment-dir output/mi --beat housing --beat budget --format html -o reports/housing_budget.html

# Tighter date window
python3 -m tools.report_beat --segment-dir output/mi --beat schools --since 30
```

### Available beats

| Beat name | What it covers |
|---|---|
| `data-centers` | Data center permits, AI infrastructure, moratoriums |
| `housing` | Housing development, variances, density, DDA/BRA |
| `budget` | Budget adoptions, millage, tax abatements, contracts |
| `planning` | Planning commission and ZBA cases, zoning changes |
| `schools` | School board: millage, curriculum, staff, closures |
| `broadband` | Broadband/fiber expansion and grants |
| `environment` | Environmental permits, PFAS, water quality |
| `public-safety` | Police, fire, EMS: staffing, contracts, millage |
| `all` | All beats in one report |

Each beat section includes:
- **Open questions** — agenda items with no follow-up minutes published yet (meetings that happened but outcomes haven't been documented publicly)
- **Contested votes** — split or failed votes on beat-relevant topics
- **Dollar amounts in play** — financial figures from relevant documents
- **Recent records** — with extracted highlights (cases, votes, public comments)
- **Story angles** — suggested reporting questions
- **FOIA tips** — specific records to request

### Beat sheet options

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--beat BEAT` | Beat name(s). Repeat for multiple. Use `all` for everything. |
| `--since N` | Look back N days (default: 60) |
| `--since-date YYYY-MM-DD` | Look back to this date (overrides `--since`) |
| `--format` | `text` (default), `html` |
| `--output FILE` | Write to file |

---

## Editorial dashboard

`tools/dashboard.py` — single-page HTML file that gives any collaborator a complete newsroom overview without running any other commands. Open `reports/dashboard.html` in a browser and everything is there: coverage stats, transparency grades, upcoming meetings this week, the highest-priority notable items, a topic heatmap by place, and auto-generated story leads.

**This is the first file non-technical collaborators should open.**

```bash
python3 -m tools.dashboard --segment-dir output/mi --output reports/dashboard.html

# Expand the lookback window for more records
python3 -m tools.dashboard --segment-dir output/mi --since 180 --output reports/dashboard.html
```

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--output FILE` | Where to write the HTML (default: `reports/dashboard.html`) |
| `--since N` | Records lookback window in days (default: 90) |
| `--days N` | Upcoming meetings window in days (default: 7) |

---

## Anomaly detection

`tools/report_anomaly.py` — automatically surfaces the patterns that indicate a big story is brewing. Catches things like:

- **Double meetings** — a body holding both regular AND special meetings every month for 3+ consecutive months (the "Grattan pattern" — contested application under review)
- **Special meeting clusters** — 3+ special meetings in 60 days (crisis? urgent vote?)
- **Gone silent** — a body that was publishing regularly suddenly stops for 60+ days
- **Zero minutes streak** — body has published agendas for 90+ days but never published minutes (OMA issue)
- **Topic spikes** — a tag like `data-center` or `moratorium` suddenly appears at 3× its normal rate

```bash
# Terminal output — all anomalies
python3 -m tools.report_anomaly --segment-dir output/mi

# High priority only — for weekly editorial standup
python3 -m tools.report_anomaly --segment-dir output/mi --min-severity high

# HTML report for collaborators
python3 -m tools.report_anomaly --segment-dir output/mi --format html --output reports/anomaly.html

# JSON for downstream processing
python3 -m tools.report_anomaly --segment-dir output/mi --format json --output output/anomalies.json
```

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--format` | `text` (default), `html`, `json` |
| `--output FILE` | Write to file (default: stdout) |
| `--min-severity` | `high`, `medium`, or `low` (default: `low` = show all) |

---

## FOIA letter generator

`tools/foia.py` — generates ready-to-send Michigan FOIA request letters for government bodies that have transparency gaps. Letters are pre-populated with specific meeting dates, statutory citations (MCL 15.231 and MCL 15.261), response deadline calculations (5 business days), and journalist fee waiver language.

Fill in the `[BRACKETED]` fields before sending.

```bash
# Generate letters for all Grade-F bodies with 3+ open meetings
python3 -m tools.foia --segment-dir output/mi --min-open-meetings 3

# Letter for a specific org
python3 -m tools.foia --segment-dir output/mi --org grand-rapids-public-schools-mi

# HTML — printable, one card per body with print CSS
python3 -m tools.foia --segment-dir output/mi --format html --output reports/foia.html

# Save as individual .txt files (one per org)
python3 -m tools.foia --segment-dir output/mi --split-files --output-dir reports/foia_letters/

# Pre-fill your contact info
python3 -m tools.foia --segment-dir output/mi \
    --requestor-name "Jane Smith" \
    --requestor-email "jane@debatable.news" \
    --requestor-address "123 Main St, Grand Rapids MI 49503"
```

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--org SLUG` | Limit to one org (e.g. `cascade-township-mi`) |
| `--min-open-meetings N` | Only generate if body has N+ open meetings (default: 1) |
| `--format` | `text` (default), `html` |
| `--split-files` | One file per body (use with `--output-dir`) |
| `--output-dir DIR` | Directory for split files |
| `--requestor-name NAME` | Your name (pre-fills letter) |
| `--requestor-org ORG` | Your organization (default: `debatable`) |
| `--requestor-email EMAIL` | Your email |
| `--requestor-address ADDR` | Your mailing address |
| `--no-fee-waiver` | Omit journalist fee waiver paragraph |

**Michigan OMA quick reference:**
- Minutes must be made available within **8 business days** after approval (MCL 15.269)
- FOIA coordinator must respond within **5 business days** (MCL 15.235)
- Fee waivers available for news organizations (MCL 15.234)

---

## Reports — transparency scorecard

`tools/report_transparency.py` — accountability report answering: are government bodies actually publishing meeting minutes as required by Michigan's Open Meetings Act?

Michigan OMA requires minutes to be available within 8 business days of approval. This tool tracks the gap.

**What it detects:**
- **Open meetings**: meetings where an agenda was published (confirming the meeting happened) but minutes have never appeared
- **Coverage rate**: what percentage of each body's meetings have published minutes
- **Special meetings without minutes**: the highest-priority story lead — special meetings often cover controversial decisions
- **Letter grades A–F** for each body

```bash
# Terminal scorecard
python3 -m tools.report_transparency --segment-dir output/mi

# HTML report (shareable with community groups)
python3 -m tools.report_transparency --segment-dir output/mi \
    --format html --output reports/transparency.html

# School boards only
python3 -m tools.report_transparency --segment-dir output/mi --level school

# Raise the bar: flag anything older than 90 days
python3 -m tools.report_transparency --segment-dir output/mi --min-age 90

# Focus on a specific time window
python3 -m tools.report_transparency --segment-dir output/mi --since 2025-09-01
```

**Story angles from this report:**
- Any body with Grade F → candidate for a FOIA request
- Special meetings with no minutes → "What decision was made and why can't residents read about it?"
- Cross-community comparison: "Which township publishes minutes fastest?"

### Transparency scorecard options

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--since YYYY-MM-DD` | Only include meetings on/after this date |
| `--level` | `county` / `city` / `township` / `school` |
| `--min-age N` | Days before flagging a missing minutes (default: 45) |
| `--format` | `text` (default), `html` |
| `--output FILE` | Write to file |

---

## Reports — upcoming meeting calendar

`tools/report_calendar.py` — upcoming meeting calendar and pre-meeting social post generator. Scans published agendas for meetings in the coming days and formats them for community posting.

Pre-meeting posts are among the highest-engagement local news content. Residents want to know about a meeting BEFORE it happens, not after.

```bash
# See what's coming up this week
python3 -m tools.report_calendar --segment-dir output/mi

# Ready-to-paste social posts for upcoming meetings
python3 -m tools.report_calendar --segment-dir output/mi --format social

# HTML calendar (post to community website or newsletter)
python3 -m tools.report_calendar --segment-dir output/mi \
    --format html --output reports/calendar.html

# iCal file (import into Google Calendar or Outlook)
python3 -m tools.report_calendar --segment-dir output/mi \
    --format ical --output output/upcoming.ics

# Next 14 days instead of 7
python3 -m tools.report_calendar --segment-dir output/mi --days 14

# Only meetings with notable topic tags
python3 -m tools.report_calendar --segment-dir output/mi --notable-only
```

The social post format looks like:
```
📋 MEETING ALERT — TUESDAY

Cascade Charter Township Planning Commission meets Tuesday, March 25.
Cascade Township, MI

On the agenda:
• Data Center Moratorium — Public Hearing
• Zoning Ordinance Amendment Discussion
• Site Plan Review: Round Hill Development

Agenda: https://www.cascadetwp.com/...

#CascadeTownship #PlanningCommission #WestMichigan #DataCenter #Moratorium
```

### Calendar options

| Option | Description |
|---|---|
| `--segment-dir DIR` | Source data directory |
| `--days N` | Days ahead to search (default: 7) |
| `--notable-only` | Only meetings with notable topic tags |
| `--format` | `text`, `social`, `html`, `ical` |
| `--output FILE` | Write to file |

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

**Find this week's contested votes (accountability focus):**
```bash
python3 -m tools.report_votes --segment-dir output/mi --since 7 --split-only
```

**See where the big money is being approved:**
```bash
python3 -m tools.report_money --segment-dir output/mi --format html --output reports/money.html
open reports/money.html
```

**Generate a full beat sheet before a story meeting:**
```bash
python3 -m tools.report_beat --segment-dir output/mi --beat all \
  --format html --output reports/beats.html
open reports/beats.html
```

**Find open questions — meetings with no published outcome:**
```bash
# Beat sheet includes open questions, or use search + transparency scorecard:
python3 -m tools.report_beat --segment-dir output/mi --beat planning --since 90
```

**Run a full refresh and generate everything:**
```bash
START=$(date -d '14 days ago' +%Y-%m-%d)
python3 run.py --start $START --segment-dir output/mi
python3 -m extract.pdf_extract --segment-dir output/mi \
    --since-days 14 --skip-existing --delay 1.0 \
    --max-pages 40 --global-max 200 \
    --checkpoint output/extract_checkpoint.json
python3 -m tools.export --segment-dir output/mi --output output/opencommunity --format both
python3 -m tools.digest --segment-dir output/mi --format all --output output/digest
python3 -m tools.report_newsletter --segment-dir output/mi --output reports/newsletter
python3 -m tools.report_transparency --segment-dir output/mi --format html --output reports/transparency.html
python3 -m tools.report_calendar --segment-dir output/mi --format html --output reports/calendar.html
python3 -m tools.report_calendar --segment-dir output/mi --format social --output output/calendar_social.txt
python3 -m tools.report_votes --segment-dir output/mi --since 14 --format html --output reports/votes.html
python3 -m tools.report_money --segment-dir output/mi --since 14 --format html --output reports/money.html
python3 -m tools.report_beat --segment-dir output/mi --beat all --format html --output reports/beats.html
```
