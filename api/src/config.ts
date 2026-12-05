export const config = {
  port: Number(process.env.PORT || 4000),
  serviceName: "gigops-lite-api",
  // The Python AI front desk service (agents/). Optional; see agents/README.md.
  agentsUrl: process.env.AGENTS_URL || "http://localhost:8000",
};
