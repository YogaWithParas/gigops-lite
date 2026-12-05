# Learning log: GigOps agents

One lesson per finished stage, written by the agents-tutor subagent. Newest at the bottom.

## Stage 0: Setting up the Python agents service

1. **The story.** Before a new warehouse opens, someone sets the rules: which supplier we buy from, who can sign for deliveries, and a spending cap on the company card. Stage 0 does the same for the AI side of GigOps. Nothing smart happens yet, but every later stage depends on these rules being in place. The most important rule: practice runs are free, and real purchases need a card and a cap.

2. **The LangGraph idea.** None yet; this is the ground floor. In the Azure Foundry exercise, the portal handled this for you (the project, the model deployment, the `.env` variables). Here you own it in code, which is what employers expect.

3. **New terms.**
   - *uv*: a fast tool that creates a Python environment and installs exact package versions.
   - *Lock file (`uv.lock`)*: a list of the exact versions installed, so every machine gets the same setup.
   - *Environment variable*: a named setting outside the code, such as `GIGOPS_LLM_MODEL`.
   - *`.env` file*: a local, git-ignored file that holds those settings and secret keys.
   - *`init_chat_model`*: a LangChain function that builds a chat model from a provider name and a model name, so switching providers is a setting, not a code change.
   - *Fake model*: a stand-in that returns canned replies, so tests are free and repeatable.
   - *Live run*: a run that calls a real, paid model.

4. **How it works.**

```mermaid
flowchart LR
    env[agents/.env] --> settings[read_settings]
    settings -->|no --live| dry[Dry run: print what would be called]
    settings -->|--live| check{Key present and calls within cap?}
    check -->|no| stop[Clear error, exit 2]
    check -->|yes| model[init_chat_model] --> call[One real call] --> usage[Print token usage]
```

`read_settings` reads the settings and never needs a key. Only `build_chat_model` needs one, and it refuses with a message pointing at NEEDS_YOU.md. `LiveCallBudget` counts calls and stops at the cap. Every test removes all keys first, so a test can never spend money by accident.

5. **Where it lives.** Start with `agents/src/gigops_agents/config.py`, then `agents/src/gigops_agents/scripts/hello.py`, then `agents/tests/test_config.py`.

6. **Interview soundbite.** "In my GigOps portfolio project, I set up the LangGraph service so the model provider is configuration, not code, and every test runs against a fake model. Real calls go through a capped budget and fail fast with a clear message if the key is missing."

7. **Try it yourself.** Copy `.env.example` to `.env`, run the dry run, then set `GIGOPS_MAX_LIVE_CALLS=1` and try `--live --max-calls 3`. Read the error and find the line in `hello.py` that produced it.

8. **Check yourself.**
   1. Why do the tests strip API keys from the environment?
   2. What happens if you run `hello --live` with no key?
   3. Where would you change the model from Haiku to Sonnet?

<details><summary>Answers</summary>

1. So no test can make a paid call, even by mistake.
2. It stops before any call and says `ANTHROPIC_API_KEY is not set`, pointing to NEEDS_YOU.md.
3. `GIGOPS_LLM_MODEL` in `agents/.env`. No code change.

</details>

## Stage 1: The triage node and structured output

1. **The story.** A good receptionist doesn't write an essay about each letter. They fill in the same routing slip every time: what it's about, which department, and how sure they are. If someone hands back a slip with a department that doesn't exist, the supervisor sends it back. Stage 1 gives the AI that slip and checks every one.

2. **The LangGraph idea.** A *graph* with one *node*. In Foundry you dropped an "Invoke agent" box on the canvas and set a JSON schema in its parameters. Here, the box is a Python function (`triage`), the canvas is a `StateGraph`, and the JSON schema is a Pydantic class (`TriageResult`) passed to `with_structured_output`.

3. **New terms.**
   - *State*: the shared dictionary that flows through the graph (here: the message, the triage result, any error).
   - *Node*: a function that reads the state and returns only the fields it changes.
   - *Edge*: an arrow saying which node runs next. `START` and `END` are built-in.
   - *Structured output*: asking the model to answer only by filling in a schema, instead of free text.
   - *Pydantic model*: a Python class that checks data (types, allowed values, ranges) and rejects anything else.
   - *Stub*: a tiny fake used in tests that returns a fixed answer.

4. **How it works.**

```mermaid
flowchart LR
    START --> triage[triage node]
    triage -->|valid form| ok[triage = TriageResult]
    triage -->|broken form| bad[triage = None, triage_error set]
    ok --> END
    bad --> END
```

The node builds two messages (the rules, then the customer's text), calls the model, and runs the answer through `coerce_triage`. Even a `TriageResult` object is checked again, because a buggy wrapper could skip validation. Network errors are not swallowed: hiding them would make outages look like vague messages.

5. **Where it lives.** Read `agents/src/gigops_agents/front_desk/schemas.py` first, then `triage.py`, `graph.py` and `tests/test_triage.py`.

6. **Interview soundbite.** "In my GigOps project, the triage step uses structured output with a strict Pydantic schema, and I re-validate every answer. A malformed answer is flagged for clarification rather than trusted, and I test seven different ways the model can break the schema."

7. **Try it yourself.** Add a fifth category, `account`, to `Category` in `schemas.py`. Run `uv run pytest` and read which tests fail and why. Then undo it.

8. **Check yourself.**
   1. Why does the node return only `triage` and `triage_error`, not the whole state?
   2. Why are network errors allowed to raise while schema errors are caught?
   3. What does `extra="forbid"` protect against?

<details><summary>Answers</summary>

1. LangGraph merges each node's returned fields into the shared state, so a node only reports what it changed.
2. A schema error is about this one answer and can be handled by asking for clarification; a network error means the system is unhealthy and must be visible.
3. The model adding fields that are not on the form.

</details>

## Stage 2: Routing with conditional edges

1. **The story.** After the receptionist fills in the routing slip, the mailroom rule decides where the letter goes: unclear letters get a "please tell us more" card, anything about money goes straight to the finance supervisor's tray, and simple questions get a standard reply drafted. The rule is written on the wall, not left to mood.

2. **The LangGraph idea.** *Conditional edges.* In Foundry this was two nested If/Else boxes (`confidence > 0.6`, then `category = "Billing"`). In LangGraph it is one small Python function, `choose_route`, that looks at the state and returns the name of the next node.

3. **New terms.**
   - *Conditional edge*: an arrow whose destination is chosen at run time by a function.
   - *Router function*: the function that makes that choice. Here it is pure: same input, same answer, no model call.
   - *Path map*: the list of allowed destinations, so the graph knows every possible arrow in advance.
   - *Mermaid*: a text format for diagrams; LangGraph can draw your graph in it.
   - *Guardrail check*: code that double-checks a model's output against rules the prompt already stated.

4. **How it works.**

```mermaid
flowchart TD
    START --> triage
    triage -->|invalid or confidence below 0.6| clarify[clarify: draft one question]
    triage -->|payout or qa_dispute| human[needs_human: escalate, no draft]
    triage -->|task_ops or general| resolve[resolve: draft reply, then check it]
    clarify --> END
    human --> END
    resolve --> END
```

The threshold check uses "below", so exactly 0.6 is trusted. If the writer returns nothing, the message goes to a person instead of crashing the batch. `check_draft` flags drafts over four sentences or with words like "refund".

5. **Where it lives.** Read `agents/src/gigops_agents/front_desk/routing.py` first, then `graph.py`, then `docs/agents/graphs/front-desk.md` for the generated picture.

6. **Interview soundbite.** "I route with a pure function on conditional edges, so the routing rule is unit-tested without any model call. Money and disputes never get an AI draft, and drafts that do get written are checked in code for length and money promises."

7. **Try it yourself.** Run `uv run python -m gigops_agents.scripts.triage_samples`, then set `GIGOPS_CONFIDENCE_THRESHOLD=0.9` in `agents/.env` and run it again. Which messages change route, and why?

8. **Check yourself.**
   1. Why is `choose_route` kept free of model calls?
   2. What happens at exactly 0.6 confidence?
   3. Why check drafts in code when the prompt already says "no money promises"?

<details><summary>Answers</summary>

1. So it is cheap, predictable and easy to test.
2. It is trusted (the rule is "below 0.6 goes to clarify").
3. Models sometimes ignore instructions; the check catches it before a person sends the reply.

</details>

## Stage 3: Evals, or how you know it works

1. **The story.** A new call-centre hire gets a test pack before they take live calls: 30 sample tickets with the right answers on the back. You score them, see which kinds they mix up, and have a senior agent grade their written replies against a checklist. You run the same pack again after every training change. Stage 3 is that test pack for the AI.

2. **The LangGraph idea.** Evals sit outside the graph: they run it many times and measure it. Foundry's "Preview" button let you eyeball three tickets; this replaces eyeballing with numbers you can track over time and compare across models.

3. **New terms.**
   - *Golden set*: messages with known correct answers.
   - *Accuracy*: the share of clear messages put in the right category.
   - *Confusion table*: a grid of expected versus predicted category, showing which ones get mixed up.
   - *LLM-as-judge*: a model that grades another model's output against a written rubric.
   - *Self-preference bias*: a model tends to grade its own writing kindly, so a different judge model is better.
   - *Recorded run*: a saved file of every answer from a paid run, so it can be re-scored for free.

4. **How it works.**

```mermaid
flowchart LR
    golden[32 labelled messages] --> run[--live: run the graph, save after each answer]
    run -->|cap reached| resume[--live --resume]
    resume --> run
    run --> record[(record file)]
    record --> judge[--judge: grade each draft 1-5]
    judge --> record
    record --> score[score_triage + render_report]
    score --> results[docs/agents/evals/front-desk-latest.md]
```

Vague messages are scored separately: for them, the right outcome is a clarifying question, not a category. An answer that broke the form counts as wrong. Every paid pass stops at your call cap.

5. **Where it lives.** Start with `agents/evals/front_desk_golden.jsonl` and `agents/evals/reply_rubric.md`, then `agents/src/gigops_agents/evals/front_desk.py` (`score_triage` first), then `agents/tests/test_evals.py`.

6. **Interview soundbite.** "I built an eval harness for my LangGraph triage agent: a 32-case golden set, a confusion table, and an LLM-as-judge with a written rubric. Paid runs are capped, resumable and saved per answer, so results can be re-scored without spending again."

7. **Try it yourself.** In `tests/test_evals.py`, read `test_scoring_maths_on_a_tiny_fixed_set` and work the numbers out on paper before reading the asserts. Then add a fifth golden message you think is tricky.

8. **Check yourself.**
   1. Why are vague messages kept out of the accuracy number?
   2. Why save after every answer instead of at the end?
   3. Why might you set `GIGOPS_JUDGE_MODEL`?

<details><summary>Answers</summary>

1. Their right outcome is a clarifying question, so they are measured by "sent to clarify", not by category.
2. So a crash or hitting the cap never loses answers you already paid for.
3. So a different model grades the drafts, avoiding self-preference bias.

</details>

## Stage 4: The whole inbox in parallel

1. **The story.** On Monday morning the support team does not read 200 tickets one by one. A lead hands a stack to each of four people, each works their own pile, and the lead collects the finished tickets back into one tray in the original order. If one ticket is unreadable, that person marks it "couldn't process" and carries on. Stage 4 is that lead.

2. **The LangGraph idea.** This is map-reduce. A dispatch step returns one `Send("process_one", {...})` per message, so LangGraph starts one branch per message (map). Each branch returns `{"results": [one_result]}`, and a reducer on the state field merges them (reduce). Foundry ran one ticket per workflow run; here one graph run handles the whole inbox.

3. **New terms.**
   - **Send**: an instruction from a routing function meaning "run this node with this private input". Returning a list of them fans out.
   - **Reducer**: the rule for merging updates to one state field. `Annotated[list[ItemResult], operator.add]` means "append lists together" instead of "last write wins".
   - **max_concurrency**: a run setting that caps how many branches run at the same moment (ours comes from `GIGOPS_BATCH_CONCURRENCY`, default 4).
   - **Failure isolation**: catching an error inside one branch so it becomes data (`status="error"`) instead of stopping the whole run.

4. **How it works.**

```mermaid
flowchart LR
    S([START]) -->|Send x N| P1[process_one m01]
    S --> P2[process_one m02]
    S --> P3[process_one ...]
    P1 --> C[collect: order + count]
    P2 --> C
    P3 --> C
    C --> E([END])
```

The spending cap is the one error that is NOT isolated: hitting it stops the whole batch on purpose. The budget counter now uses a lock, because several branches can ask for a call at the same instant.

5. **Where it lives.** `agents/src/gigops_agents/front_desk/batch.py` (`build_batch_graph`, then `run_batch`), then `agents/tests/test_batch.py`, then `scripts/triage_samples.py` for the combined report.

6. **Interview soundbite.** "I used LangGraph's Send API for map-reduce over an inbox: one branch per message, a list reducer to merge results, a concurrency cap from config, per-item failure isolation, and a thread-safe spend cap that still stops the whole run."

7. **Try it yourself.** Run `uv run python -m gigops_agents.scripts.triage_samples --concurrency 1` and then `--concurrency 4`. Then in `test_batch.py`, change the concurrency test's sleep to 0.1 and watch how the run time changes with the limit.

8. **Check yourself.**
   1. What would happen to `results` without the `operator.add` reducer?
   2. Why does a network error become an `error` row, but the spending cap stops everything?
   3. Why does `LiveCallBudget.take()` need a lock now when it did not before?

<details><summary>Answers</summary>

1. Each branch's update would overwrite the last, so only one result would survive.
2. One bad message should not waste the others, but the cap is a hard spending rule that must never be passed.
3. Before Stage 4 calls happened one at a time; now several threads can check and increase the counter at once, and without a lock two could both pass the check.

</details>

## Stage 5: A person approves before anything is sent

1. **The story.** A new support agent can draft any reply, but anything about money goes into a manager's tray. The draft waits there, even overnight, with a sticky note saying what the customer asked. The manager signs it off, rewrites it, or bins it, and initials it. Stage 5 is that tray.

2. **The LangGraph idea.** `interrupt(payload)` inside a node pauses the whole run and hands `payload` to the outside world. A **checkpointer** saves the paused state after every step, keyed by a `thread_id` (one per case). Later, `graph.invoke(Command(resume=answer), config={"configurable": {"thread_id": ...}})` continues, and `interrupt()` returns `answer`. In Foundry this is the "human approval" step; here you control the storage and the rules.

3. **New terms.**
   - **interrupt**: pause here and show this to a person.
   - **Checkpointer**: the save file for graph runs. Ours is SQLite in `agents/.data/` (git-ignored).
   - **thread_id**: the name of one saved run, like a case number.
   - **Command(resume=...)**: the person's answer that un-pauses the run.
   - **Idempotent resume**: sending the same "approve" twice must not act twice.

4. **How it works.**

```mermaid
flowchart LR
    T[triage] -->|payout / dispute| H[needs_human: interrupt]
    T --> R[resolve: draft]
    T --> C[clarify: question]
    R -->|warnings or empty| H
    C -->|empty| H
    H -. saved in SQLite, waits .-> D{reviewer}
    D -->|approve / edit / reject| H2[needs_human finishes] --> E([END])
```

Two surprises worth remembering:
   - When resumed, the node runs again **from the top**, so code before `interrupt()` must not do anything you cannot repeat (no emails, no payments).
   - LangGraph remembers every resume answer and replays them in order. If the node raised an error on a bad answer, that bad answer would be replayed forever. So the node pauses again with `last_error` instead, and `resume_case` checks the answer before it ever reaches the graph.
   - Two reviewers clicking at once both saw "paused". The fix is a claim row in SQLite whose primary key only one of them can insert.

5. **Where it lives.** `agents/src/gigops_agents/front_desk/review.py` (start at `make_needs_human_node`, then `resume_case`), `graph.py` (the `checkpointer` argument), `scripts/review_cases.py`, `tests/test_review.py`.

6. **Interview soundbite.** "My LangGraph agent pauses money-related cases with interrupt(), persists them in a SQLite checkpointer so they survive restarts, and resumes with a validated approve/edit/reject decision. Resumes are idempotent even under concurrent clicks, using an atomic claim per checkpoint."

7. **Try it yourself.** Run `review_cases start`, then `list`, then `decide demo:m01 --decision approve --reviewer You`. Read the error, then fix it with `--decision edit --reply "..."`. Run `decide` again and see it refused.

8. **Check yourself.**
   1. Why can't `needs_human` send an email before calling `interrupt()`?
   2. What makes the paused case survive a restart?
   3. Why does the node pause again instead of raising on a bad answer?

<details><summary>Answers</summary>

1. The node re-runs from the top on resume, so the email would be sent twice.
2. The checkpointer saved the state to SQLite under the case's thread_id; a new graph on the same file finds it.
3. LangGraph replays stored resume answers, so a raised error would repeat on every later resume and the case could never be fixed.

</details>

## Stage 6: Tools, or letting the AI look things up

1. **The story.** A support agent answering "TASK-2001 is missing from my queue" should open the task system and check, not answer from memory. They may only tell the worker what the screen shows, and if the system is down they say "we'll check", never a guess. Stage 6 gives the AI that screen, and a rule that it can open at most 4 records per message.

2. **The LangGraph idea.** Tool calling is a loop. The model answers with an AIMessage holding `tool_calls` instead of text. A `ToolNode` runs those tools and adds `ToolMessage` results. The model is asked again with the results, until it writes text. Foundry's "tools" on an agent do the same, but here you see and control every turn, including the cap.

3. **New terms.**
   - **Tool**: a Python function with a docstring the model reads to decide when to call it (`@tool`).
   - **bind_tools**: tells the model which tools exist.
   - **ToolNode**: the prebuilt LangGraph node that runs requested tools.
   - **add_messages**: the reducer for chat history; it appends, and replaces a message with the same id.
   - **System of record**: the API owns the data; the agent reads it and writes only `ai.*` audit events.

4. **How it works.**

```mermaid
flowchart LR
    T[triage] --> R[resolve]
    R -->|tool_calls| TN[tools: ToolNode, max 4 calls]
    TN --> R
    R -->|text, ids all confirmed| E([END])
    R -->|unconfirmed id or rule break| RR[request_review: ai.review.requested]
    RR --> H[needs_human pauses] --> D[record_decision: ai.review.decided] --> E
```

Surprises worth remembering:
   - At the cap, the model without tools cannot be sent the old tool calls (Anthropic rejects that), so the results are passed as plain text.
   - Audit events live in their own nodes before and after the pause, because `needs_human` re-runs on resume and would write twice.
   - The "only quote facts from tools" rule is checked in code: ids come only from structured fields of real records, never from free text or our own audit notes.

5. **Where it lives.** `api/src/routes/audit.ts` and `api/tests/ai-routes.test.ts`; then `agents/src/gigops_agents/gigops_api.py`, `front_desk/tools.py`, `front_desk/resolve_tools.py`, `tests/test_tools.py`. Picture: `docs/agents/graphs/front-desk-tools.md`.

6. **Interview soundbite.** "My LangGraph agent grounds replies with tool calls to our TypeScript API through a capped ToolNode loop. Any id the reply mentions must come from a structured tool result or a person reviews it, API outages degrade to 'we'll check', and every AI decision is written as an ai.* audit event that the API validates with Zod."

7. **Try it yourself.** In `tests/test_tools.py`, change `test_reply_quotes_only_facts_from_tool_results` so the final reply mentions `TASK-3003`. Predict which route it takes, then run `uv run pytest tests/test_tools.py -k quotes`.

8. **Check yourself.**
   1. Why does every tool call need a ToolMessage answer, even the skipped ones?
   2. Why is `ai.review.requested` written in its own node rather than inside `needs_human`?
   3. Why can't the agent write a `payout.queued` audit event?

<details><summary>Answers</summary>

1. Providers reject a conversation where a tool call has no result.
2. `needs_human` re-runs from the top when resumed, so the event would be written twice.
3. `POST /audit` only accepts event types that start with `ai.`, checked by Zod in the API and again in the Python client.

</details>

## Stage 7: Serving the agent and showing it

1. **The story.** A great support process is useless if it lives in one person's notebook. Stage 7 puts the front desk behind a counter: a service that takes work, a live board that shows progress, and a tray where a supervisor signs off cases, even after a lunch break (or a page reload).

2. **The LangGraph idea.** A compiled graph is just a function, so serving it means wrapping it in an API. Each message runs as its own checkpointed thread, which is what makes "pause for a person, resume later" work over HTTP. Progress streams as server-sent events. Foundry gives you a hosted endpoint; here you build that endpoint and decide its rules (caps, ids, errors).

3. **New terms.**
   - **FastAPI**: a Python web framework; `TestClient` calls it in tests with no server.
   - **Server-sent events (SSE)**: a one-way live stream from server to browser (`text/event-stream`), simpler than WebSockets.
   - **Proxy**: the TypeScript API forwards `/ai/front-desk/*` to Python, so the browser talks to one backend.
   - **Fixture mode**: a recorded run the page replays when no backend exists (Vercel).

4. **How it works.**

```mermaid
flowchart LR
    B[Browser /ai/front-desk] -->|POST runs, resume| A[TS API /ai/front-desk/*]
    A --> F[FastAPI service]
    F -->|thread per message| G[front desk graph]
    G <--> C[(SQLite: checkpoints, runs, errors)]
    F -. SSE events .-> A -. SSE .-> B
    G -->|ai.* events| A
    B -->|no backend| D[recorded demo JSON]
```

Lessons from the reviews: store anything the UI must show later (errors, "stopped because of the cap"), because live events vanish; cap spending for the whole service, not only per run; and load saved work (the review queue) on page load, or a reload loses it.

5. **Where it lives.** `agents/src/gigops_agents/service/runs.py` (RunManager), `service/app.py` (routes), `api/src/routes/ai-front-desk.ts`, `frontend/app/ai/front-desk/page.tsx`, `frontend/lib/ai-front-desk.ts`, and `docs/agents/DEMO.md`.

6. **Interview soundbite.** "I served my LangGraph agent with FastAPI: one checkpointed thread per message so cases can pause for human review across restarts, SSE for live progress through a TypeScript proxy, a service-wide spending cap, and a Next.js review queue with a recorded-demo fallback for static hosting."

7. **Try it yourself.** Follow `docs/agents/DEMO.md` in offline mode. While a run streams, stop the Python service and watch what the page does; start it again and reload.

8. **Check yourself.**
   1. Why does the service run each message as its own thread instead of reusing the Stage 4 Send batch?
   2. Why must a failed message's error be saved, not only sent as an event?
   3. Why does the API, not the browser, talk to the Python service?

<details><summary>Answers</summary>

1. A Send branch cannot pause on its own and be resumed later; a checkpointed thread per message can.
2. Events are only seen by whoever was watching; anyone who opens the run later rebuilds it from storage.
3. One backend for the frontend, one place for validation and error codes, and the Python service never needs to be public.

</details>
