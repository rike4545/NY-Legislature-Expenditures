# CONTEXT

Short working state for the next session (person or AI). Read this first, then `README.md`.
Keep it under ~40 lines. Update it at the end of every working session. This repo is public: keep this file technical — no credentials, business plans or private notes.

## Current focus
- Searchable, district-mapped explorer of NYS Assembly and Senate expenditure reports; planned legislation scorecard.

## Decisions locked
- Site copy is plain prose with no em or en dashes (PR #20).
- Weekly data refresh via `refresh.yml`.

## Verify (run before calling anything done)
```bash
python3 scripts/build_data.py
python3 scripts/build_members.py
python3 scripts/build_districts.py
python3 scripts/build_payroll.py
python3 scripts/build_ballotpedia.py
```
Expected: each script exits 0 — the same build steps as `pages.yml`. Fetch scripts hit live state sites; run them only when refreshing data.

## Open questions / deferred
- Issue #16: Senate reports to download.
- Open PR #17 (actions bump).

## Pick up here
Work issue #16 (Senate reports).

_Last updated: 2026-12-06_
