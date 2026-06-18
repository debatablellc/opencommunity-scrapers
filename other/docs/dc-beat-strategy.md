# AI Data Center Beat — Strategy & Pipeline

This document explains what we're building on the data center beat, why the geographic expansion matters, and exactly how a government meeting in Van Wert, Ohio becomes a social post, a story draft, or a newsletter item. Read this before touching the Ohio, Virginia, or Iowa registries or the `dc` campaign in marketing-and-creative.

---

## The story in one paragraph

The United States has no federal or state framework for siting AI infrastructure. A $10 billion data center campus gets approved the same way a new Dollar General does — by a township zoning board, with no template, no legal capacity to evaluate the technical claims, and no coordination with the next county over. The result is a patchwork of panicked moratoriums, rubber-stamp rezonings, and public water systems being quietly rebuilt to serve private server farms. This is a local government story happening simultaneously in hundreds of jurisdictions. OpenCommunity is the only project monitoring the government meeting record across all of them.

---

## The three-repo pipeline

Each repo owns one layer. They are not interchangeable.

```
opencommunity-scrapers (this repo, OSS)
  ↓  run.py → output/{state}/meetings.json + PDFs
  ↓  tools/alert.py → output/alert_new_items.json
  ↓  tools/gitlab_issues.py → GitLab story_seed issues
  ↓  tools/feed.py → dc_ai_feed.rss (data center + AI filter)

opencommunity-tools (internal)
  ↓  debatable-pl enrichment: meeting text + cross-state pattern data
  ↓  → fills "why it matters" and "broader pattern" in seed issues
  ↓  digest.py → social copy, newsletter section, beat sheet

debatable (private brand layer)
  ↓  @debatable[state] + @debatableworld social accounts
  ↓  newsletter (Listmonk, Tuesdays)
  ↓  moratorium tracker page (live map fed from registry YAML)
  ↓  subscriber alerts ("your county is next on the agenda")
```

**What belongs where:** If it's about collecting data, it lives here. If it's about editorial judgment (is this newsworthy? what's the angle?), it lives in opencommunity-tools. If it's about publishing to an audience, it lives in debatable.

---

## How a meeting becomes a story seed

1. CI runs at 6 AM and 6 PM UTC. Scrapers pull new meeting records into `output/{state}/`.
2. `tools/alert.py` scores each new item against a set of tags. Items tagged `data-center`, `moratorium`, or `hyperscaler` score high.
3. Scores ≥ 4 get written to `output/alert_new_items.json`.
4. `tools/gitlab_issues.py` reads that file and creates a `~seed ~dc ~{state}` issue in marketing-and-creative with the meeting title, date, body, primary source URL, and editorial scaffolding (hook, why it matters, facts to verify, time sensitivity).
5. debatable-pl (in the debatable repo) enriches the issue body using the extracted PDF text and cross-state pattern data before the editor sees it.
6. An editor assigns the issue to a writer. The writer creates `campaigns/dc/stories/dc_N.md` in marketing-and-creative.
7. When the story reaches `~scheduled`, social copy is attached and queued to the appropriate account.

**The seed file we build manually** (like `output/van_wert_seeds.json`) is for cases where we add new registry coverage and want to generate seeds from research rather than waiting for CI to catch a live meeting. Run:

```bash
python3 -m tools.gitlab_issues \
  --alert-file output/van_wert_seeds.json \
  --min-score 1 \
  --dry-run   # remove --dry-run when GITLAB_TOKEN is set
```

---

## The five story frames

Every alert item on this beat maps to one of these. When writing a seed item's `notes` field or filling in "why it matters" in an issue, name the frame explicitly so writers don't have to re-derive the angle.

### 1. Democracy deficit
**What it is:** A jurisdiction pre-approves an entire use class for a single suitor, removing public hearings from all future projects of that type.

**The Van Wert example:** City Council approved I-2 *permitted use* for data centers — each new campus requires no public hearing. The motion to require conditional use (one hearing per project) died. The residents who would have spoken at those hearings never get the chance.

**Where else:** Prince William County VA (4-3 vote rezoned 2,133 acres adjacent to Manassas battlefield); Jerome Township OH (enacted a moratorium specifically because they felt they had no other lever).

**Content type:** Investigative. Leads with the vote record and the motion that failed.

---

### 2. Water war
**What it is:** Public water infrastructure is being built or reallocated to serve private cooling systems in water-stressed regions.

**The Van Wert example:** Van Wert County is constructing a reservoir on Town Creek for non-potable data center cooling water. In an agricultural county, this raises questions about downstream water rights for farm irrigation.

**Where else:** Mesa AZ, Goodyear AZ, Chandler AZ — Phoenix metro is in a megadrought and several cities have quietly paused new data center water commitments. Maricopa County controls the CAP allocations.

**Content type:** Explainer + data. Requires a water consumption figure (millions of gallons/day) and a comparison to municipal or agricultural use.

---

### 3. Power grid strain
**What it is:** Data center load requests are outpacing grid infrastructure, forcing utility companies to defer or deny connections to other customers.

**Where it's happening:** Northern Virginia — Dominion Power's transmission capacity is effectively exhausted in Loudoun County. Loudoun is trying to push new facilities westward into Fauquier and Stafford counties. PJM mid-Atlantic interconnection queue has thousands of MW of data center requests pending. Texas ERCOT has separate but analogous pressure.

**Content type:** Data journalism. The story is in the PJM queue documents and Dominion's capital expenditure filings — not just in local government meeting records. Local zoning fights are a symptom; the grid capacity crisis is the system.

---

### 4. Agricultural land conversion
**What it is:** Prime farmland is being rezoned for data centers, permanently removing it from agricultural production.

**Where it's happening:** Iowa, Indiana, NW Ohio. The Iowa story is structural — the state offers a 100% equipment sales tax exemption, making it one of the most aggressive hyperscaler recruitment policies in the US. The incentive drives site selection; site selection drives farmland conversion.

**Content type:** Feature. Requires a before/after land use comparison and an interview with a farmer or county extension agent.

---

### 5. State subsidy race
**What it is:** States are competing for hyperscaler investment with tax exemptions and infrastructure subsidies that may not pay back in jobs or tax revenue.

**Iowa example:** 100% equipment sales tax exemption on data center hardware. Microsoft, Meta, Google all have major Iowa campuses. Data centers have very high assessed value but almost no employees — massive tax windfall for school districts in good years, but the underlying jobs argument that justified the exemption is weak.

**NC / Ohio examples:** Ohio has active tax abatement debates at the county level. North Carolina's state legislature is debating whether the deals offered to Apple, Google, and Meta were net positive.

**Content type:** Accountability. Requires public records on the tax incentive terms and a comparison of assessed value to employment figures.

---

## Geographic expansion — phases and rationale

Each phase adds a new state registry and a corresponding social account. Do not add a state registry without also planning the social account — coverage without publishing is just infrastructure maintenance.

### Phase 1 — Ohio (in progress)
**Status:** Van Wert County cluster added (Apr 2026). Jerome Township, Allen County, Perry Township added. CI still only runs `output/mi`.

**What's left:**
- Wire `registry/ohio.yaml` into CI alongside Michigan (`--registry registry/ohio.yaml --segment-dir output/oh`)
- Add OH alert step and merge with MI alert before `gitlab_issues` step
- Create `@debatableoh` social account
- Add Delaware County, Licking County, Washington Township (Franklin County)

**Why Ohio first:** We already have data. Van Wert is the most high-profile active debate in the midwest. Jerome Township is the origin story for a statewide moratorium wave. The story is live and documented.

---

### Phase 2 — Virginia (next sprint)
**Why Virginia:** Northern Virginia is the origin point for the entire US data center industry. Loudoun County alone holds more than a third of all US data center capacity. Prince William County's "Digital Gateway" battle — 2,133 acres rezoned adjacent to Manassas battlefield on a 4-3 vote — is the paradigm case for the democracy deficit frame. The documentary record is rich and accessible.

**Loudoun County** is on Legistar (`loudoun.legistar.com`) — immediate coverage with no scraper work. Confirm the client slug and it's live.

**Bodies to add:**

| Slug | Body | Platform | Story frame |
|---|---|---|---|
| `loudoun-county-va` | Board of Supervisors | Legistar | Power grid strain |
| `prince-william-county-va` | Board of Supervisors | CivicClerk | Democracy deficit |
| `fauquier-county-va` | Board of Supervisors | CivicEngage (likely) | Agricultural land conversion |
| `stafford-county-va` | Board of Supervisors | CivicEngage (likely) | Democracy deficit |

**Create:** `registry/virginia.yaml`, `@debatableva` social account.

---

### Phase 3 — Iowa
**Why Iowa:** Structurally different from Ohio and Virginia. Iowa's story is about state tax policy driving site selection, not local resistance. Microsoft, Meta, and Google all have major Iowa campuses. The 100% equipment sales tax exemption is one of the largest hyperscaler subsidies in the US and is barely covered outside trade press.

**Bodies to add:**

| Slug | Body | Notes |
|---|---|---|
| `dallas-county-ia` | Board of Supervisors | Microsoft campus near Altoona |
| `linn-county-ia` | Board of Supervisors | Google/Meta in Cedar Rapids |
| `iowa-eda` | Iowa Economic Development Authority | State body granting exemptions — what's the ROI? |

**Create:** `registry/iowa.yaml`, `@debatableia` social account.

---

### Phase 4 — Arizona
**Why Arizona:** The water angle is completely distinct from zoning and power. Phoenix metro is in a megadrought. Several cities have quietly paused new data center water commitments. This story cannot be told from zoning documents alone — it requires water board meeting records, CAP allocation data, and utility filings. But local government meeting records are where the decisions get made.

**Bodies to add:**

| Slug | Body | Platform | Story frame |
|---|---|---|---|
| `mesa-az` | City Council | Legistar | Water war |
| `goodyear-az` | City Council | CivicEngage | Water war |
| `chandler-az` | City Council | CivicEngage | Water war |
| `maricopa-county-az` | Board of Supervisors | Legistar | Water war |

**Create:** `registry/arizona.yaml`, `@debatableaz` social account.

---

### Phase 5 — Georgia, North Carolina, Pennsylvania (later)

- **Georgia (Newton County):** Meta's rural campus transformed a county's tax base overnight. Southern template for rural hyperscaler recruitment. Assess value of Newton County BOC + school board (school tax windfall story).
- **North Carolina (Catawba/Davidson):** Apple, Google, Meta building. State legislature debating incentive value.
- **Pennsylvania (Lancaster/York):** PJM interconnection queue crisis. Grid capacity requests from data centers are straining mid-Atlantic transmission. The primary record is PJM queue filings, but local planning commission approvals are the on-ramp.

---

## The national arc — what this is building toward

The individual jurisdiction stories are each locally important. The aggregate story is nationally important: **the US is building the infrastructure layer for AI with no policy framework above the township level**, and the decisions being made right now — where facilities go, who pays for water and power upgrades, which communities win and which resist — will be locked in for decades.

The arc across phases:

| Chapter | Jurisdiction | Frame | Status |
|---|---|---|---|
| Origin | Jerome Township OH | Democracy deficit — first moratorium | Seed created |
| The acceptance | Van Wert OH | Democracy deficit — zoning capture | Seeds created |
| The battlefield | Prince William VA | Democracy deficit — historic preservation | Phase 2 |
| The saturation | Loudoun County VA | Power grid — "won" and drowning in it | Phase 2 |
| The drought | Phoenix metro AZ | Water war — aquifer math | Phase 4 |
| The bribe | Iowa | State subsidy race — tax exemption ROI | Phase 3 |
| The reckoning | TBD | All frames converge | Ongoing |

This arc is a documentary series, a newsletter franchise, and a policy brief. Every registry entry is a primary source node. Every GitLab seed issue is a chapter outline.

---

## Social account routing

The `_account_routing()` function in `tools/gitlab_issues.py` already does this. The table below is the editorial logic behind it.

| Story type | Account | Rationale |
|---|---|---|
| Local vote / moratorium in one jurisdiction | `@debatable[state]` | Actionable for residents of that state |
| Multi-jurisdiction pattern or national trend | `@debatableworld` | Resonates with policy, civic tech, national press audiences |
| Origin story (Jerome Township as template) | Both | Local detail + national resonance |
| Data visualization (moratorium map, water comparison) | `@debatableworld` | Shareable and context-independent |
| Pre-meeting preview ("council votes tonight on data center zoning") | `@debatable[state]` | Time-sensitive, local only |

State accounts do not exist yet for OH, VA, IA, AZ. Creating them should track alongside adding each state's registry — coverage without publishing is just data collection.

---

## Content cadence for the dc campaign

**Automated (CI, twice daily):**
- `calendar_social.txt` → pre-meeting previews for bodies with `data-center` interest tags
- `dc_ai_feed.rss` → debatable-pl picks this up for social copy generation

**Story-driven (when a seed reaches `~scheduled` in marketing-and-creative):**
- Long-form thread on `@debatableworld` for national frames
- State account cross-posts the local angle and primary source link

**Weekly (Tuesdays, Listmonk):**
- Newsletter includes a `dc` section when items exist in the 14-day window
- `debatable-pl` generates the section summary from the week's alert items

**Quarterly:**
- Moratorium tracker update: how many jurisdictions, which states, what outcomes
- This should eventually be a live page on debatable.com fed directly from the registry YAML — every entry with `moratorium` in the notes field is a data point

---

## CI changes needed for multi-state

The current `scrape.yml` only runs `--segment-dir output/mi`. When Phase 2 (Virginia) goes live, the workflow needs:

```yaml
# Run each state registry
- python run.py --registry registry/ohio.yaml --segment-dir output/oh ...
- python run.py --registry registry/virginia.yaml --segment-dir output/va ...

# Alert per state
- python -m tools.alert --segment-dir output/oh --output output/alert_oh.json
- python -m tools.alert --segment-dir output/va --output output/alert_va.json

# Merge before GitLab step
# (add --merge flag to tools/alert.py or merge with jq)
- cat output/alert_mi.json output/alert_oh.json output/alert_va.json \
    | python -c "import sys,json; print(json.dumps(sum([json.load(open(f)) for f in sys.argv[1:]], [])))" \
    > output/alert_new_items.json

# Feed tool per state
- python -m tools.feed --segment-dir output/oh \
    --interests data-center ai moratorium tax-abatement energy \
    --format rss --feed-title "Ohio Data Center Watch" \
    --output output/dc_ai_feed_oh.rss
```

The merge step is the key missing piece. Until it exists, OH and VA seeds must be pushed manually using the `--alert-file` approach.

---

## What to do right now (in order)

1. **Push the 6 Van Wert seeds to GitLab** — set `GITLAB_TOKEN`, `GITLAB_PROJECT_ID`, `GITLAB_BASE_URL` in environment and run:
   ```bash
   python3 -m tools.gitlab_issues --alert-file output/van_wert_seeds.json --min-score 1
   ```

2. **Wire Ohio into CI** — update `scrape.yml` to run `registry/ohio.yaml` alongside Michigan and merge alert outputs.

3. **Create `registry/virginia.yaml`** — start with Loudoun (Legistar, immediate coverage) and Prince William (CivicClerk). See Phase 2 table above.

4. **Add `--merge` to `tools/alert.py`** — needed before multi-state CI can auto-generate seeds.

5. **Create `@debatableoh` social account** — before any OH content goes live.

6. **Create `campaigns/dc/` in marketing-and-creative** — add a story template with the five frames and the geographic arc so writers have a starting point.

7. **Brief debatable-pl on the five frames** — update the enrichment prompt so auto-seeded issues pre-fill "why it matters" with the correct frame language, not generic placeholder text.

8. **Create `registry/iowa.yaml`** — Dallas County and Linn County. Iowa requires no platform research; both counties are likely on standard platforms.
