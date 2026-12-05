#!/usr/bin/env node
// Stop gate: keeps the builder working only while a run is marked in progress.
// Blocks (forces continuation) ONLY while a marker file `.claude/<name>-run.on` exists,
// for example `.claude/agents-run.on` (docs/agents/WORKFLOW.md) or `.claude/bridge-run.on`
// (docs/bridge/WORKFLOW.md). Each workflow creates its marker when a run starts or resumes
// and deletes it before stopping for any reason, so once it is gone this hook always lets
// Claude stop (including for sessions doing unrelated work).
// Safety valve: after 25 forced continuations in a row it lets Claude stop anyway.
//
// Written in Node.js (not bash) because Windows runs hook commands with cmd.exe, which
// understands neither bash's $VAR nor a .sh file. Invoked from settings.json as:
//   node -e "require(process.env.CLAUDE_PROJECT_DIR + '/.claude/hooks/stop-gate.cjs')"
// so the same command works on Windows, macOS and Linux.

const fs = require("node:fs");
const path = require("node:path");

// Swallow the hook's JSON input on stdin.
process.stdin.resume();
process.stdin.on("data", () => {});
process.stdin.on("end", run);
// With no piped input (a manual test run), there is no 'end' event: run now.
if (process.stdin.isTTY) {
  run();
}

function run() {
  const claudeDir = path.join(process.env.CLAUDE_PROJECT_DIR || ".", ".claude");
  const counterFile = path.join(claudeDir, ".stop-gate-count");
  const max = 25;

  let markers = [];
  try {
    markers = fs.readdirSync(claudeDir).filter((name) => name.endsWith("-run.on"));
  } catch { /* no .claude folder: nothing is running */ }

  if (markers.length === 0) {
    try { fs.unlinkSync(counterFile); } catch { /* already gone, fine */ }
    process.exit(0);
  }

  let count = 0;
  try {
    count = parseInt(fs.readFileSync(counterFile, "utf8").trim(), 10) || 0;
  } catch { /* no counter yet, starts at 0 */ }

  if (count >= max) {
    try { fs.unlinkSync(counterFile); } catch { /* already gone, fine */ }
    console.log(JSON.stringify({
      continue: false,
      stopReason: `Stop gate safety limit reached. Check .claude/${markers.join(", .claude/")} and the matching PROGRESS.md.`,
    }));
    process.exit(0);
  }

  fs.writeFileSync(counterFile, String(count + 1));
  const list = markers.map((m) => `.claude/${m}`).join(", ");
  console.log(JSON.stringify({
    decision: "block",
    reason: `A run is marked in progress (${list} exists). Re-read the matching WORKFLOW.md and PROGRESS.md (docs/agents/ for agents-run.on, docs/bridge/ for bridge-run.on) and continue the current stage. Before stopping for any reason (blocked, done, or otherwise), delete the marker per the STOP GATE section of that WORKFLOW.md.`,
  }));
  process.exit(0);
}
