# GigOps agents (LangGraph)

A Python service that adds AI workflows to GigOps Lite, built with [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview). Personal portfolio project.

The TypeScript API in `../api` stays the system of record. This service reads and writes GigOps data only through that API.

The plan and stage list are in `../docs/agents/SPEC.md`. How the work is built and reviewed is in `../docs/agents/WORKFLOW.md`.

## Setup

You need Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/).

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
cd agents
uv sync
Copy-Item .env.example .env   # then edit .env
```

macOS or Linux:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
cd agents
uv sync
cp .env.example .env          # then edit .env
```

## Checks (no API key needed)

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

Tests never call a real model. They use fakes, so they are free and work offline.

## Live runs (cost money)

Copy `.env.example` to `.env` first: even the free dry run reads the model name from it.

Live runs make real model calls and need API credits and a key in `.env`. See `../docs/agents/NEEDS_YOU.md`, "Credits and keys". Every live script takes `--live` and a `--max-calls` cap.

```bash
uv run python -m gigops_agents.scripts.hello          # dry run, free
uv run python -m gigops_agents.scripts.hello --live   # one real call
```

## Front desk (Project 1)

```bash
# Run the 10 sample messages through the graph and print each route.
uv run python -m gigops_agents.scripts.triage_samples                          # offline, free
uv run python -m gigops_agents.scripts.triage_samples --live --max-calls 20    # real model
# Messages run in parallel (GIGOPS_BATCH_CONCURRENCY, default 4; override with --concurrency N).
# The run ends with a combined report; it exits 4 if any message failed.

# Stage 7: the web service (FastAPI + server-sent events). The api/ proxies to it under
# /ai/front-desk/ and the web page at /ai/front-desk uses it. See ../docs/agents/DEMO.md.
uv run python -m gigops_agents.service                 # offline, free, port 8000
uv run python -m gigops_agents.service --live --max-calls 40   # real model, 40 calls max
uv run python -m gigops_agents.scripts.export_demo     # re-record the page's demo run

# Stage 6: replies can look up tasks and workers in the GigOps API and write ai.* audit
# events (start the API first: cd ../api && npm run dev).
uv run python -m gigops_agents.scripts.triage_samples --live --with-api --max-calls 30

# Stage 5: money questions and risky drafts pause for a person (saved in .data/, git-ignored).
uv run python -m gigops_agents.scripts.review_cases start     # offline sample inbox
uv run python -m gigops_agents.scripts.review_cases list      # what is waiting, with drafts
uv run python -m gigops_agents.scripts.review_cases decide demo:m01 --decision edit \
    --reviewer Prateek --reply "We are checking your payout today."

# Score the front desk against 32 labelled messages (see ../docs/agents/evals/README.md).
uv run python -m gigops_agents.evals.front_desk --recorded <record>          # free re-score
uv run python -m gigops_agents.evals.front_desk --live                       # costs

# Regenerate the graph picture in docs/agents/graphs/ after changing the graph.
uv run python -m gigops_agents.scripts.export_graphs
```
