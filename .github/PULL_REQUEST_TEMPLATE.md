## What this PR does

<!-- One sentence summary -->

## Type

- [ ] New registry entry (supported platform — YAML only)
- [ ] New direct scraper
- [ ] Platform scraper fix or improvement
- [ ] Tag / extraction improvement
- [ ] Documentation

## Testing

```bash
# Command used to test
python run.py --slug ___-mi

# Result
# X assets returned
```

## Checklist

- [ ] Scraper returns `list[MeetingAsset]` from `.scrape()`
- [ ] Uses `httpx` (not `requests`)
- [ ] Logs asset count at `INFO` level
- [ ] `org_slug` added to registry with `notes` field explaining the platform
- [ ] If direct scraper: registered in `DIRECT_SCRAPERS` in `run.py`
