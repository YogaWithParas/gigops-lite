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
