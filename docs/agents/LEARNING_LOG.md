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
