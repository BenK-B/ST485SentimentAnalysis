# NECEC Pipeline Specification

This document defines the behavior of each pipeline module. The current
implementation includes shared schemas, configuration and logging, record
normalization, deduplication, GDELT news discovery, and robots-aware article
fetching. Reddit collection and the analysis/report modules remain planned.

## Shared conventions

- The pipeline covers public text about the New England Clean Energy Connect
  (NECEC) project from 2017-01-01 onward.
- Stance means a text's position toward NECEC itself, not its overall tone.
- Normalized data uses `necec.schema.UnifiedRecord`; labels use
  `necec.schema.Label`.
- Collection is resumable and append-only under `data/raw/<source>/`. Processed
  outputs belong under `data/processed/`. These directories must not be committed.
- Tests use saved fixtures or mocks and never make network requests.
- Fetchers honor robots.txt, identify themselves with an honest User-Agent, use
  rate limits, and back off on HTTP 429 and 5xx responses. They do not bypass
  paywalls, logins, or anti-bot controls.
- The GDELT DOC API currently limits searches to the most recent three months
  and returns at most 250 articles per query. GDELT `seendate` is stored as a
  date proxy unless article metadata provides a publication date; it is not
  represented as a confirmed publisher timestamp.
- Article dates extracted without a time component are represented at midnight
  UTC; the original date source is retained in the raw record.

## Module specifications

### `collectors/gdelt_news.py`

- **Purpose:** Discover candidate news articles using GDELT and the project
  search terms.
- **Inputs:** Search terms; timezone-aware start and end datetimes within the
  GDELT DOC API's rolling three-month window; checkpoint state; collector
  configuration.
- **Outputs:** Append-only `data/raw/news/gdelt_discovery.jsonl` records
  containing URL, title, GDELT date proxy, source metadata, and the query term;
  updated `data/raw/news/gdelt_checkpoint.json` state.
- **Key edge cases:** Empty query results; duplicate URLs across query terms;
  missing title/date; the 250-result API cap; dates outside GDELT's supported
  range; malformed responses; rate limits and transient 5xx responses;
  interruption and restart.
- **Acceptance criteria:** `collect_gdelt_news` uses the official GDELT DOC
  API, validates its time range and records, and deduplicates URLs across
  searches and restarts. Completed search terms are checkpointed after
  append-only writes; retries are bounded and paced; the command
  `python -m necec.collectors.gdelt_news` runs the collector. Tests use recorded
  API fixtures and never access the network.

### `collectors/article_fetch.py`

- **Purpose:** Retrieve readable article text from discovered public URLs where
  fetching is permitted.
- **Inputs:** News discovery records with an absolute HTTP(S) URL, title, and
  available date; a compliant User-Agent and fetch configuration.
- **Outputs:** Append-only `data/raw/news/articles.jsonl` records with extracted
  text and article metadata, or the original URL/title/date with `text=""` and
  an explicit fetch status; updated
  `data/raw/news/article_fetch_checkpoint.json` state.
- **Key edge cases:** robots.txt disallow; paywall/login/anti-bot barriers;
  unavailable robots.txt; non-HTML or malformed pages; extraction yields no
  text; timeout, 429, and 5xx; redirects and encoding issues.
- **Acceptance criteria:** `fetch_article` checks robots.txt before a page
  request and fails closed if robots.txt cannot be retrieved; it does not
  follow redirects or bypass access controls. Fetch failures preserve metadata,
  empty text, and a status; transient failures are retryable on later runs.
  `collect_articles` appends records, checkpoints progress, and skips terminally
  processed URLs. The command `python -m necec.collectors.article_fetch` runs
  the fetcher. Fixture-based tests cover extraction, disallowed robots rules,
  retryable failures, and resume behavior without network access.

### `collectors/reddit.py`

- **Purpose:** Collect public NECEC-related Reddit submissions and comments
  through PRAW.
- **Inputs:** Search terms, date range, PRAW credentials from environment,
  checkpoint state, and rate-limit configuration.
- **Outputs:** Append-only raw submission/comment records and checkpoint state.
- **Key edge cases:** Missing credentials; deleted or removed content; missing
  timestamps; duplicate comments across searches; API throttling; interrupted
  pagination.
- **Acceptance criteria:** Uses PRAW and environment-provided credentials;
  resumes by ID without duplicate writes; preserves public text and parent
  relationships; only a salted hash may represent an author in processed data;
  tests mock PRAW and do not access the network.

### `collectors/dockets.py` (optional stretch)

- **Purpose:** Optional future collection of relevant public regulatory or
  legal docket documents. Docket collection is out of the initial pipeline
  scope.
- **Inputs:** None for the initial pipeline. A future implementation requires
  an explicitly selected public docket source, search terms, date range, and
  checkpoint state.
- **Outputs:** Raw docket records with available title, URL, date, and extracted
  public text.
- **Key edge cases:** Source-specific pagination; inaccessible or scanned
  documents; duplicate filings; unavailable metadata; source/API changes.
- **Acceptance criteria (if implemented):** Only public, permitted materials
  are collected; collection resumes from checkpoints; inaccessible text
  retains metadata; source-specific behavior and failure paths have offline
  fixture tests.

### `normalize.py`

- **Purpose:** Convert source-specific raw objects into the unified record
  schema.
- **Inputs:** A raw mapping, its `source` value, and a timezone-aware
  `fetched_at`; raw mappings provide `published_at`, `text`, and either `url`
  or `source_id`.
- **Outputs:** `UnifiedRecord` instances with stable IDs, UTC timestamps, and
  normalized nullable metadata.
- **Key edge cases:** Missing/invalid dates or identity; naive timestamps;
  unsupported source names; missing optional metadata; empty article text;
  raw author names that must not be copied.
- **Acceptance criteria:** Output validates against `UnifiedRecord`; IDs use
  SHA-1 over `source + ":" + (url or source_id)`; timestamps are UTC; absent
  optional values become `None`; missing text or invalid field types fail
  explicitly; only `author_hash`, never raw usernames, enters processed
  records; tests cover URL/source-ID identity and malformed inputs.

### `dedupe.py`

- **Purpose:** Remove exact and near-duplicate records without discarding
  unrelated items. First group exact duplicates by a stable content hash, then
  apply MinHash/LSH from `datasketch` to three-word shingles.
- **Inputs:** Normalized records, with source and stable IDs.
- **Outputs:** The ordered `UnifiedRecord` list with the first record from
  each cluster, plus a log entry listing retained and duplicate IDs.
- **Key edge cases:** Identical text with different URLs; syndicated articles;
  short generic texts; empty text; repeated records across restarts; LSH false
  positives/negatives around the configured similarity threshold.
- **Acceptance criteria:** Exact hashing runs before MinHash/LSH; similarity
  threshold is configurable and defaults to `0.85`; exact hashes use
  case-folded, whitespace-normalized text; texts shorter than six words use
  exact deduplication only; LSH retrieves a wider candidate set, then filters
  using the configured MinHash similarity threshold; the first-seen record is
  retained and each duplicate cluster is logged without its text; retained IDs
  and provenance are stable; tests use fixtures for exact, near, and
  non-duplicate records.

### `relevance.py`

- **Purpose:** Determine whether text is substantively about NECEC rather than
  a passing mention or an unrelated CMP/Hydro-Québec topic.
- **Inputs:** A normalized record and the project-specific relevance criteria.
- **Outputs:** A relevance decision, with a reason suitable for audit/debugging.
- **Key edge cases:** Other Hydro-Québec lines; generic CMP billing complaints;
  ambiguous "corridor" references; a single passing mention; empty text.
- **Acceptance criteria:** Decisions concern NECEC specifically, use the
  `relevant` label field, and have offline positive and negative test cases.

### `analyze/stance.py`

- **Purpose:** Label relevance, stance toward NECEC, aspects, confidence, and a
  short debugging rationale with an LLM.
- **Inputs:** Normalized record; model and prompt version; bounded concurrency
  and retry configuration; SQLite response cache.
- **Outputs:** A `Label` instance validated from strict JSON, stored in the
  response cache.
- **Key edge cases:** Invalid JSON; missing/extra keys; invalid enum values;
  confidence outside `[0, 1]`; provider failure; retries exhausted; cache hit;
  irrelevant text; mixed arguments or sentiment unrelated to the project.
- **Acceptance criteria:** A small `LLMClient` protocol isolates provider I/O.
  The initial provider implementation uses the OpenAI Responses API through
  `httpx` and reads `OPENAI_API_KEY` from the environment. Responses are parsed
  and validated by Pydantic; parse/validation failures retry only up to the
  configured cap; concurrent requests remain bounded; a SQLite database at
  `data/processed/llm_cache.sqlite3` stores the raw JSON response under the
  composite key `(model, prompt_version, record_id)`; cache hits avoid another
  LLM call and cached responses are still validated before use; tests use
  recorded/mock responses and cover valid, invalid, retry, and cache paths.

The provider boundary is intentionally small:

```python
from typing import Protocol


class LLMClient(Protocol):
    async def complete_json(self, *, model: str, prompt: str) -> str: ...
```

`OpenAIResponsesClient` implements this protocol. It returns the raw response
text for validation and does not construct `Label` objects itself.

#### LLM JSON output contract

The labeler returns one JSON object with exactly these keys:

```json
{
  "relevant": true,
  "stance": "PRO",
  "aspects": ["climate_clean_energy"],
  "confidence": 0.85,
  "rationale": "The text supports NECEC as a source of clean electricity."
}
```

- `relevant`: JSON boolean.
- `stance`: exactly one of `PRO`, `ANTI`, `NEUTRAL`, or `MIXED`.
- `aspects`: JSON array containing zero or more of `environment_forest`,
  `electricity_cost`, `jobs_economy`, `cmp_trust`, `quebec_foreign_power`,
  `climate_clean_energy`, and `referendum_legal`.
- `confidence`: JSON number from 0 through 1 inclusive.
- `rationale`: one short sentence, for debugging only.
- No extra keys or prose outside the JSON object are accepted. The object must
  validate as `Label` before it is returned or cached as a validated result.

The cache is a SQLite file at `data/processed/llm_cache.sqlite3`. Its table uses
`(model, prompt_version, record_id)` as a composite primary key and stores the
provider's raw JSON response and a creation timestamp. Persist the response to
that key before validation; when a response fails validation and is retried,
replace the raw response at the same key with the newest attempt. A rerun with
the same tuple reuses the latest response; a model or prompt version change
creates a distinct row. The key must be checked before making a provider
request, and the raw response must be parsed and validated on cache reads.

### `analyze/baseline.py`

- **Purpose:** Produce a non-LLM sentiment baseline with VADER for comparison;
  it does not replace project-specific stance labels.
- **Inputs:** Normalized text records.
- **Outputs:** VADER compound and component sentiment scores linked to record
  IDs.
- **Key edge cases:** Empty text; punctuation/emojis; non-English text;
  negative tone about an event that is not anti-NECEC.
- **Acceptance criteria:** Scores are reproducible for the same text and
  VADER version; empty text is handled explicitly; results are not mislabeled
  as stance; unit tests do not require external resources.

### `analyze/aspects.py`

- **Purpose:** Summarize the defined NECEC aspects represented by validated
  labels.
- **Inputs:** Normalized records and validated labels.
- **Outputs:** Per-record aspect assignments and/or aggregate aspect counts.
- **Key edge cases:** Empty aspect lists; multiple aspects; irrelevant records;
  unknown aspect names from invalid upstream data.
- **Acceptance criteria:** Uses only the seven declared aspect values;
  aggregates are reproducible and exclude irrelevant records where required;
  tests cover empty, single, and multiple-aspect inputs.

### `evaluate.py`

- **Purpose:** Measure labeler performance against the committed, anonymized
  hand-labeled gold set.
- **Inputs:** Gold labels and model/baseline predictions linked by stable
  record IDs.
- **Outputs:** Overall and per-label metrics for relevance, stance, and aspects.
- **Key edge cases:** Missing predictions; labels absent from a split;
  class imbalance; multi-label aspects; empty evaluation set.
- **Acceptance criteria:** Metrics and denominators are reported explicitly;
  absent classes do not cause opaque failures; gold data is not changed by
  evaluation; fixture-based tests cover standard and degenerate cases.

### `report.py` and `notebooks/necec_report.ipynb`

- **Purpose:** Present reproducible time-series, source-comparison, and aspect
  summaries for NECEC public-text stance in a Jupyter notebook.
- **Inputs:** Processed records, validated labels, and evaluation results.
- **Outputs:** The source notebook at `notebooks/necec_report.ipynb`, static
  HTML at `data/processed/report.html`, and chart PNGs under
  `data/processed/charts/`.
- **Key edge cases:** Empty periods/sources; missing dates; changing source
  volume; labels marked irrelevant; small sample sizes.
- **Acceptance criteria:** The notebook exports to static HTML and saves each
  chart as PNG; stance is distinguished from general sentiment; counts and
  denominators are clear; report generation is deterministic from fixed
  inputs; empty groups are handled without fabricated values.

## Assumptions and known limitations

- Python 3.9 is the minimum supported version. CI uses Ubuntu 22.04 with
  Python 3.9.
- The provider slot is resolved to the OpenAI Responses API, accessed through
  the existing `httpx` dependency; no provider client or cache implementation
  is part of this scaffold.
- The optional docket collector remains a stub and is not part of the initial
  pipeline scope.
- `datasketch` provides the MinHash/LSH implementation for near deduplication.
- The report notebook, HTML export, and PNG charts are specified deliverables;
  they are not generated yet.
- Nullable record metadata defaults to `None`. Both record timestamps must be
  timezone-aware and are normalized to UTC.
- `data/` is the default data root and `NECEC_DATA_DIR` can override it.
- The `.env.example` contains variable names with empty values only; actual
  secrets are supplied locally through environment configuration.
- A specific public docket source remains unspecified.
  Docket collection is optional; the provider, cache backend, dedupe algorithm,
  word-shingle size, threshold, and report format are specified above. The
  GDELT DOC API is suitable for ongoing collection but cannot supply the full
  2017-to-present history in one query because its current DOC search window is
  limited to three months. Historical backfill needs a separate public GDELT
  dataset or archive workflow. Reddit and analysis modules remain
  unimplemented.
