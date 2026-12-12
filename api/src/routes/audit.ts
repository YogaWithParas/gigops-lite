import { Router } from "express";
import { z } from "zod";
import { auditEvents, recordAiAudit } from "../data/synthetic";
import { ApiError } from "../lib/errors";
import { fullListMeta } from "../lib/pagination";
import { sendSuccess } from "../lib/response";

// Events written by the AI agents service. Only the ai.* namespace may be written from
// outside, so agents can never forge a payout or task event.
export const aiAuditSchema = z
  .object({
    eventType: z
      .string()
      .min(4)
      .max(80)
      .regex(/^ai\.[a-z0-9_]+(\.[a-z0-9_]+)*$/, "eventType must start with 'ai.' (e.g. ai.triage.completed)"),
    entityType: z.enum(["job", "task", "agent", "message"]),
    entityId: z.string().min(1).max(80),
    summary: z.string().min(1).max(500),
  })
  .strict();

export const auditRouter = Router();

auditRouter.get("/audit", (_req, res) => {
  return sendSuccess(res, auditEvents, fullListMeta(auditEvents.length));
});

auditRouter.get("/audit/entities/:entityId", (req, res) => {
  const events = auditEvents.filter((event) => event.entityId === req.params.entityId);
  return sendSuccess(res, events, fullListMeta(events.length));
});

auditRouter.post("/audit", (req, res) => {
  const parsed = aiAuditSchema.safeParse(req.body);
  if (!parsed.success) {
    throw new ApiError(400, "VALIDATION_ERROR", "Invalid POST /audit payload", parsed.error.flatten());
  }
  const event = recordAiAudit(parsed.data);
  res.status(201);
  return sendSuccess(res, event);
});
