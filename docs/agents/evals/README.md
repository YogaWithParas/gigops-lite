# Eval results

Each eval writes its latest result here, with the model name, date and number of model calls.

| Eval | Golden set | Latest result |
|---|---|---|
| Front desk (stage 3) | `agents/evals/front_desk_golden.jsonl` (32 messages: 28 clear, 4 vague) | `front-desk-latest.md`, written by the first live run. None yet: waiting for API credits (see `docs/agents/NEEDS_YOU.md`, "Live runs pending"). |

Live runs also save every prediction to `agents/evals/recorded/`, so a run can be re-scored later without paying again:

```bash
cd agents
uv run python -m gigops_agents.evals.front_desk --live --max-calls 80          # real model
uv run python -m gigops_agents.evals.front_desk --recorded evals/recorded/<file>.json   # free
```
