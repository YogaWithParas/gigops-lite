# Stage 5 review, round 2 (base 7508180, head 71a67ed)

VERDICT: CHANGES REQUIRED

Round 1 findings:
1. MAJOR, empty clarify output never paused: resolved. graph.py:70-71 sends both `clarify` and `resolve` through `after_writer` (routing.py:79-83). Test `test_empty_writer_text_pauses_for_a_person` covers 4 cases and checks `allowed_decisions == ["edit", "reject"]`. The mermaid file is regenerated; re-running export_graphs in a worktree gave no diff.
2. MAJOR, concurrent double resume: resolved only when each reviewer has its own connection (`test_two_resumes_at_the_same_moment_only_one_wins`; it failed 5 out of 5 times with `_claim` disabled and passed 15 out of 15 times as written). It is not resolved when two threads share one checkpointer, which `check_same_thread=False` allows and an in-process server would do. See new finding 1.
3. MINOR, unregistered type warning: resolved. review.py:40-43, 174; `test_reload_logs_no_unregistered_type_warning`.
4. MINOR, dead `needs_human`: resolved (removed from routing.py).
5. MINOR, no paused test for the `after_resolve` draft_error branch: resolved (same parametrised test, confidence 0.9).
6. MINOR, blank reviewer: resolved. review.py:67-73; `test_blank_reviewer_is_rejected`.
7. MINOR, unbounded bad raw answers: resolved. Capped at `MAX_BAD_ANSWERS` (review.py:151-160); `test_too_many_bad_raw_answers_leave_it_escalated`.
8. MINOR, PROGRESS header: resolved (PROGRESS.md:4).

CRITERIA:
- A run pauses: met. Tests `test_payout_pauses_with_the_case_for_a_reviewer`, `test_risky_draft_pauses_with_the_draft` and `test_empty_writer_text_pauses_for_a_person`; review.py:139-160.
- State survives a brand-new graph instance on the same database and resumes correctly for each decision: met. `test_state_survives_a_restart_and_resumes` checks approve, edit and reject; SQLite checkpointer at review.py:165-176; `.data/` is git-ignored.
- An invalid resume payload is rejected with a clear error: met. `test_invalid_payload_is_rejected_clearly`, `test_invalid_payload_leaves_the_case_paused`, `test_blank_reviewer_is_rejected`.
- Resuming twice does not run the step twice: met for sequential calls and for separate connections (`test_resuming_twice_does_not_run_the_step_twice`, `test_two_resumes_at_the_same_moment_only_one_wins`). Not met when concurrent resumes share one checkpointer connection (finding 1).

FINDINGS:
1. MAJOR, agents/src/gigops_agents/front_desk/review.py:227-251 (`_claim` / `_release`), with review.py:170 and 205-207. `_claim` and `_release` use the checkpointer's shared `sqlite3.Connection` (`saver.conn`) through `with conn:` but do not take `SqliteSaver.lock`, the lock the saver holds around its own statements. When two threads resume through one graph and checkpointer, three things go wrong. First, a claim's `with conn:` commits or rolls back whatever the saver or another claim has in progress on that connection. Second, a failed INSERT's rollback undoes another thread's claim. Third, the sqlite3 cursor state gets corrupted. I reproduced this in a throwaway worktree with fake models: 40 paused cases, one shared `open_checkpointer`, and two threads per case, each calling `resume_case` (80 threads). Over 3 runs, 18 to 22 cases reported success to both reviewers (the double resume that the round-1 fix was meant to prevent). There were also 6 to 9 raw sqlite errors ("cannot commit - no transaction is active", "another row available", "bad parameter or other API misuse", and a UNIQUE failure raised as `DatabaseError`, so it was not mapped to `NotPausedError`). In one run a case was left paused after its resume failed. Only 37 claim rows remained for 39 to 40 decided cases. This matters because the comment at 205-207 promises "only one of them wins". `check_same_thread=False` exists so that one connection can be shared across threads, which is what the Stage 7 FastAPI server will most likely do. The Stage 6 `ai.review.decided` event would then be written twice, and other cases' checkpoint writes can be rolled back. Fix: take the saver's lock around both statements, `with graph.checkpointer.lock, conn:` in `_claim` and `_release`. I tried exactly this: 4 out of 4 runs had 0 errors, 0 double decisions, 0 stuck cases and 40 claims. Add a test that drives concurrent `resume_case` calls for several threads through ONE shared checkpointer.
2. MINOR, review.py:209-216. A claim made just before a hard crash (SIGKILL, power loss or container stop while `graph.invoke` runs) is never released. The case still shows in `pending_review` / `review_cases list`, but every `decide` then fails with "already being decided", and there is no way to recover. Fix: store a `claimed_at` time and treat claims older than a few minutes as stale. Alternatively, add a documented `review_cases unclaim <thread>` command.
3. MINOR, review.py:65-75. The `@field_validator` sits between the `reviewer` and `edited_reply` fields. Pydantic accepts this, but a beginner reading the model sees the fields split. Fix: list both fields first, then the validators.
4. MINOR, review.py:44-48. The `review_claims` table grows by one row per decision and is never pruned. This is harmless at the current scale. Fix: a one-line comment, or delete the claim rows for a thread once its final state has no interrupts.

TESTS:
- agents: `uv sync` ok; `uv run ruff check .` pass; `uv run ruff format --check .` pass (32 files); `uv run mypy src` pass (20 files); `uv run pytest` 110 passed, 0 failed.
- frontend (docs changed): `npm run scan:legacy` PASS; `npm run typecheck` pass; `npm run verify` pass. It rewrote `frontend/next-env.d.ts`, which I restored with git checkout.
- api/: not run (no api/ changes).
- Experiments, run in a throwaway worktree of HEAD at /tmp/rv52 (removed afterwards; fake models only, no live calls):
  - Running export_graphs produced no diff.
  - With `_claim` disabled, the concurrency test fails 5 out of 5 times; as written it passed 15 out of 15 runs.
  - The shared-checkpointer stress run reproduces finding 1.
  - Adding `checkpointer.lock` fixes finding 1.
