import cors from "cors";
import express from "express";
import { requestContext } from "./middleware/request-context";
import { errorHandler, notFoundHandler } from "./middleware/error-handler";
import { healthRouter } from "./routes/health";
import { jobsRouter } from "./routes/jobs";
import { tasksRouter } from "./routes/tasks";
import { agentsRouter } from "./routes/agents";
import { auditRouter } from "./routes/audit";
import { aiFrontDeskRouter } from "./routes/ai-front-desk";
import { config } from "./config";

export function createApp(options: { agentsUrl?: string } = {}) {
  const app = express();

  app.use(cors());
  app.use(express.json());
  app.use(requestContext);

  app.use(healthRouter);
  app.use(jobsRouter);
  app.use(tasksRouter);
  app.use(agentsRouter);
  app.use(auditRouter);
  app.use(aiFrontDeskRouter(options.agentsUrl ?? config.agentsUrl));

  app.use(notFoundHandler);
  app.use(errorHandler);

  return app;
}
