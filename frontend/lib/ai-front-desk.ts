import demoRun from "@/lib/ai-front-desk-demo.json"

// Shapes returned by the AI front desk service (agents/), through the API proxy.

export type CaseState =
  | "queued"
  | "awaiting_info"
  | "drafted"
  | "escalated"
  | "waiting_for_review"
  | "approved"
  | "rejected"
  | "error"

export type ReviewDecision = "approve" | "edit" | "reject"

export interface InboxMessage {
  id: string
  sender_role: "worker" | "client" | "ops"
  text: string
}

export interface ReviewRequest {
  message_id: string
  summary: string | null
  category: string | null
  draft_reply: string | null
  draft_warnings: string[]
  draft_error: string | null
  allowed_decisions: ReviewDecision[]
  last_error?: string
}

export interface FrontDeskCase {
  case_id: string
  run_id?: string // set on review queue items, which can come from any run
  message: InboxMessage
  state: CaseState
  route: string | null
  category: string | null
  confidence: number | null
  clarifying_question: string | null
  draft_reply: string | null
  draft_warnings: string[]
  draft_error: string | null
  final_reply: string | null
  reviewer: string | null
  review_decision: string | null
  review_request: ReviewRequest | null
  audit_errors: string[]
  error: string | null
}

export interface FrontDeskRun {
  run_id: string
  source?: string
  running: boolean
  cases: FrontDeskCase[]
  summary: Record<string, number | string>
}

export const DEMO_RUN = demoRun as unknown as FrontDeskRun

function apiBase() {
  const value = process.env.NEXT_PUBLIC_API_BASE_URL?.trim()
  return value ? value.replace(/\/$/, "") : null
}

async function unwrap<T>(response: Response): Promise<T> {
  const payload = (await response.json()) as { data?: T; error?: { message?: string } }
  if (!response.ok || payload.data === undefined) {
    throw new Error(payload.error?.message ?? `Request failed (${response.status})`)
  }
  return payload.data
}

/** The live service URL, or null when the page should use the recorded demo run. */
export async function findLiveService(): Promise<string | null> {
  const base = apiBase()
  if (!base) return null
  try {
    const response = await fetch(`${base}/ai/front-desk/health`, { cache: "no-store", signal: AbortSignal.timeout(3000) })
    return response.ok ? base : null
  } catch {
    return null
  }
}

export async function startRun(base: string): Promise<string> {
  const response = await fetch(`${base}/ai/front-desk/runs`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: "{}",
  })
  return (await unwrap<{ run_id: string }>(response)).run_id
}

export async function getRun(base: string, runId: string): Promise<FrontDeskRun> {
  return unwrap<FrontDeskRun>(await fetch(`${base}/ai/front-desk/runs/${runId}`, { cache: "no-store" }))
}

/** Every case waiting for a person, from any run (they are saved, so they outlive the tab). */
export async function getReviewQueue(base: string): Promise<FrontDeskCase[]> {
  const response = await fetch(`${base}/ai/front-desk/review-queue`, { cache: "no-store" })
  return (await unwrap<{ cases: FrontDeskCase[] }>(response)).cases
}

/** The run a case belongs to: case ids are "<run_id>:<message_id>". */
export function runOf(item: FrontDeskCase): string {
  return item.run_id ?? item.case_id.split(":")[0]
}

export function followRun(
  base: string,
  runId: string,
  onCase: (item: FrontDeskCase) => void,
  onDone: () => void,
): () => void {
  const source = new EventSource(`${base}/ai/front-desk/runs/${runId}/events`)
  source.addEventListener("case", (event) => onCase(JSON.parse((event as MessageEvent).data).case))
  source.addEventListener("run_done", () => {
    source.close()
    onDone()
  })
  // EventSource reconnects by itself after a dropped connection, and the service replays
  // the run's events, so only give up after several failures in a row.
  let failures = 0
  source.onopen = () => {
    failures = 0
  }
  source.onerror = () => {
    failures += 1
    if (source.readyState === EventSource.CLOSED || failures >= 5) {
      source.close()
      onDone()
    }
  }
  return () => source.close()
}

export async function resumeCase(
  base: string,
  runId: string,
  messageId: string,
  decision: ReviewDecision,
  reviewer: string,
  editedReply?: string,
): Promise<FrontDeskCase> {
  const body: Record<string, string> = { decision, reviewer }
  if (decision === "edit") body.edited_reply = editedReply ?? ""
  const response = await fetch(`${base}/ai/front-desk/runs/${runId}/cases/${messageId}/resume`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  })
  return unwrap<FrontDeskCase>(response)
}

/** Demo mode: apply a decision locally, with the same rules the service enforces. */
export function decideLocally(
  item: FrontDeskCase,
  decision: ReviewDecision,
  reviewer: string,
  editedReply?: string,
): FrontDeskCase {
  const allowed = item.review_request?.allowed_decisions ?? []
  if (!allowed.includes(decision)) throw new Error(`'${decision}' is not allowed for this case`)
  if (!reviewer.trim()) throw new Error("Enter your name as the reviewer")
  if (decision === "edit" && !editedReply?.trim()) throw new Error("Write the edited reply first")
  const finalReply = decision === "reject" ? null : decision === "edit" ? editedReply!.trim() : item.draft_reply
  return {
    ...item,
    state: decision === "reject" ? "rejected" : "approved",
    final_reply: finalReply,
    reviewer: reviewer.trim(),
    review_decision: decision,
    review_request: null,
  }
}
