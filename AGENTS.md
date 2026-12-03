# AGENTS.md

Project: NECEC (Maine / Hydro-Québec transmission line) stance and sentiment analysis pipeline.

**Read `.github/copilot-instructions.md` first.** It defines the goal, repo layout, record schema, label schema, collection rules, and testing rules. Those apply to every task.

Python compatibility floor: Python 3.9. Use `Optional` and `Union` from `typing` rather than `|` type annotations, including Pydantic model fields.

## Quick commands
- Install: `pip install -e ".[dev]"`
- Lint: `ruff check .`
- Test: `pytest`

## Hard rules
- Never commit credentials or anything under `data/raw/` or `data/processed/`.
- Use official APIs where available; respect robots.txt and rate limits; never bypass paywalls.
- Tests must not use the network; use `tests/fixtures/`.
- Stance is toward the NECEC project, not general tone. Do not change the label schema without an explicit issue.

## Definition of done for any task
1. Code is typed, `ruff check .` is clean, `pytest` passes.
2. New behavior has tests using fixtures.
3. PR description explains how to run it and lists limitations.
