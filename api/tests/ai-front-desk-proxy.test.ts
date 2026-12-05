import { createServer, type IncomingMessage, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { createApp } from "../src/app";

// A stand-in for the Python service, so these tests need neither Python nor a model.
const seen: { method: string; url: string; body: string }[] = [];
let agents: Server;
let api: Server;
let downApi: Server;
let base: string;
let downBase: string;

function readBody(req: IncomingMessage): Promise<string> {
  return new Promise((resolve) => {
    let data = "";
    req.on("data", (chunk) => (data += chunk));
    req.on("end", () => resolve(data));
  });
}

function listen(server: Server): Promise<string> {
  return new Promise((resolve) =>
    server.listen(0, "127.0.0.1", () => resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)),
  );
}

beforeAll(async () => {
  agents = createServer(async (req, res) => {
    const body = await readBody(req);
    seen.push({ method: req.method ?? "", url: req.url ?? "", body });
    const send = (status: number, payload: unknown) => {
      res.writeHead(status, { "content-type": "application/json" });
      res.end(JSON.stringify(payload));
    };
    if (req.url === "/runs" && req.method === "POST") {
      if (body.includes('"messages":[]')) return send(400, { detail: "a run needs 1 to 50 messages" });
      return send(202, { run_id: "r1", total: 10 });
    }
    if (req.url === "/runs/r1") return send(200, { run_id: "r1", cases: [], summary: { total: 0 } });
    if (req.url === "/runs/missing") return send(404, { detail: "run missing not found" });
    if (req.url === "/review-queue") return send(200, { cases: [{ case_id: "r1:m01" }] });
    if (req.url === "/runs/r1/cases/m01/resume") {
      const decision = JSON.parse(body).decision;
      if (decision === "edit") return send(400, { detail: "Invalid review decision: edited_reply missing" });
      if (decision === "reject") return send(409, { detail: "Case 'r1:m01' is not waiting for a reviewer." });
      return send(200, { case_id: "r1:m01", state: "approved" });
    }
    if (req.url === "/runs/r1/events") {
      res.writeHead(200, { "content-type": "text/event-stream" });
      res.write('event: run_started\ndata: {"type":"run_started"}\n\n');
      setTimeout(() => res.end('event: run_done\ndata: {"type":"run_done"}\n\n'), 20);
      return;
    }
    return send(500, { detail: "boom" });
  });
  const agentsUrl = await listen(agents);
  api = createApp({ agentsUrl }).listen(0);
  await new Promise<void>((resolve) => api.once("listening", () => resolve()));
  base = `http://127.0.0.1:${(api.address() as AddressInfo).port}`;
  downApi = createApp({ agentsUrl: "http://127.0.0.1:1" }).listen(0);
  await new Promise<void>((resolve) => downApi.once("listening", () => resolve()));
  downBase = `http://127.0.0.1:${(downApi.address() as AddressInfo).port}`;
});

afterAll(async () => {
  for (const server of [api, downApi, agents]) {
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

async function call(root: string, path: string, init?: RequestInit) {
  const response = await fetch(`${root}${path}`, init);
  return { status: response.status, body: (await response.json()) as any };
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

describe("AI front desk proxy", () => {
  it("starts a run and passes the body through", async () => {
    const result = await call(base, "/ai/front-desk/runs", post({ messages: [{ id: "a" }] }));
    expect(result.status).toBe(202);
    expect(result.body.data).toEqual({ run_id: "r1", total: 10 });
    expect(result.body.requestId).toBeTruthy();
    expect(seen.at(-1)).toMatchObject({ method: "POST", url: "/runs", body: '{"messages":[{"id":"a"}]}' });
  });

  it("gets a run, the review queue, and maps a 404", async () => {
    expect((await call(base, "/ai/front-desk/runs/r1")).body.data.run_id).toBe("r1");
    expect((await call(base, "/ai/front-desk/review-queue")).body.data.cases).toHaveLength(1);
    const missing = await call(base, "/ai/front-desk/runs/missing");
    expect(missing.status).toBe(404);
    expect(missing.body.error).toMatchObject({ code: "NOT_FOUND", message: "run missing not found" });
  });

  it("relays resume results and errors with clear codes", async () => {
    const url = "/ai/front-desk/runs/r1/cases/m01/resume";
    expect((await call(base, url, post({ decision: "approve", reviewer: "P" }))).body.data.state).toBe("approved");
    const bad = await call(base, url, post({ decision: "edit", reviewer: "P" }));
    expect(bad.status).toBe(400);
    expect(bad.body.error.code).toBe("INVALID_REVIEW_DECISION");
    const twice = await call(base, url, post({ decision: "reject", reviewer: "P" }));
    expect(twice.status).toBe(409);
    expect(twice.body.error.code).toBe("CASE_NOT_WAITING");
  });

  it("uses a neutral code for a bad run request", async () => {
    const result = await call(base, "/ai/front-desk/runs", post({ messages: [] }));
    expect(result.status).toBe(400);
    expect(result.body.error.code).toBe("AGENTS_BAD_REQUEST");
  });

  it("rejects unsafe ids before calling the service", async () => {
    const before = seen.length;
    const result = await call(base, "/ai/front-desk/runs/..%2Fadmin");
    expect(result.status).toBe(400);
    expect(seen.length).toBe(before);
  });

  it("turns a service crash into 502", async () => {
    const result = await call(base, "/ai/front-desk/runs/other");
    expect(result.status).toBe(502);
  });

  it("streams server-sent events through unchanged", async () => {
    const response = await fetch(`${base}/ai/front-desk/runs/r1/events`);
    expect(response.headers.get("content-type")).toContain("text/event-stream");
    const text = await response.text();
    expect(text).toContain("event: run_started");
    expect(text).toContain("event: run_done");
  });

  it("answers 503 when the AI service is not running", async () => {
    for (const path of ["/ai/front-desk/health", "/ai/front-desk/runs/r1", "/ai/front-desk/runs/r1/events"]) {
      const result = await call(downBase, path);
      expect(result.status).toBe(503);
      expect(result.body.error.code).toBe("AGENTS_UNAVAILABLE");
    }
  });
});
