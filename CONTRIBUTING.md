# Contributing to OpenCommunity

OpenCommunity collects public meeting agendas, minutes, packets, and notices from county boards, cities, townships, and school districts. A state registry selects an existing platform or direct scraper; `run.py` saves structured meeting records with source links. The primary backlog is entries marked `verified: false`. Project: [opencommunityproject.org](https://opencommunityproject.org). Example consumer: [debatable.world](https://debatable.world).

Use Python 3.10+ from the repository root. Set up once:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e . pytest
```

If your system only provides `python3`, use it to create the environment. `python -m pytest` also works for every `pytest` command below.

## Runbook A: Verify an existing entry (10 minutes)

1. Find an entry marked `verified: false` in `registry/mi.yaml` or another state file.
2. Run `python tools/verify_entry.py --slug YOUR-SLUG`. For another state, append `--registry registry/oh.yaml` (substitute its state code).
3. If `OK`, remove that entry's `verified: false` line, or rerun with `--fix` to remove it automatically. For `FAIL`, `REDIRECT`, or `EMPTY`, find the actual meeting index through the government's official website, update `platform_url` and `platform` if necessary, and rerun. Leave the flag in place until it passes. `SKIP` requires manual verification; direct entries have no URL to check.
4. Run `pytest t/test_registry.py`.
5. Commit with `registry: verify YOUR-SLUG` and open a PR with the verification command and result.

Batch verification and automatic cleanup:

```bash
python tools/verify_entry.py --all-unverified --registry registry/mi.yaml --fix
```

The verifier follows redirects, waits 0.5 seconds between requests, and uses a 10-second request timeout. Override with `--delay N` and `--timeout N`; use `--json` for structured results. It exits 1 when any checked entry is `FAIL`, `REDIRECT`, or `EMPTY`, while still fixing other `OK` entries. `--fix` preserves comments and formatting and changes only false flags on successful entries. It never guesses replacement URLs or modifies notes.

`OK` means the requested endpoint/content check passed. CivicEngage checks its URL/signature; BoardDocs requires nonempty meeting data; BoardBook requires an organization page title; Legistar requires meeting table rows; HTML/Foxbright pages require at least three PDF or agenda/minutes links. This does not prove documents are current, concern the right board, or can be extracted successfully. Inspect those separately when the notes flag historical or policy-only content. Other platforms return `SKIP` for manual checking. To check actual scraper output:

```bash
python run.py --registry registry/mi.yaml --slug YOUR-SLUG --segment-dir output/mi
# Inspect output/mi/{level}/YOUR-SLUG/meetings.json and its source document links.
```

## Runbook B: Add a new org (20 minutes)

1. Find the government's meeting index URL, not its homepage or a single PDF.
2. Run `python tools/add_org.py URL`.
3. Replace `BODY NAME HERE`, `SLUG-HERE-XX`, `PLACE HERE`, and `xx`; set the right `level` and `priority`. Paste into `registry/{state}.yaml`, sorted by county/city name within the relevant section. Follow [registry/oh.yaml](registry/oh.yaml) for the YAML list format. Keep `verified: false` until checked.
4. Run `python tools/verify_entry.py --registry registry/{state}.yaml --slug YOUR-NEW-SLUG`.
5. If `OK`, remove `verified: false`, or rerun with `--fix`. For other results follow Runbook A; unsupported automatic checks require manual evidence in the PR.
6. Run `pytest t/test_registry.py`. This validates every state registry, including new files.
7. Commit with `registry: add YOUR-NEW-SLUG` and open a PR with the official source and check result.

Required fields: `name`, `org_slug`, `place`, `state`, `level`, `platform`, `priority`, and a one-sentence `notes`. Use `county`, `city`, `township`, or `school` for `level`; priority is 1 (must-have), 2 (important), or 3 (nice-to-have). Slugs are unique lowercase names ending in the two-letter state code, such as `example-township-mi`; never append a vendor's numeric ID.

Non-direct entries need `platform_url`. Existing `platform: direct` entries need `scraper: module_name` and no URL. Check `opencommunity/scrapers/direct/` before adding a duplicate jurisdiction. The scaffold includes `platform_id` for PrimeGov; Granicus needs a meeting archive URL containing `view_id=N`. A detected platform is a starting point, not proof of working meetings. Network failures produce an unverified `html_board` fallback and an explanation on stderr.

Do not modify `run.py` or existing scrapers for registry work. Open an issue before proposing a new platform scraper.

## Runbook C: Add a new state (1–2 hours)

1. Create `registry/{state}.yaml` as an empty list: `[]`. Use the two-letter lowercase postal code. Use [registry/oh.yaml](registry/oh.yaml) as a format template, replacing the empty list when you add the first entry.
2. Target the top 10–15 cities and all county boards, running `python tools/add_org.py URL` for each official index. Replace placeholders, set the state, and verify each entry using Runbook B. Do not invent URLs to fill coverage gaps.
3. Run `python tools/check_platforms.py --registry registry/{state}.yaml`. `STALE` indicates a mismatch or missing endpoint; `TIMEOUT`/`ERROR` require investigation; `VERIFY` still needs verification. This tool checks platform identity, while `verify_entry.py` checks meeting-page content.
4. Run `pytest t/test_registry.py`, then `pytest t/`. Regenerate the coverage table with `python tools/coverage_report.py` and update the marked table in this guide and README.
5. Open a PR with the state, sources, check results, and remaining gaps. Partial states are welcome.

## Registry coverage

Generated by `python tools/coverage_report.py`; `--json` emits per-state counts plus a Total row. “Verified” counts entries without an explicit `verified: false` flag, including existing direct scrapers and legacy entries. It does **not** certify that every counted entry was checked. Level columns count entries, including separate county commissions and road commissions, not distinct jurisdictions.

<!-- coverage:start -->
| State | Entries | Verified | Counties | Cities | Townships | Schools |
|-------|-------|-------|-------|-------|-------|-------|
| az | 20 | 20 | 6 | 10 | 0 | 4 |
| ca | 27 | 27 | 8 | 16 | 0 | 3 |
| ga | 17 | 17 | 11 | 2 | 0 | 4 |
| in | 15 | 15 | 4 | 8 | 0 | 3 |
| mi | 105 | 39 | 66 | 16 | 13 | 10 |
| mn | 17 | 17 | 3 | 12 | 0 | 2 |
| ny | 27 | 27 | 11 | 10 | 0 | 6 |
| oh | 29 | 29 | 3 | 19 | 3 | 4 |
| pa | 18 | 18 | 10 | 5 | 0 | 3 |
| tx | 26 | 26 | 10 | 8 | 0 | 8 |
| wi | 21 | 21 | 10 | 7 | 0 | 4 |
| Total | 322 | 256 | — | — | — | — |
<!-- coverage:end -->

## Runbook D: Submit a community voice to the Governance Knowledge Graph (5 minutes)

The [Governance Knowledge Graph (GKG)](https://debatable.world/knowledgebase/ai-data-centers) records who said what, in which jurisdiction, about cross-state issues like data center siting, solar farm permitting, utility cost-shifting, and zoning. Every verified voice strengthens the evidence base for the claims on [debatable.world](https://debatable.world).

**Two ways to contribute:**

### Option 1 — GitHub issue (easiest)

Open an issue using the **"Submit a community voice (GKG)"** template. Fill in the speaker's name, what they said, the source URL, and the meeting date. The reviewer applies it and you are credited in the audit log.

### Option 2 — API (for scripts and scrapers)

```bash
curl -s -X POST https://debatable.world/publicapi/contribute \
  -H "Content-Type: application/json" \
  -d '{
    "type": "add_occurrence",
    "submitted_by_name": "Alex Johnson",
    "submitted_by_email": "alex@example.com",
    "data": {
      "claim_id": 1,
      "topic_slug": "ai-data-centers",
      "jurisdiction_slug": "cascade-township-mi",
      "jurisdiction_name": "Cascade Charter Township, MI",
      "source_type": "meeting-minutes",
      "source_url": "https://cascadetwp.com/meetings/2026-03-11-minutes.pdf",
      "source_label": "Planning Commission Minutes, March 11 2026",
      "source_date": "2026-03-11",
      "original_text": "The proposed cooling towers would generate noise levels exceeding 55 dB at the nearest residential property line.",
      "speaker_name": "Jane Smith",
      "speaker_role": "resident",
      "location": "p. 4 / Public Comment #3"
    }
  }'
```

**Required fields in `data`:** `claim_id`, `topic_slug`, `jurisdiction_slug`, `source_url`, `source_date`, `original_text`.

**Get the list of valid `claim_id` values:**
```bash
curl -s https://debatable.world/publicapi/contribute/claims | python3 -m json.tool
```

**What you can submit:** `add_occurrence` (new voice) and `update_occurrence` (correction to an existing record). New claim types and new topics require internal access.

**What happens next:** Your submission is queued with status `pending`. The maintainer reviews and approves or rejects it. Approving an `add_occurrence` applies it immediately to the database and writes an audit log entry. You will not receive an automated email confirmation — if you need confirmation, include your email and mention it in the note field.

**Voice quality bar:**
- Named speaker preferred (anonymous voices accepted but weighted lower)
- Must be from a public government record (minutes, transcript, testimony PDF, official notice)
- Quote or close paraphrase — not a journalist's summary of what was said
- Source URL must be publicly accessible
