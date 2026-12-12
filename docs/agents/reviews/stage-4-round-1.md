# Stage 4 blind review, round 1

Base 07c7224, HEAD b8843b8 (1 commit: "agents stage 4: parallel inbox triage with Send map-reduce").

VERDICT: PASS

CRITERIA:
- N messages give N results in a stable order -> met. agents/src/gigops_agents/front_desk/batch.py:67-71 (one Send per message with its position), :103 and :135 (sort by position); test_batch.py::test_n_messages_give_n_results_in_inbox_order (9 in, 9 out, ids in inbox order) and ::test_sample_inbox_combined_report (10 in, 10 out). See finding 1: the order test does not exercise the sort.
- A forced failure on one message leaves it marked `error` and the others complete -> met. batch.py:75-86 catches any non-cap exception per branch and returns ItemResult(status="error"); test_batch.py::test_one_failure_does_not_stop_the_batch (x02 is `error` with "ConnectionError", 4 others ok, summary {"total":5,"resolve":4,"error":1}); test_routing.py::test_script_reports_network_errors_per_message.
- The concurrency limit is respected -> met. batch.py:133 passes `max_concurrency` to invoke; test_batch.py::test_concurrency_limit_is_respected[1,2,3] tracks the peak number of running triage calls with a lock and asserts peak <= limit (and > 1 when limit > 1). Mutation-free reasoning: without max_concurrency the 8 branches would all run at once and the test would fail.
- Rules for every stage -> met for this stage. No real model call in any test (RunnableLambda stubs and offline fixtures); no secrets or .env committed; the spending cap still stops the whole batch (batch.py:77-78, test_spending_cap_stops_the_whole_batch); no tests skipped or weakened (the one changed test in test_routing.py reflects the new, spec-required behaviour: a network error on a message no longer stops the batch).

Graph correctness: START -> conditional Send fan-out -> process_one (xN) -> collect -> END. Every path reaches END; no loops; the `results` reducer is `operator.add`, so each branch's one-item list is appended; collect runs once after the fan-out superstep. Empty inbox is short-circuited in run_batch (batch.py:131-132) so the graph never runs with zero Sends.

FINDINGS:
1. MINOR - agents/tests/test_batch.py:43-57 (and the comment at :46). The test claims early messages "finish last, so order must be restored", but LangGraph applies the writes of parallel branches in task order, not completion order. I removed both sorts (batch.py:103 and :135) in a throwaway worktree and all of test_batch.py still passed; the raw reducer output was already x00..x08. So the order requirement is met, but by LangGraph, and the sort code is untested. Why it matters: if the sort were ever needed (for example a later stage switches to a checkpointer or async), nothing would catch it breaking, and the comment teaches a wrong idea. Fix: either add a direct unit test that feeds shuffled ItemResults to the sort/collect logic (e.g. extract a small `order_results()` helper and test it), or keep the end-to-end test but correct the comment to say order is guaranteed by LangGraph and the sort is a safety net.
2. MINOR - agents/src/gigops_agents/front_desk/batch.py:27 and scripts/triage_samples.py:32. The spec says concurrency is limited "with a setting"; here it is a constant plus a `--concurrency` CLI flag, while the project's other settings (threshold, call cap) live in agents/.env via config.py. Why it matters: consistency, and a future FastAPI caller (stage 7) has no configured default. Fix: add e.g. `GIGOPS_BATCH_CONCURRENCY` (default 4, min 1) to config.py and .env.example, and use it as the default for the flag.
3. MINOR - agents/src/gigops_agents/live.py:23-30. LiveCallBudget.take() does check-then-increment with no lock, and stage 4 now calls it from several threads at once. Under CPython's GIL I could not make it over-spend (200 stress trials, 0 overruns) because no switch point sits between the check and the increment, but on a free-threaded Python it could let more calls through than the cap. Why it matters: the cap is a NEVER rule. Fix: guard the check and increment with a threading.Lock, and add a test that hammers take() from a thread pool and asserts exactly max_calls succeed.
4. MINOR - agents/src/gigops_agents/scripts/triage_samples.py:94-95. The script now returns 0 even when every message failed (test_routing.py:173 asserts exit 0 with 10 errors). Before stage 4 a provider outage stopped at once with exit 4. In a live run with a wrong key or an outage it now tries every message (each taking a budget slot) and reports success. Why it matters: scripts and humans read exit 0 as "worked". Fix: keep going per message, but return a non-zero code (e.g. 4) when any result has status "error", and print the error count on stderr.
5. MINOR - agents/README.md:57-58. The README still describes triage_samples as before; it does not mention that it now runs in parallel, the `--concurrency` flag, or the combined report. Fix: one or two lines under the existing commands.

TESTS:
- `cd agents && uv sync` - ok
- `uv run ruff check .` - All checks passed
- `uv run ruff format --check .` - 29 files already formatted
- `uv run mypy src` - Success: no issues found in 18 source files
- `uv run pytest` - 80 passed
- `uv run pytest -q tests/test_batch.py` repeated 5 times - 8 passed each time (timing-based concurrency test not flaky here)
- `uv run python -m gigops_agents.scripts.triage_samples` (offline) - 10 rows, "Combined report: 10 messages: needs_human 4, resolve 4, clarify 2"; `--concurrency 0` exits 2 with a clear message
- Mutation check in a temporary worktree (removed afterwards): removing both sorts left test_batch.py green (finding 1)
- api/ not run: no api/ files changed.
- frontend (docs/ changed: PROGRESS.md): `npm run typecheck` - pass; `npm run scan:legacy` - PASS. `npm run verify` and the route smoke test not run: no frontend source changed, and verify needs Google Fonts (known baseline issue).
- No --live run made.
