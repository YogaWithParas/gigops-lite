import { Readable } from "node:stream";
import { Router, type Response } from "express";
import { ApiError } from "../lib/errors";
import { sendSuccess } from "../lib/response";

// Thin proxy to the Python front desk service (agents/), so the frontend only ever talks
// to this API. The agents service is optional: when it is down, these routes return 503
// and the frontend falls back to its recorded demo run.

const SAFE_ID = /^[A-Za-z0-9_-]{1,80}$/;
const TIMEOUT_MS = 15_000;

const ERROR_CODES: Record<number, string> = {
  400: "AGENTS_BAD_REQUEST",
  404: "NOT_FOUND",
  409: "CASE_NOT_WAITING",
  422: "VALIDATION_ERROR",
};
const RESUME_ERROR_CODES: Record<number, string> = { ...ERROR_CODES, 400: "INVALID_REVIEW_DECISION" };

function checkId(value: string, name: string) {
  if (!SAFE_ID.test(value)) {
    throw new ApiError(400, "VALIDATION_ERROR", `Invalid ${name}`);
  }
  return value;
}

async function callAgents(agentsUrl: string, path: string, init?: RequestInit): Promise<globalThis.Response> {
  try {
    return await fetch(`${agentsUrl}${path}`, { ...init, signal: init?.signal ?? AbortSignal.timeout(TIMEOUT_MS) });
  } catch {
    throw new ApiError(503, "AGENTS_UNAVAILABLE", "The AI front desk service is not running");
  }
}

async function relay(res: Response, upstream: globalThis.Response, codes: Record<number, string> = ERROR_CODES) {
  let body: unknown = null;
  try {
    body = await upstream.json();
  } catch {
    throw new ApiError(502, "AGENTS_BAD_RESPONSE", "The AI front desk service sent an unreadable answer");
  }
  if (!upstream.ok) {
    const detail = (body as { detail?: unknown })?.detail;
    const message = typeof detail === "string" ? detail : "The AI front desk service rejected the request";
    const status = upstream.status >= 500 ? 502 : upstream.status;
    throw new ApiError(status, codes[upstream.status] ?? "AGENTS_ERROR", message, typeof detail === "string" ? undefined : detail);
  }
  res.status(upstream.status);
  return sendSuccess(res, body);
}

export function aiFrontDeskRouter(agentsUrl: string) {
  const router = Router();
  const base = agentsUrl.replace(/\/$/, "");
  const json = { "content-type": "application/json" };

  router.get("/ai/front-desk/health", async (_req, res) => relay(res, await callAgents(base, "/health")));

  router.post("/ai/front-desk/runs", async (req, res) =>
    relay(res, await callAgents(base, "/runs", { method: "POST", headers: json, body: JSON.stringify(req.body ?? {}) })),
  );

  router.get("/ai/front-desk/runs/:runId", async (req, res) =>
    relay(res, await callAgents(base, `/runs/${checkId(req.params.runId, "run id")}`)),
  );

  router.get("/ai/front-desk/review-queue", async (_req, res) => relay(res, await callAgents(base, "/review-queue")));

  router.post("/ai/front-desk/runs/:runId/cases/:messageId/resume", async (req, res) => {
    const runId = checkId(req.params.runId, "run id");
    const messageId = checkId(req.params.messageId, "message id");
    const upstream = await callAgents(base, `/runs/${runId}/cases/${messageId}/resume`, {
      method: "POST",
      headers: json,
      body: JSON.stringify(req.body ?? {}),
    });
    return relay(res, upstream, RESUME_ERROR_CODES);
  });

  // Server-sent events: pass the stream straight through, without buffering.
  router.get("/ai/front-desk/runs/:runId/events", async (req, res) => {
    const runId = checkId(req.params.runId, "run id");
    const controller = new AbortController();
    res.on("close", () => controller.abort());
    const upstream = await callAgents(base, `/runs/${runId}/events`, { signal: controller.signal });
    if (!upstream.ok || !upstream.body) {
      return relay(res, upstream);
    }
    res.status(200);
    res.setHeader("content-type", "text/event-stream");
    res.setHeader("cache-control", "no-cache");
    res.setHeader("x-accel-buffering", "no");
    res.flushHeaders();
    const stream = Readable.fromWeb(upstream.body as import("node:stream/web").ReadableStream);
    stream.on("error", () => res.end());
    stream.pipe(res);
  });

  return router;
}
