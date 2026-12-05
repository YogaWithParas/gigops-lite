# Stage 6 review, round 1 (base d340afa, head 4383bbf)

VERDICT: CHANGES REQUIRED

CRITERIA:
- Python tests mock HTTP (including API down and a 404) and show graceful handling -> met. agents/tests/test_tools.py: test_client_turns_failures_into_clear_errors (connect error, 503, 404, 400, non-JSON, no data field), test_timeout_is_short_and_counts_as_unavailable, test_tools_return_facts_or_safe_text (404 and down become safe text), test_api_down_is_handled_and_the_model_is_told_not_to_guess, test_unconfirmed_id_in_reply_goes_to_a_person, test_audit_failure_never_stops_a_case. All mocks use httpx.MockTransport; no network.
- Vitest covers the new routes (valid, invalid, wrong prefix) -> met. api/tests/ai-routes.test.ts: valid POST /audit (201, shows in GET /audit), 5 invalid payloads (400 VALIDATION_ERROR), 6 wrong/edge prefixes (400 and no event added), GET /tasks/:id, GET /agents/:id, GET /audit/entities/:entityId, existing list routes unchanged. 16/16 pass.
- API smoke test covers POST /audit -> met. api/scripts/smoke-test-api.mjs:83-110 (testAiAudit: 201, 400 for payout.queued, found by entity). Ran against a local server: ALL PASS.
- Replies in tests quote facts that came from tool results only -> met. test_reply_quotes_only_facts_from_tool_results (each quoted fact is in a tool result and not in the message), plus the unsupported_ids guard in resolve_tools.py:34-40 and its tests.
- BUILD items: POST /audit Zod-validated with ai.* regex (api/src/routes/audit.ts:9-21); read endpoints added without changing existing routes; httpx client with 5 s timeout (gigops_api.py:16); get_task/get_worker/list_audit_for_entity tools (front_desk/tools.py); ToolNode loop with cap MAX_TOOL_CALLS=4 (resolve_tools.py); ai.triage.completed / ai.review.requested / ai.review.decided written by the graph when given a sink (test_audit_events_for_a_reviewed_case, test_audit_through_the_api_client). Graph pictures regenerated and covered by the staleness test (tests/test_routing.py:138 iterates PICTURES).

Graph correctness checked: every path reaches END (diagram in docs/agents/graphs/front-desk-tools.md); the tool loop is bounded (each tools step adds >=1 to tool_calls_used, at the cap resolve always ends with text or escalation); request_review runs before the interrupt and record_decision after it, so events do not repeat on resume. I also ran (in a scratch script outside the repo) the tools graph with a SQLite checkpointer: it paused on a risky draft, a brand-new graph instance loaded the stored resolve_messages, resume approved once, and exactly three events were recorded in order.

FINDINGS:

1. MAJOR - agents/src/gigops_agents/front_desk/resolve_tools.py:65-66
   Problem: when the tool cap is reached, the reply is written by the plain `writer` (no tools bound) but the prompt still contains the AIMessage tool calls and ToolMessage results. With the default provider (agents/.env.example:5, anthropic), the request then carries tool_use and tool_result blocks with no `tools` definition. I confirmed offline that ChatAnthropic._get_request_payload for such a history has no `tools` key (messages: user, assistant[tool_use], user[tool_result, text]). The Anthropic API rejects such requests with a 400 ("Requests which include tool_use or tool_result blocks must define tools").
   Why it matters: the cap is the safety net the spec asks for, and it fails exactly when it is needed. In the first live run a model that wants a 5th lookup makes the message fail (marked `error` in the batch, or an exception in a single run) instead of getting a graceful reply. The fake models in the tests cannot catch this.
   Fix: do not send raw tool history to an unbound model. Either (a) at the cap, rebuild the prompt as text only: system prompt, user message, and one HumanMessage listing the tool results ("Facts from lookups: ...") plus LIMIT_NOTE; or (b) keep calling the tool-bound model and, if it still asks for tools, escalate with draft_error "tool call limit reached". Add a test that asserts the prompt given to the writer at the cap contains no AIMessage with tool_calls and no ToolMessage (or that the tool-bound model is used).

2. MINOR - agents/src/gigops_agents/front_desk/batch.py:102-112 (and scripts/triage_samples.py)
   Problem: ItemResult has no audit_errors, so in `triage_samples --live --with-api` every failed audit write is silently dropped.
   Why it matters: the person running the first live run cannot tell whether ai.* events reached the API.
   Fix: add `audit_errors: list[str]` to ItemResult, copy out.get("audit_errors"), and print a count in the script.

3. MINOR - frontend/lib/api-client.ts:107-121 (existing code affected by api/src/types.ts:36)
   Problem: the API now returns audit events with entityType "message"; the frontend normalizer maps unknown types to the fallback "task", so AI events appear as "task:m01" on the audit pages and in the entity filter.
   Why it matters: mislabelled entries in the existing UI once AI events exist in the API.
   Fix: in Stage 7 (when the frontend is touched) add a "message" entity type to the frontend AuditEvent type and normalizer; note it in PROGRESS meanwhile.

4. MINOR - agents/src/gigops_agents/scripts/review_cases.py:63, scripts/triage_samples.py:60
   Problem: no runnable entry point writes ai.review.decided today: review_cases (the only place a person decides) builds the graph without an audit sink, and triage_samples uses no checkpointer so it never pauses. The graph supports it and it is tested.
   Why it matters: the rule "a human decision is written to the audit log" is only met in tests until Stage 7.
   Fix: record in PROGRESS that the Stage 7 resume endpoint must pass ApiAuditSink to build_front_desk_graph, and test that.

5. MINOR - agents/src/gigops_agents/front_desk/resolve_tools.py:38
   Problem: unsupported_ids treats every tool result that does not start with the four known failure prefixes as confirmed. ToolNode's own error messages (bad arguments; they start with "Error:" and can echo the model-supplied arguments) therefore count as confirmation of any id they contain.
   Why it matters: a model-invented id could pass the "ids must come from a tool result" check.
   Fix: add "Error" to the excluded prefixes, or better, mark successes positively (for example only count ToolMessages with status "success" whose content parses as JSON).

6. MINOR - agents/src/gigops_agents/scripts/triage_samples.py:60
   Problem: the GigOpsApi client is never closed.
   Fix: close it in a finally block (or make GigOpsApi a context manager).

7. MINOR - api/src/data/synthetic.ts:39 vs agents/tests/test_tools.py:27 and front_desk/routing.py:36-40
   Problem: the real TASK-2001 title is "Label chat for refund request", while the test fixture uses "Label chat for login issue". In a live run, any reply that quotes that title trips the MONEY_PROMISE check ("refund") and goes to a person.
   Why it matters: safe (it fails closed) but will make the first live run escalate more than expected, and the tests do not reflect the real data.
   Fix: note it under "Review when you can"; optionally check money promises only in text that is not quoted from tool results.

TESTS:
- agents: uv sync ok; ruff check: All checks passed; ruff format --check: 36 files already formatted; mypy src: no issues in 23 files; pytest: 132 passed (test_tools.py: 20 passed). No network, no key.
- api: npm run typecheck pass; npm test (Vitest) 1 file, 16/16 passed; npm run build pass (dist deleted); smoke test against a local server on port 4517: ALL PASS (9 checks, including POST /audit and GET /tasks/:id); server stopped.
- Manual client check against that local server (no model): get_task, get_worker, post_audit, list_audit_for_entity worked; 404 and unsafe ids became safe "Not found" text.
- frontend (docs changed): typecheck pass; scan:legacy PASS; verify (build + typecheck) pass in this sandbox; route smoke test against next dev on port 3517: PASS. frontend/next-env.d.ts restored.
- No live model calls made; no --live used. No .env or secret in the diff.
