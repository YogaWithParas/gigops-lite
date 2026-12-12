# Stage 5 review, round 3 (base 7508180, head d55d260)

VERDICT: PASS

Round 2 findings:
1. MAJOR, `_claim` / `_release` not taking the saver lock on a shared connection: resolved. review.py:241 and 264 use `with saver.lock, saver.conn as conn:`. New test `test_concurrent_resumes_through_one_shared_checkpointer` (review tests 303-336: 15 cases, 30 threads, one shared checkpointer). With the lock removed in a throwaway worktree the test failed 5 out of 5 times; as written it passed 10 out of 10. My own stress run (40 cases, 3 threads per case, one shared checkpointer, 3 runs) gave 0 sqlite errors, 0 double decisions, 0 undecided cases, 0 stuck cases and 40 claim rows every run.
2. MINOR, claim never released after a hard crash: resolved. `claimed_at` column and `STALE_CLAIM_SECONDS` (review.py:48-56); stale takeover via a guarded UPDATE (review.py:248-257); test `test_stale_claim_from_a_crash_can_be_taken_over`.
3. MINOR, validator placed between fields: resolved (review.py:72-91, fields first, then validators).
4. MINOR, `review_claims` grows forever: resolved by an explanatory comment (review.py:45-47) giving a sound reason to keep the rows.

CRITERIA:
- A run pauses: met. `needs_human` calls `interrupt()` with summary, category, confidence, draft, warnings and allowed decisions (review.py:106-167). Tests: `test_payout_pauses_with_the_case_for_a_reviewer`, `test_risky_draft_pauses_with_the_draft`, `test_empty_writer_text_pauses_for_a_person` (4 cases).
- State survives a brand-new graph instance on the same database and resumes correctly for each decision: met. SQLite checkpointer at `agents/.data/front_desk.sqlite` (review.py:34, 172-183; `.data/` is git-ignored), keyed by `thread_id` (review.py:186-187). Test `test_state_survives_a_restart_and_resumes` covers approve, edit and reject with a new connection and new graph, and checks the models were each called only once. `test_threads_are_kept_apart`.
- An invalid resume payload is rejected with a clear error: met. `parse_decision` (review.py:94-103); tests `test_invalid_payload_is_rejected_clearly` (7 cases), `test_invalid_payload_leaves_the_case_paused` (helper path and raw `Command` path), `test_blank_reviewer_is_rejected`, `test_too_many_bad_raw_answers_leave_it_escalated`.
- Resuming twice does not run the step twice: met. Sequential (`test_resuming_twice_does_not_run_the_step_twice`), separate connections at the same moment (`test_two_resumes_at_the_same_moment_only_one_wins`) and one shared connection (`test_concurrent_resumes_through_one_shared_checkpointer`).

Other checks: every graph path reaches END (graph.py:63-73; `needs_human` -> END; the bad-answer loop is capped by `MAX_BAD_ANSWERS`). No real model call in any test (fake `RunnableLambda` models only). No secrets committed. `langgraph-checkpoint-sqlite==3.1.3` is pinned and uv.lock is committed. Regenerating the graphs with export_graphs gave no diff. README, PROGRESS and the graph docs are updated.

FINDINGS:
1. MINOR, agents/src/gigops_agents/front_desk/review.py:56 and 248-253. Stale takeover assumes a resume never runs longer than `STALE_CLAIM_SECONDS` (300 s, wall clock). Today the resumed `needs_human` step only writes a checkpoint, so this is safe. Stage 6 adds the `ai.review.decided` HTTP audit write. If that call lands in the resumed path, a slow live resume could be taken over and run twice. Fix: when Stage 6 adds it, keep the HTTP timeout well below `STALE_CLAIM_SECONDS` and note the link in a comment. No change is needed for Stage 5.
2. MINOR, agents/src/gigops_agents/front_desk/review.py:197-224. Only `resume_case` takes a claim. A raw `graph.invoke(Command(resume=...))` (as tested in `test_invalid_payload_leaves_the_case_paused`) skips the claim, so it does not get the only-once guarantee. Fix: add a sentence to the `resume_case` docstring (or module docstring) saying that all real resumes, including the Stage 7 HTTP route, must go through `resume_case`.

TESTS:
- agents: `uv sync` ok; `uv run ruff check .` pass; `uv run ruff format --check .` pass (32 files); `uv run mypy src` pass (20 source files); `uv run pytest` 112 passed, 0 failed.
- frontend (docs changed): `npm run scan:legacy` PASS; `npm run typecheck` pass; `npm run verify` pass (it rewrote `frontend/next-env.d.ts`, restored with git checkout).
- api: `npm run typecheck` pass; `npm run build` pass (dist deleted afterwards). Vitest and the smoke test are not applicable yet (Stage 6).
- Experiments in a throwaway worktree of HEAD at /tmp/rv53 (removed afterwards; fake models only, no live calls):
  - export_graphs: no diff.
  - Shared-connection test with the lock removed: failed 5 out of 5 times. As written, the shared and same-moment tests passed 10 out of 10 times.
  - Shared-checkpointer stress run (40 cases x 3 reviewers, 3 runs): clean.
  - `review_cases start` / `decide` CLI: correct, with clear errors for approving a case that has no draft and for a blank reviewer.
