# Stage 0, review round 1 (base e080db9)

VERDICT: CHANGES REQUIRED

CRITERIA:
- `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy src` pass offline -> met. Ran all four in /tmp/g/agents: 13 passed, ruff check passed, 9 files already formatted, mypy no issues in 5 source files. Autouse fixture `no_live_credentials` in agents/tests/conftest.py:21 strips every key; `fake_chat_model` fixture at conftest.py:30.
- A test proves config errors are clear when a key is missing -> met. Evidence: tests/test_config.py `test_live_call_without_key_names_the_missing_variable` (parametrized anthropic/openai, asserts the variable name and the NEEDS_YOU.md pointer), `test_missing_model_gives_clear_message`, and tests/test_hello.py `test_live_without_key_exits_with_clear_message`.
- No secret or `.env` file is committed -> met. `git ls-files` shows only `.env.example` and `agents/.env.example`, both placeholders only; .gitignore covers `.env` and `.env.*`; tests/test_hello.py `test_env_file_is_git_ignored` verifies via `git check-ignore`.
- The live `hello` run is recorded or listed as pending -> NOT MET. NEEDS_YOU.md "Credits and keys" is Status: NOT DONE, so the run must be listed as pending, but docs/agents/NEEDS_YOU.md:48-49 "Live runs pending" still holds only the placeholder line. The diff e080db9..HEAD touches no file under docs/. PROGRESS.md was also not updated (no Stage 0 row, no base SHA, no plan).
- BUILD items: pinned deps (agents/pyproject.toml pins langgraph, langchain, langchain-anthropic, langchain-openai, pydantic, pytest, ruff, mypy; `uv lock --check` passes) met; config.py reads provider/model/LangSmith/GIGOPS_API_URL met; .env.example met; shared fake-model fixture met; README PowerShell + macOS/Linux steps met; hello script with --live met (but see findings 2-3).

FINDINGS:
1. MAJOR, docs/agents/NEEDS_YOU.md:48-49 (and docs/agents/PROGRESS.md). Credits are not ready, but the live `hello` run is not listed under "Live runs pending", and PROGRESS.md does not record Stage 0. Why it matters: the DONE WHEN item is unmet, and the workflow depends on this list so the next session with credits runs pending live calls first; without it the live verification is silently lost. Fix: add an entry under "Live runs pending" (command `cd agents && uv run python -m gigops_agents.scripts.hello --live --max-calls 1`, expected calls 1, reason: credits not ready, Stage 0 verification) and add the Stage 0 row, base SHA e080db9 and plan to PROGRESS.md.
2. MINOR, agents/src/gigops_agents/scripts/hello.py:19,39. `--max-calls` is not validated (`--live --max-calls 0` builds the real model, then crashes with a raw ValueError traceback from LiveCallBudget) and is never checked against `settings.max_live_calls` (GIGOPS_MAX_LIVE_CALLS, config.py:110, read by nothing). Why it matters: the documented cap has no effect. Fix: validate 1 <= max_calls <= settings.max_live_calls before build_chat_model and exit 2 with a clear message; add a test.
3. MINOR, agents/tests/test_hello.py. No test covers the `--live` success path (build model, take from budget, invoke, print model name and token usage). Why it matters: a mistake there (for example `reply.text` or usage printing at hello.py:44) would only surface on the first paid run. Fix: monkeypatch `hello.build_chat_model` to return a GenericFakeChatModel whose AIMessage carries usage_metadata, set a dummy key, assert output and exactly one budget take.
4. MINOR, agents/src/gigops_agents/config.py:91. Only "anthropic" and "openai" are accepted, while the SPEC rule says switching between Anthropic, OpenAI and Azure needs no graph changes. Azure is reachable via `model_provider="azure_openai"` but also needs endpoint and API-version settings. Fix: add azure_openai with its variables and a test, or note the deferral under "Review when you can".
5. MINOR, agents/src/gigops_agents/config.py:133. `build_chat_model` mutates global `os.environ["LANGSMITH_TRACING"]` and ignores legacy `LANGCHAIN_TRACING_V2`, which could still turn tracing on with no key. Fix: also clear LANGCHAIN_TRACING_V2, or document the side effect.

TESTS:
- `cd agents && uv sync`: ok (62 packages)
- `uv lock --check`: pass
- `uv run ruff check .`: pass
- `uv run ruff format --check .`: pass (9 files)
- `uv run mypy src`: pass (5 source files)
- `uv run pytest`: 13 passed, 0 failed, 0 skipped
- `uv run python -m gigops_agents.scripts.hello` (dry run): exits with clear "GIGOPS_LLM_MODEL is not set" message (no agents/.env present)
- api/ and frontend/ checks: not run (diff touches no api/, frontend/, docs/ or README.md)
- Nothing run with --live; no files modified.

## Builder response
All five fixed: live hello run listed under "Live runs pending" and Stage 0 recorded in PROGRESS.md (1); `--max-calls` validated against 1..GIGOPS_MAX_LIVE_CALLS before any model is built, with a test (2); `--live` success path tested with a fake model carrying usage metadata (3); Azure deferred and logged under "Review when you can" (4); legacy `LANGCHAIN_TRACING_V2` also cleared and the side effect documented (5).
