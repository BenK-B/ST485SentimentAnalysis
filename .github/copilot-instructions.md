# Copilot Instructions: NECEC Sentiment Analysis

## Project goal
Collect public text about the New England Clean Energy Connect (NECEC) transmission line (Maine / Hydro-Québec, also called "the CMP corridor"), and measure public **stance** toward it over time and by source. Output: a reproducible pipeline plus a report with time series, source comparison, and aspect breakdown.

Search terms for collectors: "New England Clean Energy Connect", "NECEC", "CMP corridor", "Central Maine Power corridor", "Hydro-Québec Maine", "Question 1 corridor", "western Maine transmission line". Time window: 2017-01-01 to present.

## Stack and layout
- Python 3.9, `uv` or `pip` with `pyproject.toml`. Type hints on all functions. Use `Optional` and `Union` from `typing` instead of `|` annotations for Python 3.9 compatibility. `pydantic` v2 for schemas.
- Lint/format with `ruff`. Tests with `pytest`. Run `ruff check . && pytest` before finishing any task.

```
src/necec/
  schema.py        # pydantic models (see below)
  collectors/      # one module per source: gdelt_news.py, article_fetch.py, reddit.py; dockets.py is optional stretch
  normalize.py     # raw -> unified schema
  dedupe.py        # near-duplicate removal
  relevance.py     # is this actually about NECEC?
  analyze/         # baseline.py (VADER), stance.py (LLM labeler), aspects.py
  evaluate.py      # metrics against gold set
  report.py
data/raw/          # gitignored
data/processed/    # gitignored
data/gold/         # small hand-labeled set, committed (anonymized)
tests/fixtures/    # saved sample HTML/JSON so tests never touch the network
docs/SPEC.md
```

## Unified record schema (`schema.py`)
```
id: str                 # sha1 of (source, url or source_id)
source: str             # news | reddit | docket | youtube | bluesky | letter
outlet: Optional[str]   # e.g. "Bangor Daily News", "r/Maine"
url: Optional[str]
published_at: datetime  # UTC
title: Optional[str]
text: str
author_hash: Optional[str] # salted hash only; NEVER store raw usernames in processed data
parent_id: Optional[str]   # for comments/replies
fetched_at: datetime
```

## Label schema
Stance is toward the **NECEC project itself**, not general tone. A negative article about a construction delay is not automatically ANTI.

- `relevant`: bool. False if the text is not substantively about NECEC (other HQ lines, generic CMP billing complaints, passing mentions).
- `stance`: `PRO` | `ANTI` | `NEUTRAL` | `MIXED`
- `aspects`: list of any of `environment_forest`, `electricity_cost`, `jobs_economy`, `cmp_trust`, `quebec_foreign_power`, `climate_clean_energy`, `referendum_legal`
- `confidence`: float 0-1
- `rationale`: one short sentence (for debugging only)

LLM labelers must return strict JSON validated by pydantic, with retries on parse failure and a cap on concurrent requests. Cache every LLM response keyed by (model, prompt version, record id) so reruns are free.

## Data collection rules (non-negotiable)
- Prefer official APIs and public datasets over HTML scraping. Use PRAW for Reddit, GDELT for news URL discovery, YouTube Data API for comments.
- Respect `robots.txt`, send an honest User-Agent, rate limit every collector, and back off on 429/5xx.
- Do not bypass paywalls, logins, or anti-bot measures. If an article cannot be fetched, store URL + title + date and mark `text=""`.
- Every collector must be **resumable**: checkpoint progress, skip already-fetched IDs, write append-only JSONL to `data/raw/<source>/`.
- Never commit credentials, API keys, or raw scraped data. Read secrets from environment variables; keep `.env.example` with placeholder names only.

## Testing rules
- Tests must not hit the network. Use fixtures in `tests/fixtures/`.
- Every new module gets at least one happy-path and one failure-path test.
- Mock LLM calls with recorded responses.

## Style
- Small, pure functions where possible; side effects (I/O, network) isolated in collectors.
- Log with `logging`, not `print`. Use `pathlib`. Config via a single `config.py` / `config.toml`.
- No new heavy dependencies without noting why in the PR description.

## Pull request expectations
- One module or concern per PR. Reference the issue.
- PR description: what changed, how to run it, what was tested, any known limitations.
- Do not modify `data/gold/` or `docs/SPEC.md` unless the issue says to.

## When unsure
Prefer the simplest approach that satisfies the issue. If the spec is ambiguous, state the assumption in the PR description rather than guessing silently.
