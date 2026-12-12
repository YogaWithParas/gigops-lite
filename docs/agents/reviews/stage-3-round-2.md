# Stage 3, review round 2 (base 93f3617)

VERDICT: PASS

CRITERIA:
- Golden set 30+ with tricky ones: met (32 cases; g22 payout statement is general, g09 "refund requests" inside a QA complaint, g27 seeing invoices is general, g04 overpaid).
- Accuracy, confusion table, clarify share, 1-5 judge score with written rubric: met (score_triage, judge_drafts, render_report and their tests).
- Offline against recorded outputs, live with a cap: met (--recorded; --live capped by GIGOPS_MAX_LIVE_CALLS; --resume and --judge covered end to end with a fake chat model, no network).
- Results file with model, date, call count: met in code; real file waits for the pending live run.
- Scoring maths on a tiny fixed set: met. Rubric in repo with the money hard rule: met.
- Live result pending: met (NEEDS_YOU lists passes of at most 50 calls; cap not raised).
- Rules for every stage: met (no real model call in tests, model from settings, no secrets, tree clean).

FINDINGS:
1. MINOR, run_graph / --live. If the cap is hit on a writer call, that case's triage call is repeated on --resume (up to one wasted call per pass). Fix: document, or reserve two units.
2. MINOR, main(). --resume silently ignored without --live; `--max-calls 0` becomes the default. Fix: parser.error; explicit None check.
3. MINOR, --judge. judge_model is overwritten on each pass, so mixed judges are hidden. Fix: refuse a different judge on an already-judged record.
4. MINOR, agents/README.md. Eval commands not mentioned. Fix: add an Evals section linking to docs/agents/evals/README.md.

TESTS: agents uv sync ok; ruff check pass; ruff format pass (27 files); mypy pass (17 files); pytest 70 passed. frontend typecheck pass; scan:legacy pass; route smoke pass; verify not run (sandbox fonts baseline). api/ unchanged. Nothing run with --live; tree clean.

## Builder response
All four handled after the PASS: the possible repeated triage call is documented in the module docstring; `--resume` without `--live` is a usage error and `--max-calls 0` is rejected (test); a record keeps one judge model and refuses another (test); README lists the eval commands. 72 tests pass.
