# OpenCommunity Social Intelligence Log

Running record of social media signals relevant to local governance coverage.

Sources: Facebook groups, NextDoor, local news X/Twitter accounts, state legislative accounts.

What to log: resident organizing, new proposals, zoning fights, data center/solar/warehouse announcements, STR conflicts, school board mobilization.

**Format:**
```
## YYYY-MM-DD
**Source:** Platform + group/account name
**Signal:** What was said and by whom
**Jurisdiction:** slug (e.g. cascade-township-mi)
**Action:** what this means for scraper coverage / voice extraction
```

---

<!-- Add new entries below, newest first -->

## 2026-12-29
**Source:** ohiohouse.gov — Ohio House Select Committee on Data Centers (formal state legislature)
**Signal:** June 1 (General Public) and June 8 (Communities & Local Government) hearings. 9 witnesses with written testimony PDFs: Tim Bubb (Licking County Commissioner / CCAO), Andy Rose (Concord Township / CLOUT), Kyle Brooks (Ohio Township Association), Kelli Hykes (Norwich Township Board of Trustees), Keary McCarthy (Ohio Mayors Alliance), Charlie Schilling (Washington County Commissioner), Mark Mills (Mayor of Coshocton), Molly Bryden (Policy Matters Ohio), Nicholas Wallace (Environmental Law & Policy Center). Overwhelming community opposition at June 1 hearing (85+ opponents, 1 proponent). June 8 — official government voices mostly seeking reforms, not block: OTA endorses moratorium authority; OMA preserves local zoning; CCAO wants sales tax exemption reform. Norwich Township (Franklin County) is host to Ohio's largest data center campus + world-scale fuel cell installation and was not notified during permitting.
**Jurisdiction:** ohio-state (statewide), concord-township-oh, norwich-township-oh, washington-county-oh, coshocton-oh
**GKG-worthy:** yes — 19 occurrences written to `kb_claim_occurrence` via migration `20261229_001_ohio_solar_api_committee_voices.sql`. Strengthens: state preemption (kbc_id=84), annexation bypass (48), PILOT reform (87), brownfield precedent (85), utility cost-shifting (2), state tax exemption costs (82). Total occurrences 416→435, jurisdictions 106→111.
**Action:** migration applied to dev_dbt; needs Trent sign-off for prod deploy. Source: ohiohouse.gov/committees/select-committee-on-data-centers/meetings. Outreach target: Andy Rose (CLOUT, Concord Township) — active voice on local control, familiar with the GKG argument. Consider DM with brief once @debatableworld has 2-3 visible Ohio data center posts.
