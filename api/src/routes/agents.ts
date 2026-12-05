import { Router } from "express";
import { agents } from "../data/synthetic";
import { ApiError } from "../lib/errors";
import { fullListMeta } from "../lib/pagination";
import { sendSuccess } from "../lib/response";

export const agentsRouter = Router();

agentsRouter.get("/agents", (_req, res) => {
  return sendSuccess(res, agents, fullListMeta(agents.length));
});

// The code calls human gig workers "agents"; the AI tools call this get_worker.
agentsRouter.get("/agents/:id", (req, res) => {
  const agent = agents.find((item) => item.id === req.params.id);
  if (!agent) {
    throw new ApiError(404, "AGENT_NOT_FOUND", `Agent ${req.params.id} was not found`);
  }
  return sendSuccess(res, agent);
});
