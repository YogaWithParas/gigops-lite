# GigOps agents build workflow (read at the start of every session)

This is the same builder and blind-reviewer loop used for the Quote-to-Cash Bridge (docs/bridge/WORKFLOW.md on feature/sf-bridge), adapted for the Python LangGraph service.

ROLES
- Builder: the main session. Plans and writes code, one stage at a time.
- agents-blind-reviewer: subagent. Independent review; never sees the builder's plan or reasoning.
- agents-tutor: subagent. Writes a lesson for each finished stage.

STOP GATE
The Stop hook (.claude/hooks/stop-gate.cjs) blocks the session from ending while any run marker `.claude/*-run.on` exists. This workflow's marker is `.claude/agents-run.on`. Markers are git-ignored local files, never committed.
- Create `.claude/agents-run.on` as the first action of every run, fresh or resumed.
- Delete it before stopping for ANY reason: a BLOCKING escalation, all stages DONE, or anything else. If it is left behind, the hook keeps forcing the session to continue.
- A session doing unrelated work never creates the file, so the gate leaves it alone.

THE LOOP FOR EACH STAGE
1. Create `.claude/agents-run.on` if missing. Read docs/agents/PROGRESS.md, SPEC.md and NEEDS_YOU.md. Pick the first stage that is not DONE.
2. Record the base commit (`git rev-parse HEAD`) in PROGRESS.md.
3. Write a 5-10 line plan in PROGRESS.md: files to touch, tests to add, which LangGraph idea the stage teaches.
4. Build in small steps, tests first where practical. Commit after each green step; commit messages explain why.
5. Self-check: run every command under COMMANDS that applies. All must pass.
6. Blind review: invoke agents-blind-reviewer with ONLY the stage number, the path docs/agents/SPEC.md and the base commit SHA. Do not pass your plan, notes or explanations. Save its full report to docs/agents/reviews/stage-N-round-M.md.
7. CHANGES REQUIRED: fix every BLOCKER and MAJOR finding, self-check again, then invoke a NEW agents-blind-reviewer with the same three inputs. Maximum 3 rounds; still failing after round 3 means a BLOCKING escalation.
8. PASS: invoke agents-tutor with the stage number and the base SHA.
9. Mark the stage DONE in PROGRESS.md (summary, commits, review rounds, open MINOR items, and a 3-line plain-English status for Prateek). Commit and push the branch.
10. At the end of a project (stages 7, 11, 15, 18), open a pull request to main with a summary. Do not merge it.
11. Continue with the next stage without asking.

LIVE MODEL CALLS AND CREDITS
- Tests never call a real model. Only scripts run with `--live` do, and each takes `--max-calls`.
- Before any live run, check NEEDS_YOU.md: the "Credits and keys" item must be marked done. If it is not, add the run to "Live runs pending" (command, expected calls, why) and continue with the next stage; the stage is `DONE (live run pending)`.
- When credits become ready, the next session first runs every pending live run, records results, and only then continues.
- Default cap: 50 model calls per live run, 200 per session, unless NEEDS_YOU.md records a different limit from Prateek. Record calls made and the token usage the provider reports in PROGRESS.md.
- Read the model name from `agents/.env`. Never switch to a different or more expensive model without Prateek's say-so.

COMMANDS
There is no root package.json. Run commands inside agents/, api/ or frontend/.
agents/ (Python, uv):
- `cd agents && uv sync` (first time and after dependency changes)
- `cd agents && uv run ruff check .` and `uv run ruff format --check .`
- `cd agents && uv run mypy src`
- `cd agents && uv run pytest`
api/ (run whenever api/ changes, and for every review):
- `cd api && npm ci` if node_modules is missing (installs exactly what the lock file says)
- `cd api && npm run typecheck`
- `cd api && npm run build` (then delete api/dist)
- `cd api && npm test` (Vitest, added in stage 6; skip before then)
- Smoke test: `cd api && npm run dev` (port 4000), then in another shell `cd api && npm run smoke:test`
frontend/ (run whenever frontend/, docs/ or README.md change):
- `cd frontend && npm run typecheck`
- `cd frontend && npm run scan:legacy` (fails on certain old-project words in README.md, docs/ and frontend source; see frontend/scripts/scan-legacy-terms.mjs)
- `cd frontend && npm run verify` (production build + typecheck; needs internet for Google Fonts)
- Route smoke test: `cd frontend && npx next dev -p 3000`, then `npm run test:routes`

KNOWN BASELINE ISSUES
- `frontend: npm run verify` fails in cloud sandboxes that block Google Fonts. There, run typecheck plus the route smoke test and say so in the report. It passes on Prateek's Windows laptop.
- `frontend: npm run scan:legacy` failed on main because README.md lines 165 and 280 name the old project while describing the scan itself (fixed on feature/sf-bridge, with Prateek's approval, by rewording those two lines). The harness commit applied the same rewording, so the scan passes from then on.

REPO RULES
AGENTS.md still applies. Where it conflicts with SPEC.md (it says not to add dependencies or persistence in prototype tasks), SPEC.md counts as Prateek's explicit request, but only for what the current stage needs. Never change existing GigOps routes or UI behaviour; add new ones.

STOP AND ASK (BLOCKING) ONLY FOR WHAT ONLY A HUMAN CAN DO
- creating or logging into accounts (Anthropic Console, OpenAI, LangSmith, Vercel, any cloud)
- entering secret values anywhere (you may create .env.example with placeholders)
- buying credits, changing billing or spending limits, or choosing between options with different costs (including a more expensive model)
- merging to main, making anything public, deploying anywhere
- deleting or overwriting real data
- legal or employment questions
- 3 failed review rounds, or a spec contradiction with no reasonable default
Missing credits are NOT blocking by themselves: see LIVE MODEL CALLS AND CREDITS.
How to block: first finish any work that does not depend on the blocker. Then add an entry to NEEDS_YOU.md (what, why only a human, exact numbered steps, how you will verify it), set Status to "BLOCKED: waiting on human", delete `.claude/agents-run.on`, commit, push and stop. Your final message repeats the steps.
If a push is refused, keep the commits on the local branch, record it in NEEDS_YOU.md, and continue.

REVIEW WHEN YOU CAN (NON-BLOCKING)
Defaults and assumptions you chose (prompt wording, categories, thresholds, sample data): log them in NEEDS_YOU.md under "Review when you can" and keep going.

NEVER
- commit secrets, API keys or `.env` files, or print keys in logs or traces
- call a real model from a unit test, or exceed the live-call caps
- skip, delete or weaken tests, or edit .claude/agents, .claude/hooks or .claude/settings.json to get past a gate
- force-push, rewrite shared history, or commit to main
- add paid services without asking
- touch feature/sf-bridge or feature/visual-storytelling

DONE
All stages DONE, all tests pass, PRs open. Set Status to "ALL STAGES DONE", delete `.claude/agents-run.on`, commit, push and stop with a summary.

WRITING FOR PRATEEK
Simple English. Define each technical term where it first appears. Story or analogy first, then the technical detail. A mermaid diagram when there is a flow.
