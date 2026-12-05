# GigOps Lite

**An operations console for gig-based customer support (CX) and data-labelling work, with AI agents built on top using LangGraph.**

Clients post jobs, jobs split into tasks, human gig workers complete them, QA reviewers approve or send them back, and payouts and an audit trail follow. GigOps Lite models that whole loop with three role views (Ops, Worker, Client), a typed REST API, and synthetic data. It is a personal portfolio project.

**Live demo:** https://gigops-lite.vercel.app (frontend with mock data)

![Task queue board with a selected task, its lifecycle stepper and scored worker recommendations](docs/images/queue.png)

> **A note on the word "agent".** In the app and the `api/` code, an "agent" is a **human gig worker** (the `/agents` page, `GET /agents`, the `Agent` type). This README calls them **workers**. "AI agents" always means the LangGraph workflows described below.

## The workflow it models

```mermaid
flowchart LR
  C[Client requests a job] --> T[Job split into tasks]
  T --> A[Task assigned to a worker<br/>by skill, quality and workload score]
  A --> W[Worker completes the task]
  W --> Q{QA review}
  Q -- approved --> P[Queued for payout, then paid]
  Q -- correction needed --> W
  Q -- escalated --> O[Ops lead decides]
  A & W & Q & P -.-> L[(Audit log)]
```

## What's built and what's planned

| Area | Built now | Planned |
|---|---|---|
| Frontend | Next.js App Router, React, TypeScript, Tailwind. Ops, Worker and Client views with a persona switcher. An AI Front Desk page (`/ai/front-desk`) with a live run view and a review queue. Deployed on Vercel. | Pages for AI projects 2 to 4 |
| Ops features | Dashboard with triage and KPIs, job and task lists, Kanban queue board, scored worker recommendations, task assignment, QA, payouts and audit pages, an integration status page | |
| Worker and Client features | Worker: My Tasks, My Payouts. Client: My Jobs, Request a Job | |
| Backend API | Standalone Express 5 + TypeScript service in `api/` with Zod validation, request IDs, pagination, structured errors, idempotent job creation and enforced task status transitions. `POST /audit` for `ai.*` events only, single task and worker lookups, and a proxy to the AI service under `/ai/front-desk/*` | Endpoints for AI projects 2 to 4 |
| Data | Synthetic, in memory, resets on restart | A persistent database |
| AI agents | Python LangGraph service in `agents/`: Project 1, the AI front desk, is complete offline (stages 0 to 7). Spec, build workflow and blind reviewer in `docs/agents/` and `.claude/` | First paid runs with a real model, then projects 2 to 4 |
| Auth | A mock persona switcher in the browser. It is not a security boundary. | Real login and role-based access |
| Deployment | Frontend on Vercel (the AI page plays a recorded run there) | The API and the agents service, which run locally only today |
| Checks | TypeScript typecheck, route smoke test, API smoke test, API unit tests (Vitest), agents tests (pytest, ruff, strict mypy, all offline with fake models), a scan for leftover terms from an older project | CI on GitHub |

## AI agents with LangGraph

The next phase adds AI workflows to GigOps, built in Python with [LangGraph](https://langchain-ai.github.io/langgraph/) as a separate `agents/` service. The Express API stays the system of record: the AI service reads and writes GigOps data only through it, and every AI decision that matters is written to the audit log as an `ai.*` event.

| Project | What it does | LangGraph ideas it practises |
|---|---|---|
| 1. AI front desk (**built**) | Reads client and worker messages, labels them, drafts replies with facts looked up in the API, and sends money and dispute cases to a person | Structured output, conditional routing, parallel fan-out with `Send`, human approval with `interrupt`, checkpointing, tools, evals |
| 2. AI QA reviewer | Checks a worker's labels against the client's guidelines and loops with feedback until the work passes or a person decides | Cycles with retry limits, reflection, two judges in parallel |
| 3. Job intake assistant | Chats with a client, writes a job spec, estimates tasks and cost, waits for approval, then creates the job | Multi-turn memory, plan then execute, subgraphs, idempotent writes |
| 4. Ops supervisor | Hands any request to the right specialist from projects 1 to 3 | Multi-agent supervisor, handoffs, long-term memory |

**Status:** Project 1 is built and passes every check offline. Its first runs against a real model are queued until API credits are set up. Projects 2 to 4 are next. Progress is tracked in [docs/agents/PROGRESS.md](docs/agents/PROGRESS.md) and the full stage plan is in [docs/agents/SPEC.md](docs/agents/SPEC.md).

### Project 1: the AI front desk

```mermaid
flowchart LR
  M[Inbox message] --> T[Triage: category + confidence<br/>structured output]
  T -->|unsure| C[Ask a clarifying question]
  T -->|payout or QA dispute| H[Pause for a person<br/>interrupt + SQLite checkpoint]
  T -->|safe question| R[Draft a reply]
  R <-->|up to 4 lookups| TL[Tools: task, worker,<br/>audit history via the API]
  R -->|rule break or unconfirmed id| H
  H -->|approve, edit or reject| D[Decision recorded]
  T & H & D -.-> A[(ai.* audit events)]
```

What it does, stage by stage:

- **Triage** fills in a typed form (category, confidence, summary) and every answer is validated, so a broken model answer is handled instead of crashing.
- **Routing** is plain code: low confidence asks a question, money and disputes always go to a person with no draft, and other questions get a short drafted reply that is checked again for length and money promises.
- **Whole inbox in parallel** with LangGraph's `Send` map-reduce, a concurrency limit, and one failed message never stopping the rest.
- **Human in the loop:** cases pause with `interrupt()`, are saved in a SQLite checkpointer so they survive a restart, and resume with approve, edit or reject. A resume runs exactly once, even if two reviewers click at the same moment.
- **Tools:** replies can look up tasks, workers and audit history in the Express API through a capped `ToolNode` loop. Any id a reply mentions must come from a lookup, or a person checks the reply. If the API is down, the reply says the team will check instead of guessing.
- **Evals:** a 32-message golden set with accuracy and a confusion table, plus an LLM judge that grades drafts against a written rubric. Paid eval runs are capped and resumable.
- **Serving it:** a FastAPI service streams progress with server-sent events, the Express API proxies it, and the `/ai/front-desk` page shows the inbox and a review queue. Without a backend (as on Vercel) the page replays a recorded run. A 3-minute walkthrough is in [docs/agents/DEMO.md](docs/agents/DEMO.md).

![AI front desk page: inbox with routes and drafts, and a review queue](docs/agents/images/front-desk-demo.png)

Ground rules from the spec: unit tests never call a real model (they use fake chat models and run offline), real model calls go through a capped `--live` script, and the provider and model come from config so the graphs don't change when the model does.

### How it gets built: a builder and a blind reviewer

The AI agents are built with Claude Code in a loop described in [docs/agents/WORKFLOW.md](docs/agents/WORKFLOW.md):

1. A **builder** session picks the next stage, writes a short plan, and builds it with tests.
2. A separate **blind reviewer** subagent checks the work against the spec. It sees only the stage number, the spec and the starting commit, never the builder's plan or reasoning, so it judges what was built rather than what was intended.
3. The builder fixes every blocking finding and a fresh reviewer checks again, for up to three rounds.
4. Each finished stage gets a short lesson in a fixed tutor format in [docs/agents/LEARNING_LOG.md](docs/agents/LEARNING_LOG.md), and every review report is kept in [docs/agents/reviews/](docs/agents/reviews/).
5. The builder keeps going on its own and stops only for things a person must do, such as API keys, billing, merging or deploying. Those go in [docs/agents/NEEDS_YOU.md](docs/agents/NEEDS_YOU.md).

A stop hook ([.claude/hooks/stop-gate.cjs](.claude/hooks/stop-gate.cjs)) keeps the builder from ending a run early.

## Quickstart

You need Node.js 20.9 or later. There is no root `package.json`, so run commands inside `frontend/` or `api/`.

**Frontend only, with mock data (about 30 seconds):**

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 and use the Ops, Worker and Client switcher at the top left.

**Frontend plus the real local API:**

```bash
# Terminal 1
cd api
npm install
npm run dev          # http://localhost:4000

# Terminal 2
cd frontend
NEXT_PUBLIC_API_BASE_URL=http://localhost:4000 npm run dev
```

On Windows PowerShell, set the variable with `$env:NEXT_PUBLIC_API_BASE_URL='http://localhost:4000'` before `npm run dev`. The `/integration-status` page shows which data source the frontend is using and whether each endpoint is reachable.

**Plus the AI front desk (free, offline example answers):** install [uv](https://docs.astral.sh/uv/), then in a third terminal:

```bash
cd agents
uv sync
uv run python -m gigops_agents.service      # http://localhost:8000, proxied by the API
```

Open http://localhost:3000/ai/front-desk and press **Run the sample inbox**. Live model runs need an API key and a call cap; see [agents/README.md](agents/README.md).

### Two data modes

- **Mock mode** (default, and what the Vercel demo uses): the frontend reads from Next.js route handlers in `frontend/app/api/*`.
- **API mode** (when `NEXT_PUBLIC_API_BASE_URL` is set): the frontend calls the Express service in `api/`. Task assignment and status changes go through the real endpoints, which validate input and reject invalid status transitions.

## Pages and endpoints

**Ops view:** `/` dashboard, `/jobs`, `/tasks`, `/queue` (Kanban board), `/agents` (workers), `/quality`, `/payouts`, `/audit`, `/ai/front-desk`, `/integration-status`
**Worker view:** `/worker` (My Tasks), `/worker/payouts`
**Client view:** `/client` (My Jobs), `/client/new` (Request a Job)

**Express API (`api/`, port 4000):**

| Method and path | Purpose |
|---|---|
| `GET /health` | Health check |
| `GET /jobs?page=1&limit=10` | Paginated jobs |
| `POST /jobs` | Create a job. Send an `Idempotency-Key` header: a replay returns the same job, and the same key with a different body returns a conflict. |
| `GET /tasks?page=1&limit=10` | Paginated tasks |
| `POST /tasks/:id/assign` | Assign a task to a worker |
| `POST /tasks/:id/status` | Move a task through its lifecycle. Invalid transitions are rejected. |
| `GET /tasks/:id` | One task |
| `GET /agents` | Workers with skills, quality scores and workload |
| `GET /agents/:id` | One worker |
| `GET /audit` | Audit events |
| `GET /audit/entities/:entityId` | Audit history for one task, job, worker or message |
| `POST /audit` | Record an AI event. Only `ai.*` event types are accepted. |
| `/ai/front-desk/*` | Proxy to the AI front desk service: start a run, stream its progress, review queue, resume a paused case. Returns 503 when the service is not running. |

Every response carries a request ID, and errors share one structured format. More detail is in [api/README.md](api/README.md) and [docs/api-contracts.md](docs/api-contracts.md).

## Checks

```bash
cd frontend
npm run typecheck
npm run verify           # production build + typecheck
npm run scan:legacy      # fails on leftover terms from an older project
npm run dev              # then, in a second terminal:
npm run test:routes      # smoke test for pages and mock API routes
```

```bash
cd api
npm run typecheck
npm test                 # Vitest: audit, lookups and the AI proxy
npm run dev              # then, in a second terminal:
npm run smoke:test       # checks the read endpoints, job idempotency and POST /audit
```

```bash
cd agents
uv run ruff check . && uv run mypy src && uv run pytest   # offline; never calls a model
```

## Design decisions

- **Workflow first.** Screens follow the job's journey (intake, assignment, review, payout, audit) rather than database tables, so each role sees the step it owns.
- **Mock first, same contract.** The frontend talks to one API client that can use mock routes or the real API, so the backend can grow without changing the UI.
- **Explainable assignment.** Worker recommendations show their score (skill overlap, quality, workload) instead of choosing a worker silently.
- **People stay in charge of risky steps.** QA can approve, send work back or escalate, and the AI front desk hands money and dispute cases to a person instead of acting on them.
- **Audit everything.** Assignments, reviews and payouts are events. The AI front desk logs its decisions the same way (`ai.triage.completed`, `ai.review.requested`, `ai.review.decided`), so a person can see why something happened.
- **Honest scope.** The app labels mock data and mock-only actions on screen, and this README separates built from planned.

Longer write-ups are in [docs/product-decisions.md](docs/product-decisions.md) and [docs/human-in-the-loop-workflow.md](docs/human-in-the-loop-workflow.md).

## What I'm learning

- How to design an operations workflow so that people and automation share the same lifecycle and audit trail.
- How to build an API contract (validation, idempotency, status transitions) before there is a database behind it.
- LangGraph: modelling AI work as graphs with state, routing, loops and human approval steps, and testing them offline with fake models.
- Working with AI coding agents in a disciplined way: specs first, small stages, tests, and an independent reviewer that never sees the builder's reasoning.

## Repository layout

```text
frontend/        Next.js app (deployed on Vercel), mock API routes, smoke and scan scripts
api/             Express + TypeScript API with synthetic in-memory data
agents/          Python LangGraph service: the AI front desk, its evals, tests and FastAPI app
docs/            Product decisions, data model, API contracts, earlier architecture notes
docs/agents/     LangGraph agents spec, build workflow, progress, lessons, reviews, demo script
docs/harness/    Rules for AI-assisted development in this repo (see also AGENTS.md)
.claude/         Claude Code subagents (blind reviewer, tutor) and the stop hook
```

The files in `docs/` on GCP, Pub/Sub, Auth0, SLOs and observability are earlier design notes for a possible production setup. They are not built.
