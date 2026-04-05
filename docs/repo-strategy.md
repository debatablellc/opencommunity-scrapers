# Repository Strategy

This document describes how the codebase is organized across three repositories — `opencommunity-scrapers` (this repo, open source), `opencommunity-tools` (internal editorial intelligence), and `debatable` (private brand/publishing layer) — and what steps are needed before open sourcing.

---

## What stays in this repo (open source)

`opencommunity-scrapers` is the civic data infrastructure layer. Its job is to reliably collect, normalize, and distribute public government meeting records. Everything in this repo is platform-agnostic and reusable by any civic technologist, journalist, or researcher.

**Keep:**

- `scrapers/platforms/` — all platform scrapers (CivicEngage, CivicWeb, BoardDocs, BoardBook, CivicClerk, Thrillshare, Foxbright, PrimeGov, Granicus, Revize, Documents-on-Demand, html_board)
- `scrapers/direct/` — all direct scrapers for bodies with one-off CMS platforms
- `registry/` — state registry YAMLs (Michigan and any future states)
- `normalize/` — core `MeetingAsset` schema, tagger, and related utilities
- `extract/pdf_extract.py` — PDF text and structure extractor
- `run.py` — main runner and registry loader
- `Dockerfile` and `.github/workflows/scrape.yml` — CI/CD infrastructure
- `tools/export.py` — DuckDB/Parquet export
- `tools/search.py` — interactive full-text search
- `tools/feed.py` — RSS/Atom feed generator
- `tools/alert.py` — new-item alerting and checkpoint management
- `tools/report_calendar.py` — upcoming meetings calendar and iCal export
- `officials/` schema and `loader.py` — but not the populated YAML data files (those move internal; see below)

**Why keep scrapers open source:** The platform scrapers work against any U.S. state — not just Michigan. Any civic technologist, journalist, or researcher can fork this repo and add a state registry YAML to get the same pipeline for their region. Open sourcing the infrastructure layer attracts contributors, improves platform coverage for everyone, and positions the project as a public good — which supports press coverage and grant funding.

---

## What moves to opencommunity-tools (internal)

`opencommunity-tools` is the editorial intelligence layer. These tools transform raw civic data into publishable journalism. They embed Debatable's editorial judgment about what makes a government action newsworthy, how to score transparency, and which angles surface stories readers actually care about. This is the competitive moat.

**Move:**

- `tools/digest.py` — news briefing generator (social posts, newsletters, terminal briefs)
- `tools/report_beat.py` — journalist beat sheets
- `tools/report_newsletter.py` — LaTeX editorial newsletter renderer
- `tools/report_transparency.py` — accountability scoring (who posts minutes, response time, completeness)
- `tools/report_votes.py` — roll call vote tracker
- `tools/report_money.py` — dollar amount tracker and budget trend analysis
- `tools/report_anomaly.py` — pattern and anomaly detection (double meetings, gaps, outliers)
- `tools/report_coverage.py` — scraper coverage reporting
- `tools/report_org.py` — per-organization editorial summary
- `tools/report_trends.py` — trend analysis across time and jurisdiction
- `tools/report_overview.py` — cross-jurisdiction overview report
- `tools/foia.py` — FOIA letter generator
- `tools/dashboard.py` — editorial dashboard (HTML)
- `tools/datacenter_report.py` — sector-specific report (data centers)
- `tools/analyze.py` — general analysis utilities
- `officials/` YAML data files — contain PII (emails, phones, roles) and are not for public distribution

**Why keep these internal:** The editorial tools encode the judgment calls that make Debatable useful — what threshold makes something a "notable" vote, how to score a body's transparency record, which dollar amounts are newsworthy at the local government scale. Publishing these would let anyone replicate the editorial product without the brand investment. The infrastructure (scrapers, schema, PDF extractor) is the public good; the editorial layer is the product.

---

## What stays in debatable (private, the brand layer)

`debatable` is the publishing and subscriber engagement layer. It consumes outputs from `opencommunity-scrapers` (via CI webhook) and `opencommunity-tools` (via direct import or API) to deliver journalism to readers.

**Keep in debatable:**

- `debatable-pl` — AI enrichment pipeline: takes `alert_combined.json` → generates social copy, flags story leads, tags interest areas
- Social media posting automation — the first-to-cover timing advantage
- Newsletter delivery with subscriber management
- "Your Government Dashboard" app backend and frontend
- Subscriber interest matching — connecting readers to their specific government bodies
- Webhook receiver that processes `alert_combined.json` from this repo's CI
- Paid tier features: custom FOIA tracking, personalized government alerts, meeting reminders

---

## Migration steps before open sourcing

Complete these steps in order before making `opencommunity-scrapers` public:

1. **Remove internal pitch documents** — delete `docs/debatable-media-brief.tex` and `docs/debatable-media-brief.pdf`. These are internal pitch materials not intended for public attribution.

2. **Move editorial tools to opencommunity-tools** — migrate the files listed in the "What moves to opencommunity-tools" section above. Update any imports in `run.py` or `scrape.yml` that reference them.

3. **Split officials/ data from officials/ code** — keep `officials/loader.py` and `officials/schema.py` in this repo (the loading logic is useful to contributors); move the populated YAML data files (person records with emails, phones) to `opencommunity-tools` or a private data store.

4. **Sanitize the GitHub Actions workflow** — audit `.github/workflows/scrape.yml` for any hardcoded internal URLs, internal repo references, or webhook details that reveal internal infrastructure. Secrets are fine as `${{ secrets.X }}` references; the secret values themselves are not in the repo.

5. **Update README** — add a note that editorial tools are available separately via `opencommunity-tools`. Reference it as "companion editorial intelligence tools" to signal that the pipeline is complete but the editorial layer is a separate product.

6. **Audit requirements.txt** — verify no internal packages or private PyPI indexes are referenced.

7. **Tag a release** — tag `v1.0.0` at the first public commit. The changelog should highlight the platform coverage (12 platforms, 84+ bodies, Michigan registry) as the headline capability.

---

## How the three repos work together on an active campaign

The AI data center beat is the first campaign where all three layers are running simultaneously. Here's the concrete flow:

```
scrape.yml (this repo, runs 6AM/6PM UTC)
  │
  ├─ run.py --registry registry/ohio.yaml → output/oh/
  ├─ run.py --registry registry/virginia.yaml → output/va/
  │
  ├─ tools/alert.py → output/alert_new_items.json
  │   (items tagged data-center/moratorium/hyperscaler score high)
  │
  ├─ tools/feed.py --interests data-center ai moratorium
  │   → output/dc_ai_feed.rss  (consumed by debatable-pl)
  │
  └─ tools/gitlab_issues.py → marketing-and-creative GitLab
      (creates ~seed ~dc ~oh issues automatically)

opencommunity-tools (internal, runs after webhook fires)
  │
  └─ debatable-pl reads dc_ai_feed.rss + alert_combined.json
      → enriches seed issue bodies with "why it matters" text
      → generates social copy drafts
      → queues newsletter section items

debatable (private brand layer)
  │
  ├─ @debatableoh / @debatableva / @debatableworld post social copy
  ├─ Listmonk sends Tuesday newsletter with dc section
  └─ moratorium tracker page (fed from registry YAML)
```

The marketing-and-creative GitLab repo (hosted at `merc7.local`) is the handoff point between scrapers and publishing. Seed issues created here carry labels `~seed ~dc ~{state}` and flow through: `~seed → ~researching → ~drafting → ~editing → ~scheduled → ~published`.

Story files live in `campaigns/dc/stories/dc_N.md` in marketing-and-creative. Each has frontmatter: `state`, `body_slugs`, `frame` (one of the five story frames), `account_routing`.

For the full campaign strategy including geographic expansion phases, story frames, and what to do next: **[docs/dc-beat-strategy.md](dc-beat-strategy.md)**

---

## The open source pitch

The platform scrapers (CivicEngage, BoardDocs, CivicWeb, CivicClerk, BoardBook, PrimeGov, and more) work against any U.S. state — not just Michigan. Any civic technologist, journalist, or researcher can fork this repo, write a state registry YAML, and get the same full pipeline: automated scraping, PDF extraction, structured exports, search, and alerting.

Michigan is the reference implementation. The architecture is designed so that adding Ohio, Indiana, or Illinois is a YAML file and a few direct scrapers for bodies on unsupported platforms.

**Public good framing:** Government meeting records are legally public. Making them machine-readable at scale is an infrastructure problem that benefits everyone — journalists, researchers, community organizers, and residents. Open sourcing the scraper layer turns a single-state project into a national civic data commons.

**Competitive moat:** The editorial layer (what makes something newsworthy, how to score a government body's transparency record, how to turn a 156-page PDF into a social post) stays internal. That judgment is what Debatable sells. The scrapers are the infrastructure that makes the judgment possible — open sourcing them grows the ecosystem without giving away the product.
