# OpenCommunity scraper runbook

This repository collects public government meeting agendas, minutes, packets, and notices, then saves structured meeting records with source URLs. State YAML registries configure reusable platform scrapers or select existing direct scrapers for individual jurisdictions. This is the scraper/data repository; Debatable, the GOV portal, and the Signal Brief are separate consumers, not products to implement here.

## Architecture in 10 lines

```text
registry/*.yaml: one YAML list per state, one dictionary per body.
run.py reads the registry and filters by --slug when supplied.
Each entry supplies identity, state, level, platform and priority.
platform: direct selects opencommunity/scrapers/direct/{scraper}.py.
Other platforms select opencommunity/scrapers/platforms/{platform}.py.
platform_url and vendor-specific fields configure platform scrapers.
The selected scraper collects meeting records for a date window.
Records use opencommunity/schema.py and retain source URLs.
run.py tags records and merges them with prior output.
Output: output/{state}/{level}/{slug}/meetings.json.
```

## Start here

Read [CONTRIBUTING.md](CONTRIBUTING.md) for environment setup, entry fields, and the three contribution runbooks. Read the target registry, `run.py`, and relevant existing tool tests before editing. Keep unrelated working-tree changes intact. Registry tooling needs only stdlib, httpx and PyYAML; do not import scraper internals into standalone tools.

## Main backlog: verify entries

```bash
python tools/verify_entry.py --all-unverified --registry registry/mi.yaml
# For each FAIL/REDIRECT/EMPTY: investigate the official site, find the correct
# index, update platform_url/platform in the registry, then rerun with --fix.
python tools/verify_entry.py --all-unverified --registry registry/mi.yaml --fix
pytest t/test_registry.py -v
```

`--fix` removes false flags only for `OK` entries; failures remain unchanged. The tool exits 1 if any entry fails or is empty/redirected. `SKIP` requires manual checking; direct entries have no URL. These are endpoint/content checks, not guarantees of current meetings or successful scraper extraction. Investigate notes about historical archives and policies. Keep failures marked false; do not change notes to claim extraction succeeded without evidence.

## Add an org

```bash
python tools/add_org.py URL
# Replace all placeholders and copy output into registry/{state}.yaml.
# Check existing direct modules first; do not duplicate their jurisdictions.
python tools/verify_entry.py --registry registry/mi.yaml --slug YOUR-SLUG --fix
pytest t/test_registry.py -v
```

Substitute the correct state file. Preserve `verified: false` until an automatic or documented manual check passes. Commit as `registry: add SLUG` or `registry: verify SLUG`, and include the command/result in the PR.

## Add a state

Copy `registry/oh.yaml` as a format template, replacing Ohio's entries rather than retaining them. Start with `[]` if necessary. Use `add_org.py` for each official meeting URL, set the state and slug suffix, verify, and run static validation. Target county boards and the largest 10–15 cities; partial coverage is welcome. Regenerate the coverage tables in README and CONTRIBUTING with `coverage_report.py`.

## Boundaries

- Do not add a new platform scraper without opening an issue first.
- Do not modify `run.py` or existing platform/direct scrapers for registry work.
- Do not hardcode numeric IDs in `org_slug`; vendor IDs belong in URLs/configuration.
- Do not invent `platform_url` values. Mark uncertain real URLs `verified: false` and record the unresolved check in `notes`.
- Do not add dependencies beyond `requirements.txt` for these tools.
- Mock HTTP in tool tests; never make network calls in pytest.

## Validation

Run the full suite after changes; the original baseline was 167 passing tests. New tests increase the count. Require zero failures.

```bash
pytest t/                                        # full suite
pytest t/test_registry.py -v                     # all state registries
python tools/verify_entry.py --slug SLUG          # content check (live HTTP)
python tools/check_platforms.py --stale-only      # migrated platform checks
python tools/coverage_report.py                  # Markdown coverage table
```

Use `python -m pytest` if the pytest executable cannot import the local package. Use `--registry registry/{state}.yaml` for non-Michigan live checks. Missing `verified: false` is the report's “Verified” convention, not proof of a historical audit.
