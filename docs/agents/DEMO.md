# AI front desk: 3-minute demo script

What you are showing: a LangGraph agent that reads a gig-platform support inbox, sorts each
message, drafts safe replies with facts looked up in the GigOps API, and sends money
questions and risky drafts to a person, who approves, edits or rejects them.

![AI front desk page](images/front-desk-demo.png)

## Before you start (once)

```bash
cd api && npm install && cd ../agents && uv sync && cd ../frontend && npm install
```

Three terminals (offline mode is free: hand-written example answers, no model calls):

```bash
# 1. The API (system of record)
cd api && AGENTS_URL=http://localhost:8000 npm run dev
# 2. The AI front desk service
cd agents && uv run python -m gigops_agents.service            # add --live for the real model
# 3. The web app
cd frontend && NEXT_PUBLIC_API_BASE_URL=http://localhost:4000 npm run dev
```

On Windows PowerShell set variables first, for example `$env:AGENTS_URL="http://localhost:8000"`.
No backend at all (as on Vercel)? The page replays a recorded run instead, so the demo still works.

## The script

**0:00 to 0:30, the problem.** Open `/ai/front-desk`. "A gig platform gets payout complaints,
QA disputes and how-to questions all day. I built a LangGraph agent that does the first pass,
but never touches money on its own."

**0:30 to 1:15, the run.** Press **Run the sample inbox**. Rows stream in live (server-sent
events from FastAPI, through the TypeScript API).
- Point at a `task_ops` row: "confident and safe, so it drafts a reply. Replies can look up the
  task in our API, and any id it mentions must come from a lookup, or a person checks it."
- Point at a low-confidence row: "not sure, so it asks a clarifying question instead of guessing."
- Point at a `payout` row: "money, so it pauses for a person, with no draft at all."

**1:15 to 2:15, the human in the loop.** In the review queue, open the payout case. Try
**Send edited reply** with no name: the API rejects it with a clear error. Add your name and a
reply, send it. The case moves to Approved. "The paused case was saved in a SQLite checkpointer,
so it would survive a restart. Resuming is exactly-once, even if two reviewers click at once."

**2:15 to 2:45, the audit trail.** Open `/audit`: `ai.triage.completed`, `ai.review.requested`
and `ai.review.decided` events. "The API is the system of record. Agents may only write `ai.*`
events; Zod rejects anything else, so an agent can never fake a payout event."

**2:45 to 3:00, how I know it works.** "There is a 32-message golden set with accuracy, a
confusion table and an LLM judge, plus 146 offline Python tests with fake models and 23 API tests. Every stage
was checked by a blind reviewer agent." Point to `docs/agents/PROGRESS.md`.

## Questions you may get

- *Why LangGraph instead of one prompt?* Each step is a node I can test, route, pause and
  resume. The router, the money rule and the fact check are plain code, not prompt hopes.
- *What stops runaway cost?* A per-run call cap enforced in code, a cap on tool calls per
  message, and offline fixtures for every test.
- *What happens when the API is down?* Lookups come back as "say the team will check",
  audit writes are recorded as failed, and the case still finishes.
