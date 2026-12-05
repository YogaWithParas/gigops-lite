# Stage 6 review, round 2 (base d340afa, head 50800e7)

VERDICT: PASS

CRITERIA:
- Python tests mock HTTP (including API down and a 404) and show graceful handling -> met. agents/tests/test_tools.py: test_client_turns_failures_into_clear_errors, test_timeout_is_short_and_counts_as_unavailable, test_tools_return_facts_or_safe_text, test_api_down_is_handled_and_the_model_is_told_not_to_guess, test_audit_failure_never_stops_a_case. All use httpx.MockTransport; no network.
- Vitest covers the new routes (valid, invalid, wrong prefix) -> met. api/tests/ai-routes.test.ts, 16/16 pass.
- API smoke test covers POST /audit -> met. api/scripts/smoke-test-api.mjs testAiAudit; ALL PASS against a local server.
- Replies in tests quote facts that came from tool results only -> met. test_reply_quotes_only_facts_from_tool_results, test_unconfirmed_id_in_reply_goes_to_a_person, and new test_tool_errors_do_not_confirm_ids.
- BUILD items (POST /audit with ai.* regex, read routes, httpx client with 5 s timeout, three tools, ToolNode loop with MAX_TOOL_CALLS=4, ai.triage.completed / ai.review.requested / ai.review.decided) -> met, unchanged from round 1 and still tested.

Round 1 findings:
1. MAJOR tool history sent to an unbound writer at the cap -> resolved. resolve_tools.py:77-86 `_text_only_prompt` keeps the system and user messages and passes tool results as plain text plus LIMIT_NOTE. test_tool_call_cap_stops_the_loop now asserts the capped prompt has no ToolMessage and no AIMessage with tool_calls, and that the lookup facts are present; it would fail on the old code.
2. MINOR audit errors dropped in batch -> resolved. batch.py ItemResult.audit_errors, copied from state; triage_samples prints a count; test_batch_results_keep_audit_errors.
3. MINOR frontend normaliser maps "message" to "task" -> carried to Stage 7 (PROGRESS.md:87). Acceptable: AI events only reach the API through `--live --with-api`, which has not run, and Stage 7 is the stage that touches the frontend. Stage 7 must not close without it.
4. MINOR no runnable entry point writes ai.review.decided -> carried to Stage 7 (PROGRESS.md:87). Acceptable: the Stage 7 resume endpoint is the real place a person decides; the graph path is tested with a checkpointer and through the HTTP client.
5. MINOR ToolNode "Error:" text confirming ids -> resolved. Only results that parse as JSON count (successful_results, resolve_tools.py:35-44); test_tool_errors_do_not_confirm_ids.
6. MINOR client never closed -> resolved (triage_samples.py finally block).
7. MINOR TASK-2001 title trips the money check -> resolved by check_tool_draft (text quoted from a record is ignored by the money check) plus a NEEDS_YOU note; test_quoted_record_text_is_not_a_money_promise. The test fixture title still differs from the real data, which is fine now.

FINDINGS:

1. MINOR - agents/src/gigops_agents/front_desk/resolve_tools.py:57-62 (with tools.py:44)
   Problem: every string in a JSON tool result counts as confirmation of the ids in it, including free-text audit summaries. The graph itself writes summaries such as "Review needed: mentions TASK-9999, which no tool result confirmed". If the same message is processed again against the same API (a second `--with-api` run, or a retry in Stage 7) and the model calls list_audit_for_entity on the message id (the tool docstring invites message ids), that summary "confirms" the made-up id. I checked offline: unsupported_ids("Your task TASK-9999 is fine.", ..., [audit json with that summary]) returns [] while with no results it returns ['TASK-9999']. The same applies to check_tool_draft (line 70): an ai.* summary containing a money phrase is treated as quoted record text.
   Why it matters: the guard fails open on exactly the ids it once flagged as invented. Low likelihood today; more likely once Stage 7 lets cases be re-run.
   Fix: collect ids only from structured id fields (id, taskId, jobId, entityId, assignedAgentId, ...) rather than every string, or skip events whose eventType starts with "ai." when building `known` and `quoted`. Add a test with an ai.review.requested summary naming an unconfirmed id.

2. MINOR - agents/src/gigops_agents/front_desk/resolve_tools.py:66-74
   Problem: check_tool_draft strips every record string of 8+ characters from the draft before the money check, using plain substring replacement. Any record field whose value is itself a payment statement (any audit summary, any future task description) is exempt when repeated verbatim.
   Why it matters: small today (only one synthetic value contains a money word), but the exemption widens as records gain free text.
   Fix: limit the exemption to named fields such as task `title`, or keep the warning but word it as "quotes a record that mentions refund" so a reviewer still sees it.

TESTS:
- agents: uv sync ok; ruff check: All checks passed; ruff format --check: 36 files already formatted; mypy src: no issues in 23 source files; pytest: 135 passed. No network, no key, no --live.
- api: npm run typecheck pass; npm test (Vitest) 16/16 passed; npm run build pass (dist deleted); smoke test against a local server on port 4527: ALL PASS (9 checks incl. POST /audit and GET /tasks/:id); server stopped.
- frontend (docs changed): typecheck pass; scan:legacy PASS; route smoke test against next dev on port 3527: PASS; dev server stopped; working tree clean (next-env.d.ts unchanged). verify not run (Google Fonts baseline issue in this sandbox).
- Offline scratch check (outside the repo, removed) of unsupported_ids/check_tool_draft for finding 1.
- No live model calls; no secrets or .env in the diff.
