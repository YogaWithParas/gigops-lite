# Progress
Status: IN PROGRESS
(Allowed values: IN PROGRESS | SETUP COMPLETE | BLOCKED: waiting on human | ALL STAGES DONE)
Current stage: 1 (triage node), in review

| Stage | Status | Base SHA | Review rounds | Summary |
|---|---|---|---|---|
| Harness | DONE | 5c78bf3 | n/a (setup only) | Spec, workflow, progress, needs-you, learning log, blind reviewer and tutor agents, stop gate hook, settings and ignore rules (commit e080db9). |
| 0 (Python service setup) | DONE (live run pending) | e080db9 | 2 (round 1: CHANGES REQUIRED, 1 MAJOR + 4 MINOR; round 2: PASS, 3 MINOR fixed after) | uv project with pinned versions and lock file; settings from agents/.env with clear errors; live-call budget; dry-run-by-default hello script; 16 offline tests that strip every key. Round 1 caught that the pending live run was not logged and that the call cap setting was never enforced. |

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
