import type { AddressInfo } from "node:net";
import type { Server } from "node:http";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { createApp } from "../src/app";

let server: Server;
let base: string;

beforeAll(async () => {
  server = createApp().listen(0);
  await new Promise<void>((resolve) => server.once("listening", () => resolve()));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

afterAll(() => new Promise<void>((resolve) => server.close(() => resolve())));

async function call(path: string, init?: RequestInit) {
  const response = await fetch(`${base}${path}`, init);
  return { status: response.status, body: (await response.json()) as any };
}

function postAudit(payload: unknown) {
  return call("/audit", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
}

const valid = {
  eventType: "ai.triage.completed",
  entityType: "message",
  entityId: "m01",
  summary: "Triaged as payout (0.92)",
};

describe("POST /audit", () => {
  it("records a valid ai.* event and shows it in GET /audit", async () => {
    const created = await postAudit(valid);
    expect(created.status).toBe(201);
    expect(created.body.requestId).toBeTruthy();
    expect(created.body.data).toMatchObject(valid);
    expect(created.body.data.id).toMatch(/^AUD-/);
    const list = await call("/audit");
    expect(list.body.data[0].id).toBe(created.body.data.id);
  });

  it.each([
    ["missing fields", { eventType: "ai.triage.completed" }],
    ["unknown entity type", { ...valid, entityType: "invoice" }],
    ["empty summary", { ...valid, summary: "" }],
    ["extra field", { ...valid, actor: "someone" }],
    ["not an object", ["ai.x"]],
  ])("rejects an invalid payload (%s)", async (_name, payload) => {
    const response = await postAudit(payload);
    expect(response.status).toBe(400);
    expect(response.body.error.code).toBe("VALIDATION_ERROR");
  });

  it.each(["payout.queued", "task.assigned", "AI.triage", "ai.", "xai.triage", "ai..x"])(
    "rejects event type %s that is not in the ai.* namespace",
    async (eventType) => {
      const before = (await call("/audit")).body.data.length;
      const response = await postAudit({ ...valid, eventType });
      expect(response.status).toBe(400);
      expect(JSON.stringify(response.body.error.details)).toContain("ai.");
      expect((await call("/audit")).body.data.length).toBe(before);
    },
  );
});

describe("read endpoints used by the AI tools", () => {
  it("GET /tasks/:id returns one task or 404", async () => {
    const found = await call("/tasks/TASK-2001");
    expect(found.status).toBe(200);
    expect(found.body.data).toMatchObject({ id: "TASK-2001", jobId: "JOB-1001" });
    const missing = await call("/tasks/TASK-9999");
    expect(missing.status).toBe(404);
    expect(missing.body.error.code).toBe("TASK_NOT_FOUND");
  });

  it("GET /agents/:id returns one worker or 404", async () => {
    expect((await call("/agents/AG-002")).body.data.name).toBe("Mina Alvarez");
    const missing = await call("/agents/AG-404");
    expect(missing.status).toBe(404);
    expect(missing.body.error.code).toBe("AGENT_NOT_FOUND");
  });

  it("GET /audit/entities/:entityId filters events", async () => {
    const result = await call("/audit/entities/TASK-2001");
    expect(result.status).toBe(200);
    expect(result.body.data.length).toBeGreaterThan(0);
    expect(result.body.data.every((e: { entityId: string }) => e.entityId === "TASK-2001")).toBe(true);
    expect((await call("/audit/entities/nothing")).body.data).toEqual([]);
  });

  it("leaves existing list routes unchanged", async () => {
    const tasks = await call("/tasks?page=1&limit=10");
    expect(tasks.status).toBe(200);
    expect(tasks.body.meta.page).toBe(1);
    expect((await call("/agents")).body.data.length).toBe(3);
  });
});
