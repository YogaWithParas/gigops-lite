# Progress
Status: IN PROGRESS
(Allowed values: IN PROGRESS | SETUP COMPLETE | BLOCKED: waiting on human | ALL STAGES DONE)
Current stage: 0 (Python service setup), in review

| Stage | Status | Base SHA | Review rounds | Summary |
|---|---|---|---|---|
| Harness | DONE | (this commit) | 1 | Spec, workflow, progress, needs-you, learning log, blind reviewer and tutor agents, stop gate hook, settings and ignore rules. |

## Live model usage
| Date | Stage | Command | Calls | Tokens reported | Notes |
|---|---|---|---|---|---|

## Stage 0 plan (base e080db9)
Teaches: how a LangGraph project is set up, how models are configured without hard-coding them, and why tests use fake models.
Files: agents/pyproject.toml, uv.lock, .env.example, README.md, src/gigops_agents/{config,live}.py, scripts/hello.py, tests/{conftest,test_config,test_hello}.py.
Tests: missing key and missing model give clear errors; tracing needs flag and key; live-call budget stops at the cap; hello dry run makes no call; hello live path tested with a fake model; agents/.env is git-ignored.
