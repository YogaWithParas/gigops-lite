# Needs you

## Blocking now
None. Stage 0 and every offline test can run without credits. Live model runs wait for "Credits and keys" below.

## Credits and keys (needed before the first live run)
Status: NOT DONE

### Three different things people call "credits"
1. **Your Claude subscription (Pro or Max).** This pays for Claude Code, which is the builder, reviewer and tutor that write and check the code on your laptop. It does NOT pay for model calls that the GigOps agents make when they run. Long builder runs use your subscription's usage limits, so check them in Claude Code with `/usage` before a long run.
2. **API credits.** These pay for the model calls the GigOps agents service makes (triage, review, intake). They are bought separately from any subscription ([why](https://support.claude.com/en/articles/9876003-i-subscribe-to-a-paid-claude-ai-plan-why-do-i-have-to-pay-separately-for-api-usage-on-console)).
   - Anthropic: Claude Console at https://platform.claude.com, under Billing (prepaid credits).
   - OpenAI: https://platform.openai.com, under Billing.
3. **LangSmith.** Tracing and eval dashboards. It has a free Developer plan; check the current trace limits at https://www.langchain.com/pricing.

### Rough cost, so you can decide how much to load
These are estimates, not quotes. One triage call is about 1,000 input tokens and 300 output tokens. Anthropic list prices (per million tokens, input / output) as of December 2026:

| Model | Price per 1M tokens | One call | One 30-message eval with judge (~60 calls) | Whole 4-project path (~3,000 calls) |
|---|---|---|---|---|
| Claude Haiku 5.5 (`claude-haiku-5-5`) | $0.10 / $0.50 | ~$0.0003 | ~$0.02 | ~$1 |
| Claude Sonnet 5.5 (`claude-sonnet-5-5`) | $2 / $10 | ~$0.005 | ~$0.30 | ~$15 |
| Claude Opus 5.5 (`claude-opus-5-5`) | $4 / $20 | ~$0.01 | ~$0.60 | ~$30 |

OpenAI prices are on https://openai.com/api/pricing. Because the model is a setting in `agents/.env`, you can start cheap and compare models later with the evals. That comparison is itself a good portfolio story.

### Steps
1. Choose the provider: Anthropic or OpenAI (you picked "OpenAI or Anthropic API" on 2026-12-05; which one is still open).
2. Log in to that provider's console (links above) and check your credit balance on the Billing page.
3. If the balance is zero, add a small amount. $10 covers the whole path on Haiku or Sonnet by the estimates above.
4. On the same Billing or Limits page, set a monthly spend limit (for example $20) so a bug can never run up a bill.
5. Create an API key named `gigops-agents-local`. LangChain reads the key from an environment variable, so this project uses a key rather than a browser sign-in.
6. In `agents/`, copy `.env.example` to `.env` and paste the key there (`ANTHROPIC_API_KEY=` or `OPENAI_API_KEY=`). Set `GIGOPS_LLM_PROVIDER` and `GIGOPS_LLM_MODEL` to your choice. Never paste a key into a chat or a committed file.
7. Optional but recommended: sign up for LangSmith (free), create an API key, and add `LANGSMITH_API_KEY=` and `LANGSMITH_TRACING=true` to `agents/.env`.
8. Write your choices below under "Your answers", then change Status above to DONE.

Warning: if Claude Code ever says its own `/login` is expiring or has ended, run `/login` again before continuing. Otherwise it can fall back to a Console sign-in and bill the builder's work to your API credits.

How I will verify: the stage 0 `hello` script runs with `--live`, prints the model name and token usage, and no key appears in any committed file or log.

### Your answers
- Provider:
- Model:
- Monthly spend limit set in the console:
- Live-call cap per session (default 200):
- LangSmith set up (yes or no):

## Live runs pending
(The builder lists live runs here when credits are not ready yet. Run them in this order once "Credits and keys" is DONE.)

| Stage | Command (from agents/) | Expected calls | Why |
|---|---|---|---|
| 0 | `uv run python -m gigops_agents.scripts.hello --live --max-calls 1` | 1 | Proves the key, model name and token reporting work |
| 1-2 | `uv run python -m gigops_agents.scripts.triage_samples --live --max-calls 20` | up to 16 (10 triage + about 6 drafts) | First real triage and routing of the 10 sample messages; compare with the offline fixture table |
| 3 | `uv run python -m gigops_agents.evals.front_desk --live`, then `--live --resume <record>` until it finishes, then `--judge <record>` | about 70 in total, in passes of at most 50 (32 triage, about 18 drafts, about 18 judge) | First real eval score: accuracy, confusion table and reply quality. Each pass stops at the per-run cap and saves after every answer. Writes `docs/agents/evals/front-desk-latest.md`; commit it and the record in `agents/evals/recorded/` |

| 6 | Terminal 1: `cd api && npm run dev`. Terminal 2 (agents/): `uv run python -m gigops_agents.scripts.triage_samples --live --with-api --max-calls 30` | up to about 24 (10 triage, drafts, plus a few tool rounds) | First real tool use: replies look up tasks and workers in the API, and `ai.*` events appear in `GET /audit` |

## Review when you can (work continued with a default)
- Working branch: the harness was pushed as `claude/project-thread-n2c1um`. On your laptop, start a worktree on a nicer branch name (see the start steps in the project thread); the builder pushes that branch.
- Stop gate: `.claude/hooks/stop-gate.cjs` blocks stopping while ANY `.claude/*-run.on` marker exists, so the same hook works for this workflow (`agents-run.on`) and the bridge (`bridge-run.on`). feature/sf-bridge has an older bridge-only version of the same file; if both branches are ever merged, keep this one.
- The real TASK-2001 title contains the word "refund". Replies that quote a record are not flagged for that, but if the first live run with `--with-api` escalates more than you expect, check the draft warnings first.
- The front desk categories (payout, qa_dispute, task_ops, general) and the 0.6 confidence threshold are starting guesses (0.6 came from the Azure Foundry exercise). The stage 3 evals will show whether to change them.
- Azure OpenAI as a provider is deferred. Today `GIGOPS_LLM_PROVIDER` accepts `anthropic` or `openai`. Adding Azure later means one new provider value plus its endpoint and API-version settings in `config.py`; no graph code changes. Say if Azure matters for the jobs you're targeting.
- Stage 1 offline mode prints hand-written example outputs from `agents/data/triage_fixture_outputs.json`, clearly labelled as not model output, so the script is useful before credits exist. The ten sample messages in `agents/data/inbox_samples.json` are invented examples.
- Evals use the same model as the judge unless you set `GIGOPS_JUDGE_MODEL` (same provider) in `agents/.env`. A model grading its own drafts may score them generously; the results file says so when that happens.
- Python version: 3.12 or 3.13 (some libraries may not support 3.14 yet).

## Done
