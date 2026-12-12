# Stage 7 review, round 2 (blind reviewer)

Base 1ddd54c, HEAD 2ecc091 (two commits: 26f1ec3 build, 2ecc091 round-1 fixes). Opening the PR is left to the builder after this review, with the owner's approval. It is not counted against the stage.

VERDICT: PASS

CRITERIA:
- FastAPI tests with its test client -> met. agents/tests/test_service.py now has 16 TestClient tests. New ones: test_failed_message_stays_an_error_after_the_run, test_a_service_wide_budget_stops_later_runs, test_live_service_needs_max_calls, test_empty_message_list_is_rejected_not_replaced, test_message_ids_must_be_url_safe, test_run_done_is_sent_even_if_the_run_itself_fails. All pass.
- Proxy route tests -> met. api/tests/ai-front-desk-proxy.test.ts (7 tests). `npm test`: 23 passed.
- Frontend typecheck, route smoke test (new page included) and scan:legacy -> met. typecheck PASS, scan:legacy PASS, test:routes PASS against `next dev` (includes /ai/front-desk).
- Demo fixture mode works with no backend -> met. Playwright with the API stopped: "Demo mode" shown, run gives 4 review cards, a reject leaves 3, no page errors.
- PR opened -> not counted in this review (left to the builder after owner approval, as instructed).

ROUND 1 FINDINGS:
1. MAJOR, failed case shows as queued -> resolved. runs.py:47-51 and 189-196 store the error in service_case_errors. case_view (runs.py:239-267) overlays it. The test asserts `{"total": 2, "drafted": 1, "error": 1}` in both run_done and GET /runs, plus the error text.
2. MAJOR, no service-wide live cap -> resolved. __main__.py:25-40 requires `--max-calls N` with `--live` (exits 2 otherwise; tested). A single LiveCallBudget is shared by the whole process and stacked with the per-run GIGOPS_MAX_LIVE_CALLS cap (__main__.py:59-74). /health reports `live_calls_left`. The test shows that a second run stops with "cap reached" once the shared budget runs out, and that the stop is persisted in GET /runs.
3. MAJOR, review queue lost on reload -> resolved. page.tsx loads /ai/front-desk/review-queue on mount and after each run or decision, and resumes each case with its own run id (`runOf`). Playwright in live mode: 7 saved cards on load (from two runs), one reject left 6, a reload still showed 6, and a new run gave 10.
4. MINOR, id mismatch -> resolved (schemas.py:19 now uses the proxy's pattern; tested with "m.1" giving 422).
5. MINOR, run_done not always sent -> resolved (runs.py:157-173, try/finally; tested).
6. MINOR, empty list ran the samples -> resolved (app.py:49; tested 400, also checked through the proxy).
7. MINOR, getRun failure unhandled -> mostly resolved (now caught and shown). Any EventSource hiccup still ends the run on the page (see new finding 4).
8. MINOR, cap stops invisible -> resolved (amber banner from summary.stopped, page.tsx:187-191).
9. MINOR, unbounded events and queue scan -> recorded as a known limit in PROGRESS.md:100. That is acceptable for a local demo service with at most 50 messages per run. One more consequence to track with it: the proxy's 15 s timeout (api/src/routes/ai-front-desk.ts:11) will eventually turn a slow /review-queue into an error.
10. MINOR, DEMO.md -> resolved (no hard-coded counts; "In live mode" added to the lookup line).

FINDINGS:
1. MINOR. agents/src/gigops_agents/service/runs.py:40-46, 113-115. The new `stopped` column is added only by `CREATE TABLE IF NOT EXISTS`. A front_desk.sqlite made by the round-1 service keeps the old table, and get_run, review_queue and resume then fail with `sqlite3.OperationalError: no such column: stopped` (HTTP 500). I reproduced this with a scratch script on an old-schema database. Why it matters: anyone who ran the round-1 service locally gets a broken page with no clear cause. Fix: after creating the table, check `PRAGMA table_info(service_runs)` and `ALTER TABLE service_runs ADD COLUMN stopped TEXT` if the column is missing. Or note in DEMO.md/README that `agents/.data` must be deleted.
2. MINOR. agents/src/gigops_agents/service/__main__.py:36-40. `--max-calls` has no upper bound. hello.py:33 and triage_samples.py:55 limit it to 1..GIGOPS_MAX_LIVE_CALLS, but here `--max-calls 100000` is accepted, although WORKFLOW sets 200 calls per session. The operator must type the number, so this is not MAJOR. Fix: reject values above the session limit (200, or a setting from NEEDS_YOU.md) with the same kind of message as the other scripts.
3. MINOR. api/src/routes/ai-front-desk.ts:13-18. Every upstream 400 is relabelled `INVALID_REVIEW_DECISION`, including "a run needs 1 to 50 messages" from POST /runs (seen through the proxy). Fix: map 400 to a neutral code (for example `AGENTS_BAD_REQUEST`), or choose the code per route.
4. MINOR. frontend/lib/ai-front-desk.ts:125-128. Leftover from round-1 finding 7: `onerror` still treats any EventSource interruption as the end of the run. The page then fetches a snapshot that may still be running and sets `running` false. Fix: if `getRun(...).running` is still true, poll it (or reopen the stream) until it is false.
5. MINOR. frontend/app/ai/front-desk/page.tsx:141-147. If a resume fails (for example a 409 because another reviewer already decided a saved case), `refreshQueue` is skipped. The stale card stays and shows only the error until a reload. Fix: call `refreshQueue()` in a `finally`.

TESTS:
- agents: `uv sync` OK; `uv run ruff check .` PASS; `uv run ruff format --check .` PASS (42 files); `uv run mypy src` PASS (28 files); `uv run pytest` 152 passed.
- api: `npm run typecheck` PASS; `npm test` 23 passed (2 files); `npm run build` PASS (dist deleted); smoke test (`BASE_URL=http://localhost:4567 npm run smoke:test`) against `tsx src/server.ts` on port 4567, with AGENTS_URL pointing at the offline service on port 8765: ALL PASS. Manual checks through the proxy: empty list 400; run 202, then SSE with 10 case events; review queue listed 8 cases across 2 runs, each with run_id; reject 200; summary updated.
- frontend: `npm run typecheck` PASS; `npm run scan:legacy` PASS; `npm run test:routes` against `next dev -p 3456` (BASE_URL=http://localhost:3456) PASS. `npm run verify` was not run (known baseline: Google Fonts blocked).
- Browser (Playwright/Chromium): live and demo mode as described under criteria; no page errors.
- Experiment: a scratch script outside the repo showed the old-schema database failure (finding 1).
- No live model calls. Every server stopped, agents/.data removed, no worktree left, `git status` clean apart from this report.
