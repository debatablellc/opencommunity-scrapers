# OpenCommunity Research Methodology

This document explains how OpenCommunity's scraped government meeting records feed into
primary-source policy research, and how that research connects to the
[Debatable Governance Knowledge Graph](https://debatable.world) (GKG).

---

## What the GKG is

The Governance Knowledge Graph (GKG) is a structured, cross-jurisdictional database of:

- **Claims** — transferable policy patterns and factual observations that appear in multiple jurisdictions
- **Occurrences** — primary source evidence linking a specific claim to a specific government body, document, and date

A claim like *"Michigan townships adopting data center moratoriums embed them as zoning ordinance amendments rather than standalone resolutions"* is cross-jurisdictional. An occurrence is the verbatim text from Jamestown Charter Township Ordinance 26-005 that proves it.

The GKG differs from a document archive. It answers the question: **what are governments actually deciding, in what direction, and what do the primary source documents say?**

---

## Research domains

GKG research is currently focused on energy infrastructure and land-use policy:

| Domain | Signal | Why it matters |
|--------|--------|---------------|
| `data-center` | Moratoriums, ordinance standards, application decisions | Hyperscale data centers are reshaping rural land use and utility infrastructure across the Midwest |
| `solar-siting` | Moratoriums, setback ordinances, permit decisions | Agricultural communities are grappling with utility-scale solar on farmland |
| `wind-energy` | Same patterns as solar | Turbine siting conflicts follow a parallel arc to solar |
| `battery-storage` | BESS ordinances, moratoriums | Often bundled with solar and wind regulation |
| `governance-process` | Moratorium mechanisms, retroactive dates, extension patterns | How governments use the moratorium-to-ordinance pathway |

---

## Research tiers

Documents are scored into three tiers:

**Tier 1 — Write a GKG migration**

The document records a decision: moratorium adopted, ordinance adopted or denied, first application filed and decided, moratorium extended. These documents contain verbatim primary source text and vote records. Research product: a SQL migration file adding new claims and occurrences to the GKG.

**Tier 2 — Investigate**

The document signals a pending decision: public hearing notice, planning commission recommendation, staff report released, first reading of an ordinance. Research product: a note in the backlog with the source URL, flagged for follow-up after the decision.

**Tier 3 — Note and backlog**

The document contains relevant discussion but no actionable decision. Research product: the item stays in the scan output for pattern awareness but no migration is written.

---

## Scanning for research candidates

```bash
# Full scan of Michigan output
python -m tools.gkg_scan --segment-dir output/mi

# Tier 1 only, last 90 days
python -m tools.gkg_scan --segment-dir output/mi --tier 1 --since-days 90

# New jurisdictions only (not yet in GKG)
python -m tools.gkg_scan --segment-dir output/mi --exclude-known

# Ohio output
python -m tools.gkg_scan --segment-dir output/oh

# All states, JSON output
python -m tools.gkg_scan --segment-dir output --all-states --format json
```

The scanner matches domain signal patterns against document titles, extracted full text, and URL slugs. URL-slug matching catches filename-based documents (e.g. `26-009_Resolution_Moratorium_Data_Center.pdf`) that would otherwise miss without title text.

---

## Document access tiers

Government documents exist at five access levels. Each requires a different workflow.

### Tier 1 — Public web portal, structured data

The meeting platform (BoardDocs, CivicClerk, CivicEngage, Legistar) has a machine-readable API or structured HTML. OpenCommunity's scrapers extract document metadata and URLs automatically. The document link is in `meetings.json`.

**Workflow:** Run `run.py`, let the scraper populate `meetings.json`, let `gkg_scan.py` surface candidates.

### Tier 2 — Public PDF, machine-readable text

The document is a PDF generated from a word processor or typeset document. Text extraction with `pdftotext` works cleanly.

```bash
# Extract text from a machine-readable PDF
pdftotext document.pdf /tmp/document.txt

# Check extraction quality (look for garbled characters)
head -50 /tmp/document.txt
```

**Workflow:** Run `pdftotext`, read the text, extract verbatim quotes for GKG occurrences.

### Tier 3 — Scanned PDF (image-only)

The document is a scan of a physical paper — no embedded text layer. Common for older documents and small townships that scan paper minutes.

```bash
# Convert first 3 pages to PNG at 200 DPI for vision processing
pdftoppm -r 200 -l 3 document.pdf /tmp/page

# Convert to PNG (if output is PPM)
python3 -c "
from PIL import Image
import glob
for f in sorted(glob.glob('/tmp/page-*.ppm')):
    img = Image.open(f)
    out = f.replace('.ppm', '.png')
    img.save(out)
    print(out)
"
```

Then use a vision-capable model (Claude via Read tool, or LMStudio locally) to read the PNG files directly. Extract verbatim text from the relevant sections.

**Key scanned document sources:** County board minutes, small township ZBA decisions, older ordinance scans.

### Tier 4 — Login-required portal

Some government bodies use platforms that require authentication to access meeting documents (Grandville, MI uses such a system). Public access is unavailable via scraping.

**Workflow:** Contact the government clerk directly. Reference OpenCommunity's public interest mission and request access or document copies. The outreach template:

> Subject: OpenCommunity public records access request — [body name]
>
> I'm reaching out on behalf of OpenCommunity (opencommunityproject.org), an open-source project that indexes local government meeting records to support civic research. We've found that [body name]'s meeting records are behind a login requirement. We'd like to understand whether we can access meeting agendas, minutes, and supporting documents for public research purposes, or whether there's a preferred method for accessing current and historical meeting records. Any guidance would be appreciated.

### Tier 5 — No public portal

The body has no digital meeting records system and does not post documents online. This is rare for bodies above the township level, but exists.

**Workflow:** FOIA request. Use `tools/foia.py` to generate a letter. For systematic research, focus on higher tiers first.

---

## 10-question investigation framework

When a document reaches Tier 1 or Tier 2 status, work through these questions to determine what's worth migrating to the GKG:

1. **What decision was made?** (Moratorium adopted? Ordinance approved? Application tabled?)
2. **What was the vote?** (N–M, unanimous, what board or body?)
3. **What date did it take effect?** (Adoption date, effective date — are they different?)
4. **What specifically is regulated?** (What land uses, what geographic scope?)
5. **What technical standards are set?** (Setbacks in feet, noise levels in dBC/dBA, bond amounts, cooling restrictions?)
6. **Is this a legislative or executive mechanism?** (Zoning ordinance amendment vs. standalone resolution — different legal durability)
7. **Are there dissenters?** (Who voted no, and did they state a reason?)
8. **Is there a retroactive component?** (Effective date before adoption date, to block race-to-file?)
9. **What's explicitly included or excluded?** (Cryptocurrency mining? Commercial solar below X acres? Colocation?)
10. **What's the next step?** (Moratorium expires on date X? Ordinance hearing scheduled? Application pending decision?)

---

## Writing a GKG migration

GKG migrations are SQL files in `debatable-pl/db/migrations/oc/`. They follow a three-section pattern:

**Section 1 — New transferable claims** (if this document introduces a pattern not yet in the GKG)

```sql
INSERT IGNORE INTO kb_claim
  (kbc_text_canonical, kbc_text_display, kbc_type, kbc_stance_direction,
   kbc_domain, kbc_factcheck_status, kbc_first_seen_date, kbc_last_seen_date)
VALUES
('short canonical key phrase all lowercase no punctuation',
 'Human-readable claim statement. Full sentence.',
 'factual', 'neutral', 'governance-process', NULL, '2026-04-20', '2026-04-20');
```

**Section 2 — Occurrences for existing claims** (this document is new evidence for a pattern already in the GKG)

Always use `SET @var = (SELECT kbc_id ...)` to resolve claim IDs — never hardcode numeric IDs, which differ between dev and prod.

```sql
SET @cid_moratorium_bridge = (SELECT kbc_id FROM kb_claim
  WHERE kbc_text_canonical = 'moratorium bridge mechanism...' LIMIT 1);

INSERT INTO kb_claim_occurrence
  (kbco_kbc_id, kbco_topic_slug, kbco_jurisdiction_slug, kbco_jurisdiction_name,
   kbco_source_type, kbco_source_url, kbco_source_label, kbco_source_date,
   kbco_location, kbco_original_text, kbco_analysis,
   kbco_speaker_name, kbco_speaker_role, kbco_authority_tier, kbco_verified_tier)
VALUES
(@cid_moratorium_bridge, 'cascade-township-ai-data-center', 'jamestown-township-mi',
 'Jamestown Charter Township, MI',
 'ordinance', 'https://...', 'Ordinance 26-005 (Apr 20, 2026)', '2026-04-20',
 'Ordinance 26-005 §29.7',
 'Verbatim quote or close paraphrase from the document.',
 'Analysis: what this occurrence establishes, how it connects to or differs from other jurisdictions.',
 NULL, 'official', 'primary', 'unverified');
```

**Section 3 — Occurrences for new claims** (same pattern as section 2, using the `@var` from section 1)

**Critical rules:**
- Never end a GKG migration with a manual `UPDATE kb_claim SET kbc_occurrence_count`. A database trigger (`trg_kbco_after_insert`) handles this automatically — a manual update causes ERROR 1442.
- Always apply GKG migrations to `dev_dbt`, not `dev_oc`. GKG tables live in the main Debatable database.
- `kbco_verified_tier = 'unverified'` on all new inserts — human verification happens separately.

---

## Structured policy standards

The `kb_jurisdiction_policy` table stores structured, queryable regulatory standards per jurisdiction — the numbers that go in a comparison table:

```sql
SELECT kjp_jurisdiction_name, kjp_county, kjp_lifecycle_status,
       kjp_setback_residential_ft, kjp_noise_daytime_dbc, kjp_noise_nighttime_dbc,
       kjp_max_building_sqft, kjp_bond_pct, kjp_cooling_requirement
FROM kb_jurisdiction_policy WHERE kjp_state = 'mi'
ORDER BY kjp_lifecycle_status, kjp_mechanism_date;
```

This powers Signal Brief comparison tables — the "what has your neighbor jurisdiction required?" intelligence that makes the GKG useful to planners and officials.

**Policy lifecycle states:**
- `no-action` → `moratorium` → `moratorium-extended` → `ordinance-draft` → `ordinance-adopted`
- Or: `application-pending` → `application-approved` / `application-denied`

---

## Cross-jurisdiction connection model

The GKG's value is in connections, not isolated facts. When investigating a jurisdiction, look for:

**Geographic spread:** Is the same pattern appearing in adjacent counties or regions? A moratorium in Ottawa County (Jamestown) and Kent County (Cascade) in the same 60-day window is a regional signal, not a local anomaly.

**Mechanism divergence:** Did one township use a resolution and another use a zoning ordinance amendment? The difference matters legally and may predict which survives a legal challenge.

**Standard divergence:** One township sets a 500-foot residential setback; another sets 1,000 feet. The difference becomes the debate about what's reasonable — both numbers belong in the GKG.

**Outcome divergence:** One county approves with conditions; another denies. Comparing the application details and decision rationale reveals what actually drove the outcome.

---

## Priority jurisdiction list (as of Dec 24, 2026)

GKG coverage: **45 transferable claims, 270 primary-source occurrences, 36 jurisdictions across 14 states.**
(States: OH, MI, IN, GA, MA, TN, KY, NY, NJ, NC, OK, MO, CA, VA)

### Michigan (in GKG)

| Jurisdiction | County | Status | Why it matters |
|---|---|---|---|
| Cascade Charter Township | Kent | Ordinance-draft (Dec 2026) | First MI township from moratorium to full ordinance; sets the template |
| Jamestown Charter Township | Ottawa | Moratorium (Apr 2026) | Legislative moratorium (zoning ordinance, not resolution); retroactive date |
| Gladwin County | Gladwin | Moratorium-extended (Aug 2026) | Dual moratorium (data center + renewable energy); county-level |
| Lowell Charter Township | Kent | Application-pending | 237-acre hyperscale facility under review; outcome will be a landmark post-Cascade |
| Gaines Charter Township | Kent | Application-pending (tabled 7-0) | Microsoft rezoning tabled; audio study underway; no ordinance standards set |
| Lenox Township | Macomb | No-action | GKG evidence from March–May 2026; policy mechanism not yet established |

### Ohio (in GKG)

Ohio is the most active state in the dataset — 138+ active moratoriums + 23 outright bans as of Sept 17, 2026. The same 12-month period produced both maximum approvals and maximum local resistance:

| Jurisdiction | County | Status | Why it matters |
|---|---|---|---|
| Shalersville Township | Portage | Moratorium-extended (Oct 2026) | Longest-running OH moratorium (Oct 2024 → Apr 2027+); developer litigation; county two-track process |
| St. Albans Township | Licking | Ordinance-adopted (Mar 10, 2026) | First Licking County ban; permanent zoning exclusion (more durable than moratorium or conditional use) |
| Jerome Township | Union | Ordinance-adopted (Mar 17, 2026) | First OH jurisdiction to complete moratorium → conditional use reclassification; 300-ft setbacks + earthen berm |
| LUC RPC | Logan/Union/Champaign | Coordinating (Apr–Sep 2026) | 28 near-identical township bans reviewed in one season; RPC template coordination model |
| Weathersfield Township | Trumbull | Moratorium (Apr 30, 2026) | Emergency-clause moratorium blocking Bitdeer Niles annexation bypass; extended through Apr 2027 |
| Van Wert City | Van Wert | Application-approved (May 2026) | $10B QTS campus approved via annexation + I-2 rezoning; July 2026 referendum petition failed |
| Van Wert County | Van Wert | Application-approved | County-level context for the QTS campus; planning commission role |
| Pataskala | Licking | Application-denied + Ordinance (Aug + Nov 2026) | 7-0 council rejection + 73.62% charter amendment; two-layer protection model |
| Granville | Licking | Ordinance-adopted (Nov 3, 2026) | 82.45% charter amendment; preemptive/symbolic — no pending proposal; proactive governance |

### Ohio next priority targets

| Jurisdiction | County | Why |
|---|---|---|
| Boardman Township | Mahoning | Near Weathersfield/Bitdeer area; possible moratorium or governance action (research pending) |
| Perry Township | Allen | Google data center site; I-1/I-2 zoning update (not moratorium, permissive) |
| Medina County townships | Medina | Near-Columbus/near-Akron; active moratorium wave spreading to this area |

### Indiana priority targets (not yet in GKG)

| Jurisdiction | County | Why |
|---|---|---|
| Hamilton County | Hamilton | Indianapolis exurb (Noblesville/Fishers area); pending hyperscale proposals; Indiana analog to Licking County OH |

### Other state targets

| Jurisdiction | State | Why |
|---|---|---|
| Prince William County | VA | Application denied Jul 7, 2026 (already in GKG); first documented major county-level denial in this dataset |
| Augusta-Richmond County | GA | Application pending (already in GKG); Georgia governance comparison |
| Pennsylvania suburban counties | PA | Chester/Montgomery/Bucks counties near Philadelphia; similar exurban zoning pressure |
| Wisconsin (Dane County area) | WI | Madison-area data center siting beginning to generate local governance responses |

---

## Research tools (intake pipeline)

Three tools accelerate new-jurisdiction intake from discovery to migration:

### 1. `gkg_news_monitor.py` — daily discovery
```bash
# Scan Google News RSS for new data center governance candidates
python3 -m tools.gkg_news_monitor --since 7
python3 -m tools.gkg_news_monitor --since 1 --save   # append to logs/gkg_candidates.jsonl

# Runs automatically via cron at 7am daily
```
Queries 15 RSS feeds, scores items for governance relevance, deduplicates, returns ranked candidates.

### 2. `gkg-intake.py` — draft migration from URL/brief
```bash
# Located in debatable-pl/bin/
cd ~/debatable-pl
python3 bin/gkg-intake.py <URL>              # fetch + AI extract + write draft .sql
python3 bin/gkg-intake.py <URL> --dry-run    # print draft without writing
python3 bin/gkg-intake.py --brief "text"     # use description instead of URL
```
Fetches URL, runs Ollama qwen3:32b extraction, queries existing claims, writes skeleton migration.
When Ollama unavailable, writes skeleton with REVIEW markers.

### 3. `gkg_status.py` — health dashboard
```bash
cd ~/oc-scrapers
python3 -m tools.gkg_status          # full dashboard
python3 -m tools.gkg_status --gaps   # only gaps (single-occurrence claims + missing standards)
python3 -m tools.gkg_status --format json  # JSON output
```

---

## Contributing research

If you find a Tier 1 or Tier 2 document that isn't in the GKG:

1. Run `python -m tools.gkg_scan --segment-dir output/<state>` to verify it surfaces
2. Open a GitHub issue with: jurisdiction slug, document URL, meeting date, what decision was made
3. If you have access to the document text, include the relevant verbatim excerpt

The GKG is built from public records. Every confirmed decision from a government body — adoption, denial, extension, application — belongs in it.
