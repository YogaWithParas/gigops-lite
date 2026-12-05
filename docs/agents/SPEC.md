# GigOps Agents: Spec

Goal: learn agentic workflows with LangGraph by building four AI workflows for GigOps, each one a real problem a gig-work and data-labelling platform has. Every stage teaches one LangGraph idea and leaves something visible for the portfolio.

Each stage lists BUILD and DONE WHEN. A stage is DONE only when every DONE WHEN item is met, tested, and passes blind review (see docs/agents/WORKFLOW.md).

Personal portfolio project. Never describe it as professional or employment experience.

## The four projects

| Project | Stages | What it does | Main LangGraph ideas |
|---|---|---|---|
| 1. AI front desk | 0-7 | Reads client and worker messages, labels them, drafts replies, sends money and dispute cases to a person | State, nodes, structured output, conditional edges, `Send` fan-out, `interrupt`, checkpointer, tools, evals |
| 2. AI QA reviewer | 8-11 | Checks a worker's labels against the client's guidelines, sends feedback, loops until it passes or a person decides | Cycles (loops), retry limits, reflection, parallel judges |
| 3. Job intake assistant | 12-15 | Chats with a client, writes a job spec, plans tasks and cost, waits for approval, creates the job | Multi-turn memory, plan-then-execute, subgraphs, safe writes |
| 4. Ops supervisor | 16-18 | One agent that hands any request to the right specialist from 1-3 | Multi-agent supervisor, handoffs with `Command`, long-term store, deployment |

## Where things live

- `agents/`: the new Python service (uv project). Package code in `agents/src/gigops_agents/`, tests in `agents/tests/`, sample data in `agents/data/`, eval sets in `agents/evals/`.
- `api/`: the existing Express + TypeScript API. It stays the system of record. The Python service reads and writes GigOps data ONLY through `api/` endpoints, never directly.
- `frontend/`: the existing Next.js app. New AI pages go under `frontend/app/ai/`.
- `docs/agents/`: spec, workflow, progress, needs-you, reviews, eval results, graph pictures and lessons.

## Rules for every stage

- Unit tests never call a real model. Use LangChain's fake chat models (for example `GenericFakeChatModel`) or a stub that returns fixed structured output. `uv run pytest` must pass offline with no API key.
- Real model calls ("live runs") happen only through a script with a `--live` flag and a `--max-calls` cap, and only once NEEDS_YOU.md says credits are ready. If they are not ready, record the live run under "Live runs pending" in NEEDS_YOU.md, mark the stage `DONE (live run pending)`, and continue.
- The model is never hard-coded. Read provider and model from `agents/.env` (`GIGOPS_LLM_PROVIDER`, `GIGOPS_LLM_MODEL`) and build it with `init_chat_model`, so switching between Anthropic, OpenAI and Azure needs no graph changes.
- LangSmith tracing turns on only when `LANGSMITH_API_KEY` is set. Nothing breaks without it.
- Every AI decision that matters (a triage result, a review request, a human decision, a job created) is written to the GigOps audit log as an event whose type starts with `ai.`.
- Naming: in `api/` the type `Agent` means a human gig worker. In new code, call AI parts "nodes" or "graphs", and call people "workers".
- Pin dependency versions in `agents/pyproject.toml` and commit `uv.lock`.

---

## Project 1: AI front desk

Stage 0: Python service setup
BUILD: `agents/` uv project (Python 3.12 or 3.13) with pinned `langgraph`, `langchain`, `langchain-anthropic`, `langchain-openai`, `pydantic`, `pytest`, `ruff`, `mypy`. A `config.py` that reads `agents/.env` (provider, model, LangSmith settings, `GIGOPS_API_URL`) and fails with a clear message when a live run lacks a key. `agents/.env.example` with placeholders only. A shared test fixture that provides a fake chat model. `agents/README.md` with setup steps for Windows (PowerShell) and macOS/Linux. A `hello` script that, with `--live`, makes one tiny model call and prints the token usage.
DONE WHEN: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy src` pass offline; a test proves config errors are clear when a key is missing; no secret or `.env` file is committed; the live `hello` run is recorded or listed as pending.

Stage 1: Triage node with structured output
BUILD: a Pydantic `TriageResult` (summary, category in {payout, qa_dispute, task_ops, general}, confidence 0-1, short reason). A `StateGraph` with one `triage` node that calls `model.with_structured_output(TriageResult)`. Ten sample messages in `agents/data/inbox_samples.json` covering every category plus two vague ones. A script that runs the graph over the samples and prints a table.
DONE WHEN: tests cover each category with fake output; output that breaks the schema (unknown category, confidence above 1, missing field) is caught and the message is marked for clarification instead of crashing; the prompt states the edge rules (for example, asking how to download a payout statement is general, not payout).

Stage 2: Routing
BUILD: conditional edges after `triage`. Confidence below `GIGOPS_CONFIDENCE_THRESHOLD` (default 0.6) goes to `clarify` (drafts one question asking for the missing detail). payout and qa_dispute go to `needs_human` (for now, marks the message escalated). task_ops and general go to `resolve` (drafts a reply under 5 sentences, no promises about money). A command writes the graph as mermaid to `docs/agents/graphs/front-desk.md`.
DONE WHEN: one test per route, plus a test exactly at the threshold; the mermaid file is regenerated by the command and a test fails if it is stale.

Stage 3: Evals
BUILD: a golden set of at least 30 labelled messages in `agents/evals/front_desk_golden.jsonl`, including tricky ones. An eval runner that reports category accuracy, a confusion table and the share sent to clarify, plus an LLM-as-judge score (1-5 against a written rubric) for drafted replies. It runs offline against recorded outputs for tests, and live with `--live --max-calls N`. Results go to `docs/agents/evals/front-desk-latest.md` with the model name, date and call count.
DONE WHEN: tests check the scoring maths on a tiny fixed set; the rubric is in the repo; a live result is recorded or listed as pending.

Stage 4: Whole inbox in parallel
BUILD: a batch graph that fans out one triage run per message with `Send`, merges results with a reducer, and limits concurrency with a setting. One failing message must not stop the batch.
DONE WHEN: tests prove N messages give N results in a stable order; a forced failure on one message leaves it marked `error` and the others complete; the concurrency limit is respected.

Stage 5: Human in the loop
BUILD: `needs_human` calls `interrupt()` with the case summary and draft. A SQLite checkpointer stores state in `agents/.data/` (git-ignored), keyed by `thread_id`. Resume with `Command(resume={...})` carrying decision (approve, edit, reject), optional edited reply and reviewer name.
DONE WHEN: tests show a run pausing, the state surviving a brand-new graph instance on the same database (a simulated restart), and resuming correctly for each decision; an invalid resume payload is rejected with a clear error; resuming twice does not run the step twice.

Stage 6: Tools and audit events
BUILD: in `api/`, add `POST /audit` (Zod-validated; `eventType` must start with `ai.`) and any read endpoint the tools need (for example `GET /tasks/:id`), without changing existing routes. Add Vitest to `api/` for these tests. In `agents/`, an HTTP client and tools (`get_task`, `get_worker`, `list_audit_for_entity`) that `resolve` can call through a `ToolNode` loop with a maximum number of tool calls. The graph writes `ai.triage.completed`, `ai.review.requested` and `ai.review.decided` events.
DONE WHEN: Python tests mock HTTP (including API down and a 404) and show graceful handling; Vitest covers the new routes (valid, invalid, wrong prefix); the API smoke test covers `POST /audit`; replies in tests quote facts that came from tool results only.

Stage 7: Serve it and show it
BUILD: a FastAPI app in `agents/` with: start a batch run, get a run, resume a paused case, and stream progress (server-sent events). `api/` gets thin proxy routes under `/ai/front-desk/` so the frontend talks only to `api/`. A Next.js page `frontend/app/ai/front-desk` showing the inbox, each message's route and draft, and a review queue with approve, edit and reject. When the backend is not running (as on Vercel), the page shows a recorded demo run from a committed fixture. `docs/agents/DEMO.md` with a 3-minute demo script.
DONE WHEN: FastAPI tests with its test client; proxy route tests; frontend typecheck, route smoke test (new page included) and `scan:legacy` pass; the demo fixture mode works with no backend; a PR from the working branch to main is opened for Project 1 (do not merge).

---

## Project 2: AI QA reviewer for labelled data

Stage 8: Submissions and the reviewer node
BUILD: a sample sentiment-labelling job: guidelines in `agents/data/guidelines/sentiment.md`, and label submissions (task id, items with text and label). A `review` node with structured output per item (ok or wrong, suggested label, reason) and an overall pass flag.
DONE WHEN: tests with fake output for all-correct, some-wrong and malformed output.

Stage 9: The correction loop
BUILD: a cycle: `review` fails, then `correct` (an AI stand-in for the worker that applies the feedback), then `review` again. It ends on pass, or after `max_rounds` (default 3) goes to a human QA lead through `interrupt()`. Each round is kept in state for the timeline.
DONE WHEN: tests prove the loop always ends (pass on round 2, fail every round then escalate), the round count is correct, and a `recursion_limit` is set.

Stage 10: Two judges
BUILD: two reviewers with different instructions (strict and lenient) run in parallel with `Send`. Agreement decides; disagreement goes to the human QA lead.
DONE WHEN: tests for agree-pass, agree-fail and disagree.

Stage 11: Measure and show
BUILD: a golden set of submissions with known wrong labels; eval reports how many wrong labels the reviewer catches and how many correct ones it wrongly flags. Audit events `ai.qa.*`. A page `frontend/app/ai/qa-review` with a submission's round-by-round timeline (demo fixture when no backend).
DONE WHEN: scoring tests; live eval recorded or pending; frontend checks pass; PR opened for Project 2 (do not merge).

---

## Project 3: Job intake assistant

Stage 12: Conversation and job spec
BUILD: a chat graph using message state and the checkpointer (one `thread_id` per client conversation). A Pydantic `JobSpec` (title, type cx or data-labeling, volume, languages, deadline, quality bar). The assistant asks one follow-up question at a time until every required field is filled.
DONE WHEN: scripted multi-turn tests reach a complete spec; the conversation survives a restart; the assistant never invents a field the client did not give.

Stage 13: Plan and estimate
BUILD: a `plan` subgraph that splits the job into task batches and estimates cost and time with a plain Python calculator tool (no model maths), using rates from a config file.
DONE WHEN: calculator unit tests; the subgraph is tested on its own and inside the parent graph.

Stage 14: Approve, then create
BUILD: the client approves or changes the plan through `interrupt()`. On approval, the graph creates the job and its tasks through `api/` (`POST /jobs` with an idempotency key derived from the thread id).
DONE WHEN: tests prove a repeated resume creates the job once; a rejected plan creates nothing; `ai.intake.*` audit events written.

Stage 15: Chat page and eval
BUILD: a page `frontend/app/ai/intake` with the chat and the live job spec beside it (demo fixture when no backend). An eval of 10 scripted client conversations scoring spec completeness and correctness.
DONE WHEN: frontend checks pass; eval recorded or pending; PR opened for Project 3 (do not merge).

---

## Project 4: Ops supervisor

Stage 16: Supervisor and handoffs
BUILD: a supervisor graph that reads any incoming request and hands it to the front desk, QA reviewer or intake graph as subgraphs, using `Command(goto=...)` handoffs.
DONE WHEN: routing tests for each specialist and for "none fits"; a mermaid picture of the whole system in `docs/agents/graphs/supervisor.md`.

Stage 17: Long-term memory
BUILD: a LangGraph store for per-client preferences (for example tone, language) that the specialists read across threads.
DONE WHEN: tests show a preference saved in one thread is used in another, and that one client never sees another client's preferences.

Stage 18: Package and present
BUILD: a Dockerfile for the agents service and a docker-compose file that starts `api/` and `agents/` together. A README section with the architecture diagram, setup steps and demo links. `docs/agents/PORTFOLIO.md` with honest bullets labelled as a personal project. Deploying anywhere that costs money waits for Prateek (NEEDS_YOU.md).
DONE WHEN: the compose setup is verified from a fresh clone; PR opened for Project 4 (do not merge).
