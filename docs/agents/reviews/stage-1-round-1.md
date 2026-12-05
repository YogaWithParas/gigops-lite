# Stage 1, review round 1 (base 5b26faf)

VERDICT: PASS

CRITERIA:
- Tests cover each category with fake output: met (`test_each_category_passes_through`, fixed-output RunnableLambda stubs).
- Output that breaks the schema is caught and the message is marked for clarification instead of crashing: met (triage.py `coerce_triage` re-validates; node catches ValidationError, OutputParserException, ValueError and sets `triage=None` + `triage_error`; `test_broken_output_is_caught_not_crashing` covers 7 cases; `test_other_errors_are_not_hidden`).
- Prompt states the edge rules: met (prompts.py; `test_prompt_states_the_edge_rules` also checks the prompt reaches the model).
- BUILD items: met (schema, one-node StateGraph, `with_structured_output(TriageResult)`, ten samples with all categories plus two vague, table script with tests).
- Live run: pending (NEEDS_YOU.md, `--max-calls 10`).

FINDINGS:
1. MINOR, state.py / triage.py:42. No explicit "needs clarification" marker; Stage 2 routing must infer from `triage is None`. Fix: explicit field and assert it.
2. MINOR, graph.py:24-26. The production `with_structured_output` path is never exercised with a fake chat model, so parser error types from the real wrapper are unproven. Fix: test with a fake tool-calling chat model.
3. MINOR, agents/README.md. Only `hello` documented. Fix: add `triage_samples`.
4. MINOR, scripts/triage_samples.py:47-49. LiveCallLimitError and network errors print a raw traceback mid-table. Fix: catch and exit non-zero with a clear message.

TESTS: uv sync ok; ruff check pass; ruff format pass (18 files); mypy pass (13 files); pytest 34 passed; offline script prints 10 rows; frontend typecheck pass; scan:legacy pass. api/ not run (no api/ changes).

## Builder response
All four MINOR items are handled in the Stage 2 commit: an explicit `route` field (clarify when triage is invalid), tests that run `with_structured_output` on a fake tool-calling chat model, README commands, and a clean exit on cap or network errors.
