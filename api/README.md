# GigOps Lite API (v0.2 Prototype)

This folder contains a standalone Node.js + TypeScript backend API service for GigOps Lite.

## Scope

Implemented in this API service:
- Express + TypeScript service
- In-memory synthetic data
- requestId in every response
- Structured error envelope
- Pagination metadata for list endpoints
- Idempotency simulation for POST /jobs using Idempotency-Key

Not implemented yet:
- Firestore or any database persistence
- GCP integrations
- Auth0
- Pub/Sub
- Docker or CI/CD

## Endpoints

- GET /health
- GET /jobs?page=1&limit=10
- POST /jobs
- GET /tasks?page=1&limit=10
- POST /tasks/:id/assign
- GET /agents
- GET /audit

## Run Locally

```bash
cd api
npm install
npm run dev
```

Default URL:

```text
http://localhost:4000
```

## Type Check and Build

```bash
cd api
npm run typecheck
npm run build
```

## AI front desk proxy

`/ai/front-desk/*` forwards to the Python service in `agents/` (default
`http://localhost:8000`, change with `AGENTS_URL`): `POST /ai/front-desk/runs`,
`GET /ai/front-desk/runs/:runId`, `GET /ai/front-desk/runs/:runId/events` (server-sent
events), `POST /ai/front-desk/runs/:runId/cases/:messageId/resume`,
`GET /ai/front-desk/review-queue`, `GET /ai/front-desk/health`. When the service is not
running these return `503 AGENTS_UNAVAILABLE`.

## Unit Tests (Vitest)

```bash
npm test
```

Covers the routes the AI agents service uses: `POST /audit` (only `ai.*` event types,
strict Zod validation), `GET /tasks/:id`, `GET /agents/:id` and
`GET /audit/entities/:entityId`. Tests start the app on a random port; no server needed.

## Backend Smoke Test (v0.3a)

This smoke test assumes the backend is already running locally at:

```text
http://localhost:4000
```

Run it from the api folder:

```bash
cd api
npm run smoke:test
```

Optional custom base URL:

```bash
BASE_URL=http://localhost:4000 npm run smoke:test
```

On Windows PowerShell:

```powershell
cd api
$env:BASE_URL='http://localhost:4000'
npm run smoke:test
```

What it validates:

- GET /health returns 200
- GET /jobs?page=1&limit=10 returns 200 with requestId and pagination metadata
- GET /tasks?page=1&limit=10 returns 200 with requestId and pagination metadata
- GET /agents returns 200 with requestId
- GET /audit returns 200 with requestId
- POST /jobs first request returns 201 with Idempotency-Key
- POST /jobs replay with same key and same payload returns 200 with same job id and meta.idempotentReplay=true
- POST /jobs replay with same key and different payload returns 409 conflict-style error envelope
- POST /tasks/TASK-2002/assign assigns task to AG-002

Reminder: this API is still in-memory/mock and resets state on restart.

## Response Envelope

Success:

```json
{
  "requestId": "...",
  "data": {},
  "meta": {}
}
```

Error:

```json
{
  "requestId": "...",
  "error": {
    "code": "...",
    "message": "...",
    "details": {}
  }
}
```

## Curl Examples

Health:

```bash
curl -i http://localhost:4000/health
```

Jobs list:

```bash
curl -i "http://localhost:4000/jobs?page=1&limit=10"
```

Create job (first request returns 201):

```bash
curl -i -X POST http://localhost:4000/jobs \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: job-create-001" \
  -d '{"clientName":"Northwind Care","title":"CX Triage Batch","type":"cx","priority":"high","taskCount":24}'
```

Create job replay with same key and same payload (returns 200 and meta.idempotentReplay=true):

```bash
curl -i -X POST http://localhost:4000/jobs \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: job-create-001" \
  -d '{"clientName":"Northwind Care","title":"CX Triage Batch","type":"cx","priority":"high","taskCount":24}'
```

Tasks list:

```bash
curl -i "http://localhost:4000/tasks?page=1&limit=10"
```

Assign task:

```bash
curl -i -X POST http://localhost:4000/tasks/TASK-2002/assign \
  -H "Content-Type: application/json" \
  -d '{"agentId":"AG-002"}'
```

Agents list:

```bash
curl -i http://localhost:4000/agents
```

Audit list:

```bash
curl -i http://localhost:4000/audit
```
