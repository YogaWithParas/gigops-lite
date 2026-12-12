# Progress
Status: IN PROGRESS
(Allowed values: IN PROGRESS | SETUP COMPLETE | BLOCKED: waiting on human | ALL STAGES DONE)
Current stage: Project 1 (stages 0-7) done; PR to main waits for Prateek's OK. Next: stage 8 (Project 2).

| Stage | Status | Base SHA | Review rounds | Summary |
|---|---|---|---|---|
| Harness | DONE | 5c78bf3 | n/a (setup only) | Spec, workflow, progress, needs-you, learning log, blind reviewer and tutor agents, stop gate hook, settings and ignore rules (commit e080db9). |
| 0 (Python service setup) | DONE (live run pending) | e080db9 | 2 (round 1: CHANGES REQUIRED, 1 MAJOR + 4 MINOR; round 2: PASS, 3 MINOR fixed after) | uv project with pinned versions and lock file; settings from agents/.env with clear errors; live-call budget; dry-run-by-default hello script; 16 offline tests that strip every key. Round 1 caught that the pending live run was not logged and that the call cap setting was never enforced. |
| 7 (serve it and show it) | DONE (live run pending; PR waits for your OK) | 1ddd54c | 2 (round 1: CHANGES REQUIRED, 3 MAJOR + 7 MINOR; round 2: PASS, 5 MINOR fixed after) | FastAPI service (start run, get run, SSE progress, resume, review queue; runs and cases kept in SQLite), api/ proxy under /ai/front-desk/ (503 when the service is down; 7 Vitest tests), Next.js page /ai/front-desk with inbox, live stream and review queue, recorded demo run when no backend, frontend audit shows ai.* events on messages, DEMO.md. Checked end to end in a browser in both modes. |
| 6 (tools and audit events) | DONE (live run pending) | d340afa | 2 (round 1: CHANGES REQUIRED, 1 MAJOR + 6 MINOR; round 2: PASS, 2 MINOR fixed after) | api/: POST /audit (Zod, ai.* only), GET /tasks/:id, GET /agents/:id, GET /audit/entities/:id, Vitest (16 tests), smoke test extended. agents/: httpx client with clear errors and a 5 s timeout, three tools, resolve as a ToolNode loop capped at 4 tool calls, ids in a reply must come from the message or a tool result (otherwise a person checks), ai.triage.completed / ai.review.requested / ai.review.decided events that never stop a case when the API is down. |
| 5 (human in the loop) | DONE | 7508180 | 3 (round 1: CHANGES REQUIRED, 2 MAJOR + 6 MINOR; round 2: CHANGES REQUIRED, 1 MAJOR + 3 MINOR; round 3: PASS, 2 MINOR fixed after) | Payout and QA dispute cases, and drafts that break the rules, pause with interrupt() and wait for a person; state saved in SQLite so a case survives a restart; resume with approve, edit or reject plus reviewer name; bad answers rejected clearly (and re-asked if sent raw); resuming twice refused, even when two reviewers click at the same moment (atomic claim in SQLite). review_cases script. 112 tests. |
| 4 (parallel inbox) | DONE (live run pending) | 07c7224 | 1 (PASS, 5 MINOR fixed after) | Whole inbox triaged in parallel with the Send API; results kept in inbox order; one failed message is recorded and the rest finish; concurrency limit respected; spending cap still stops everything (budget now thread-safe); concurrency is a setting (GIGOPS_BATCH_CONCURRENCY). 83 tests. |
| 3 (evals) | DONE (live run pending) | 93f3617 | 2 (round 1: CHANGES REQUIRED, 2 MAJOR + 4 MINOR; round 2: PASS, 4 MINOR fixed after) | 32-message golden set with tricky and vague cases; tested scoring maths (accuracy, confusion table, clarify rates); LLM-as-judge against a written rubric; live evals run in resumable, capped passes that save after every answer; optional separate judge model. 72 tests. Round 1 caught that one bad judge answer could crash a paid run and lose everything, and that the pending run would have raised the call cap without your approval. |
| 2 (routing) | DONE (live run pending) | 6aa2711 | 1 (PASS, 5 MINOR fixed after) | Router after triage: low confidence or invalid answers go to clarify, payout and QA disputes go to a person with no draft, task and general questions get a drafted reply that is double-checked for length and money promises. Graph picture generated from code. 53 tests. |
| 1 (triage node) | DONE (live run pending) | 5b26faf | 1 (PASS, 4 MINOR fixed in stage 2) | One-node StateGraph that fills in a TriageResult form with structured output; every answer re-validated; broken answers marked invalid instead of crashing; 10 sample messages; offline fixture table. 34 tests. |

## Live model usage
| Date | Stage | Command | Calls | Tokens reported | Notes |
|---|---|---|---|---|---|

## Stage 0 plan (base e080db9)
Teaches: how a LangGraph project is set up, how models are configured without hard-coding them, and why tests use fake models.
Files: agents/pyproject.toml, uv.lock, .env.example, README.md, src/gigops_agents/{config,live}.py, scripts/hello.py, tests/{conftest,test_config,test_hello}.py.
Tests: missing key and missing model give clear errors; tracing needs flag and key; live-call budget stops at the cap; hello dry run makes no call; hello live path tested with a fake model; agents/.env is git-ignored.

### Stage 0 status for Prateek (plain English)
1. The Python side of the project now exists in `agents/`, with its tools and versions locked so it installs the same way on any machine.
2. It knows which AI model to use from a settings file, refuses to make a paid call without a key, and caps how many paid calls one run can make.
3. Two blind reviews ran: the first found the cap setting was not actually enforced and the pending live test was not written down; both fixed, second review passed.

## Stage 1 plan (base 5b26faf)
Teaches: StateGraph, a node, state as a typed dict, and structured output (the model must fill in a Pydantic form).
Files: agents/src/gigops_agents/front_desk/{schemas,prompts,state,triage,graph,samples}.py, live.py (budget wrapper), scripts/triage_samples.py, data/inbox_samples.json, data/triage_fixture_outputs.json, tests/test_triage.py.
Tests: each category passes through; seven kinds of broken output are caught and marked invalid instead of crashing; network errors are not hidden; prompt carries the edge rules; samples cover all categories plus two vague ones; the budget wrapper stops extra calls; script offline and live-without-key paths.

### Stage 1 status for Prateek (plain English)
1. The front desk can now read a message and fill in a fixed form: summary, category, confidence and reason.
2. If the AI's answer breaks the form (a made-up category, a confidence of 1.5, plain text), the message is flagged instead of trusted.
3. The blind review passed first time with four small suggestions, all handled in the next stage.

## Stage 2 plan (base 6aa2711)
Teaches: conditional edges (a router function picks the next node), pure routing rules, and generating the graph picture from code.
Files: front_desk/{state,prompts,routing,graph,samples}.py, scripts/{triage_samples,export_graphs}.py, docs/agents/graphs/front-desk.md, tests/{fakes,test_routing}.py, agents/README.md.
Tests: one per route; money and disputes never get a draft; exactly-at-threshold is trusted; threshold validated; invalid triage goes to clarify; empty writer reply is an error; stale mermaid picture fails a test; script stops cleanly on cap or network errors; production with_structured_output path exercised on a fake tool-calling chat model (stage 1 review MINOR 2).

### Stage 2 status for Prateek (plain English)
1. Each message now goes one of three ways: ask for more detail, hand to a person (anything about money or disputes), or draft a reply.
2. Drafts are double-checked in code for length and money promises, because a model can ignore its instructions.
3. The blind review passed first time; its five small suggestions are all fixed.

## Stage 3 plan (base 93f3617)
Teaches: evals. A golden set with known answers, scoring maths you can test, a confusion table, and an LLM-as-judge with a written rubric.
Files: agents/evals/{front_desk_golden.jsonl,reply_rubric.md}, src/gigops_agents/evals/front_desk.py, tests/test_evals.py, docs/agents/evals/README.md.
Tests: scoring maths on a 5-case fixed set (right, wrong, invalid, vague); missing predictions reported; golden set shape (30+, all categories, vague cases, the payout-statement trap); judge records valid and broken answers and skips undrafted cases; report text; re-scoring a recorded file for free; live mode refuses without a key or with a cap above the setting.

### Stage 3 status for Prateek (plain English)
1. There is now a test set of 32 messages with known right answers, and a scorer that reports accuracy, which categories get mixed up, and reply quality graded by a second AI against a written rubric.
2. Paid eval runs stop at your call cap and save after every answer, so a crash or the cap never wastes money; you continue with --resume.
3. The first blind review found two real problems (a crash that could lose a paid run, and raising the cap without asking); both fixed, second review passed.

## Stage 4 plan (base 07c7224)
Teaches: map-reduce with the Send API. One dispatch step fans out one `process_one` branch per message; a reducer (`Annotated[list, operator.add]`) merges the results; a collect step builds the summary. `max_concurrency` caps how many branches run at once.
Files: src/gigops_agents/front_desk/batch.py, scripts/triage_samples.py (now uses the batch, `--concurrency`), tests/test_batch.py, tests/test_routing.py.
Tests: N messages give N results in inbox order even when early ones finish last; one forced failure becomes an `error` result while others complete; concurrency limit respected for 1, 2 and 3 (thread counter); spending cap stops the whole batch; empty inbox and bad concurrency; sample inbox combined report.

### Stage 4 status for Prateek (plain English)
1. The whole inbox is now processed in parallel (4 at a time by default), and the report comes back in inbox order with a combined count per route.
2. If one message fails, it is marked as an error and the rest still finish; the run then exits with an error code so a failed live run never looks like success.
3. The blind review passed first time with 5 small fixes, including making the spending counter safe when several messages call the model at once.

## Stage 5 plan (base 7508180)
Teaches: human in the loop. `interrupt()` pauses a node and hands the case to a person; a checkpointer (SQLite, `agents/.data/`, git-ignored) saves the paused state under a `thread_id`; `Command(resume={...})` continues it.
Files: front_desk/review.py (ReviewDecision, parse_decision, needs_human node, open_checkpointer, pending_review, resume_case), graph.py (optional checkpointer; drafts with warnings or errors go to needs_human), state.py, scripts/review_cases.py, tests/test_review.py, pyproject (langgraph-checkpoint-sqlite==3.1.3).
Design note: LangGraph replays stored resume values in order, so the node never raises on a bad answer (that would replay the bad answer forever). It pauses again with `last_error`. The helper validates before resuming, so normal use never reaches that path.
Tests: payout pauses with summary and no draft; risky draft pauses with draft and warnings; clean draft does not pause; restart on the same database then approve, edit, reject; threads kept apart; 7 invalid payloads; invalid answer leaves the case paused; resume twice refused and models called once; unknown thread; no checkpointer still escalates; script round trip.

### Stage 5 status for Prateek (plain English)
1. Money questions, QA disputes and any draft that breaks the rules now stop and wait for a person, who approves, edits or rejects with their name. Waiting cases are saved to disk, so nothing is lost if the service restarts.
2. Try it with no cost: `review_cases start`, `review_cases list`, `review_cases decide ...` (see agents/README.md).
3. The reviews took 3 rounds. They caught a case that said "escalated" but never reached the queue, and two reviewers deciding the same case at the same moment. Both fixed and proven by tests that fail without the fix.

## Stage 6 plan (base d340afa)
Teaches: tool calling. The model asks for a tool (an AIMessage with tool_calls), a ToolNode runs it, the result goes back as a ToolMessage, and the loop repeats until the model writes text or a cap is hit. Also: keeping the API the system of record, and writing audit events from a graph without repeating them on resume.
Files: api/src/routes/{audit,tasks,agents}.ts, api/src/data/synthetic.ts, api/src/types.ts, api/tests/ai-routes.test.ts, api/scripts/smoke-test-api.mjs; agents/src/gigops_agents/gigops_api.py, front_desk/{tools,resolve_tools}.py, graph.py (tools optional, request_review and record_decision nodes), state.py, batch.py, scripts/triage_samples.py (--with-api), tests/test_tools.py.
Design notes: request_review runs before the pause and record_decision after it, so neither event repeats when needs_human re-runs on resume. Tool failures come back as text telling the model not to guess. Calls past the cap still get a "Skipped" answer, because providers reject a tool call with no result.
Tests: client success, 404, down, 5xx, 400, non-JSON, no data, timeout, unsafe ids, non-ai events; tools return facts or safe text; reply facts all come from tool results; unconfirmed ids go to a person; API down; tool cap; audit events in order with a checkpointer and through the HTTP client; audit failure does not stop a case; Vitest valid, invalid, wrong prefix, read routes, existing routes unchanged.
Carried to Stage 7 (from review round 1): the frontend audit normaliser must learn entityType "message" (today it shows AI events as task:m01); the resume endpoint must pass ApiAuditSink so ai.review.decided is written outside tests.

### Stage 6 status for Prateek (plain English)
1. The API now has a safe way for the AI to write its own audit events (only `ai.*` names allowed, so it can never fake a payout event), plus single-task and single-worker lookups. 16 new Vitest tests.
2. When a reply needs facts, the AI looks them up in the API (at most 4 lookups) and may only quote ids and facts that came back from a lookup; anything else goes to a person. If the API is down, it says the team will check instead of guessing.
3. The first review caught that the lookup cap would have crashed a real Anthropic call; fixed and tested. A free live run (`--live --with-api`) is queued in NEEDS_YOU.

## Stage 7 plan (base 1ddd54c)
Teaches: serving a graph. FastAPI endpoints around a run manager; each message is its own checkpointed case so it can pause; server-sent events stream progress; the TypeScript API proxies so the frontend talks to one backend; a recorded fixture keeps the demo alive on Vercel.
Files: agents/src/gigops_agents/service/{runs,app,__main__}.py, scripts/export_demo.py, tests/test_service.py; api/src/routes/ai-front-desk.ts, app.ts, config.ts, tests/ai-front-desk-proxy.test.ts; frontend/app/ai/front-desk/page.tsx, lib/ai-front-desk.ts, lib/ai-front-desk-demo.json, components/app-shell.tsx, lib/{types,api-client}.ts, app/page.tsx, scripts/smoke-test-routes.mjs; docs/agents/DEMO.md.
Stage 6 carry-overs done: the audit page understands entityType "message" and ai.* events; the resume endpoint writes ai.review.decided through the API audit sink (tested).
Tests: health; SSE streams every case then run_done with the right summary; inbox order; review queue and resume (400, 200, 409) with the decided event; custom messages and validation; unknown run or case; one failing message; live cap stops a run and says so; restart keeps runs and cases; demo fixture up to date. Proxy: pass-through, 404, resume codes, unsafe ids, 502, SSE, 503 when down. Browser (Playwright): demo and live mode, run, validation error, edit and send, queue shrinks.
Known limit (review round 1, finding 9): run progress events stay in memory and /review-queue scans every saved run. Fine for a demo; add paging or an index before real volume (the API proxy's 15 s timeout would eventually cut off a slow /review-queue).

### Stage 7 status for Prateek (plain English)
1. There is now a web page, AI Front Desk, in the app's sidebar. Press one button and watch the agent work through the inbox live; payout and QA cases wait in a review queue where you approve, edit or reject them.
2. On Vercel (no Python running) the page plays a recorded run instead, so the portfolio link always works. `docs/agents/DEMO.md` is a 3-minute script for interviews.
3. The first review found three real problems (a failed message showing as "queued", no total spending cap for the live service, and the review queue vanishing on reload). All fixed and tested; second review passed.
