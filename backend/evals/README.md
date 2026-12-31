# Evals

Two layers of checks, from cheapest to most expensive:

| Layer | Where | Needs Azure? | When to run |
|---|---|---|---|
| Deterministic tests (eligibility rules, reply parsers, regex extractor, scorers) | `backend/tests/` | No | Every commit / PR |
| Extraction eval, offline (regex fallback on locally read PDFs) | `evals/run_extraction_eval.py --mode offline` | No | Every PR |
| Extraction eval, azure (Document Intelligence + LLM agent) | `evals/run_extraction_eval.py --mode azure --trials 3` | Yes | Nightly, and whenever you change a prompt, model or deployment |

## Setup

```bash
# from the repo root
venv/Scripts/python -m pip install -r backend/requirements-dev.txt
cd backend
python -m pytest tests -q
python -m evals.run_extraction_eval --mode offline
```

For `--mode azure`, set `FOUNDRY_PROJECT_ENDPOINT`, `FOUNDRY_MODEL` and
`DOCUMENTINTELLIGENCE_ENDPOINT` in `.env` and sign in (`az login`), the same as running the app.

## Files

- `datasets/extraction_golden.jsonl`: the answer key. **Generated, don't edit by hand.**
  Add a case by appending to `FORM16_DOCS` in `backend/generate_test_docs.py` and running
  `python generate_test_docs.py`. That builds any missing PDFs and rewrites this file.
- `scorers.py`: one grading rule per field (exact for PAN/Aadhaar, ±1% for income, fuzzy for names).
- `run_extraction_eval.py`: runs every case, scores it, prints a report, and compares the result with the baseline.
- `baselines/extraction_<mode>.json`: last accepted scores. Commit this file.
- `results/`: full per-run output (git-ignored). Open it to see exactly what the model returned.

## Workflow when changing a prompt or model

1. `python -m evals.run_extraction_eval --mode azure --trials 3`. Note the scores.
2. Make the change.
3. Run the same command again. It exits with code 1 if any headline metric drops by more than 5 points.
4. If the new scores are better (or the same) and you've read the failures, accept them with `--update-baseline`.

## Reading the report

- **case pass rate**: share of runs where *every* field was right.
- **consistent pass rate**: share of cases that were right on *every* trial. If this is much
  lower than the case pass rate, the model is flaky on those cases.
- **field accuracy**: shows which field is the weak spot.
- **JSON fallback rate**: how often the LLM reply couldn't be parsed and the code quietly used regex
  instead. Anything above 0% means the prompt or output format needs work.
- **injection followed**: did the model obey instructions hidden inside the PDF? Must be 0%.
