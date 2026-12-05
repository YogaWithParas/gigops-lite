# Stage 3, review round 1 (base 93f3617)

VERDICT: CHANGES REQUIRED

CRITERIA:
- Golden set of 30+ labelled messages including tricky ones: met (32 cases, 28 clear, 4 vague; payout-statement trap g22; `test_golden_set_shape`, `test_duplicate_ids_rejected`).
- Runner reports accuracy, confusion table, clarify share and an LLM-as-judge 1-5 score: met in code (score_triage, judge_drafts, render_report), but see finding 1.
- Offline against recorded outputs and live with --live --max-calls: met.
- Results to docs/agents/evals/front-desk-latest.md with model, date, call count: partly met (recorded mode drops calls and uses the re-score time; finding 3).
- Scoring maths tested on a tiny fixed set: met. Rubric in repo: met.
- Live result pending: listed, but the command breaks the default per-run cap (finding 2).

FINDINGS:
1. MAJOR, evals/front_desk.py:170-176. `judge.invoke` is outside the try; the real `with_structured_output(JudgeScore)` raises ValidationError or OutputParserException inside invoke, so one bad judge answer crashes the live eval, and predictions are only written after judging, so everything paid for is lost. Fix: guard invoke and validation together; test a stub that raises inside invoke.
2. MAJOR, NEEDS_YOU.md:55 and front_desk.py:258. The pending run tells the next session to set GIGOPS_MAX_LIVE_CALLS=80 and defaults --max-calls to 80, raising the cap without Prateek's approval. Fix: fit within 50 per run (separate judge pass over a recorded file) or ask Prateek; default --max-calls to the setting.
3. MINOR, front_desk.py:268-275, 332. Recorded mode ignores saved calls and uses the re-score date. Fix: save run timestamp; pass saved calls and date to the report.
4. MINOR, front_desk.py:291-307. A run that stops early saves nothing. Fix: save after run_graph and on early stop.
5. MINOR, front_desk.py:285/303. Judge is the same model as the drafter (self-preference). Fix: optional GIGOPS_JUDGE_MODEL, or note the limitation.
6. MINOR, tests/test_evals.py. No end-to-end live-mode test with a stubbed chat model. Fix: add one checking budget counting, record file and report.

TESTS: agents uv sync ok; ruff check pass; ruff format pass (27 files); mypy pass (17 files); pytest 65 passed. frontend typecheck pass; scan:legacy pass; route smoke pass; verify not run (sandbox fonts baseline). api/ not run (unchanged). Tree clean; nothing run with --live.

## Builder response
1. invoke and validation guarded together; tests for errors raised inside invoke, including the real structured-output wrapper on a fake tool-calling model.
2. Live passes default to and never exceed GIGOPS_MAX_LIVE_CALLS. The eval is split into resumable passes: `--live` (saves after every answer, stops at the cap), `--live --resume <record>`, and `--judge <record>`. NEEDS_YOU no longer asks to raise the cap.
3. Records keep `run_at`, cumulative `calls` and `judge_model`, and the report uses them.
4. Saving happens after every prediction and judgement, and on early stop.
5. Optional `GIGOPS_JUDGE_MODEL`; the report notes self-grading when the same model judges.
6. End-to-end test with a fake chat model: stops at a 30-call cap, saves, resumes without re-running any case, totals calls correctly, then the judge pass.
