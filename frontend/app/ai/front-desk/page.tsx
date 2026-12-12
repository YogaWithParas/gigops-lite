"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import {
  DEMO_RUN,
  type CaseState,
  type FrontDeskCase,
  type ReviewDecision,
  decideLocally,
  findLiveService,
  followRun,
  getReviewQueue,
  getRun,
  resumeCase,
  runOf,
  startRun,
} from "@/lib/ai-front-desk"

const STATE_LABEL: Record<CaseState, string> = {
  queued: "Queued",
  awaiting_info: "Asked a question",
  drafted: "Reply drafted",
  escalated: "Escalated",
  waiting_for_review: "Waiting for review",
  approved: "Approved",
  rejected: "Rejected",
  error: "Error",
}

const STATE_STYLE: Record<CaseState, string> = {
  queued: "bg-slate-100 text-slate-700",
  awaiting_info: "bg-sky-100 text-sky-800",
  drafted: "bg-emerald-100 text-emerald-800",
  escalated: "bg-amber-100 text-amber-800",
  waiting_for_review: "bg-amber-100 text-amber-800",
  approved: "bg-emerald-100 text-emerald-800",
  rejected: "bg-slate-200 text-slate-700",
  error: "bg-red-100 text-red-700",
}

type Mode = "checking" | "live" | "demo"

function output(item: FrontDeskCase) {
  if (item.error) return item.error
  if (item.final_reply) return item.final_reply
  if (item.state === "rejected") return "Rejected by the reviewer. Nothing will be sent."
  return item.clarifying_question ?? item.draft_reply ?? (item.state === "waiting_for_review" ? "Waiting for a person." : "")
}

export default function AiFrontDeskPage() {
  const [mode, setMode] = useState<Mode>("checking")
  const [base, setBase] = useState<string | null>(null)
  const [runId, setRunId] = useState<string | null>(null)
  const [cases, setCases] = useState<FrontDeskCase[]>([])
  const [running, setRunning] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [stopped, setStopped] = useState<string | null>(null)
  // Live mode: the saved review queue from every run, so a reload never loses a case.
  const [savedQueue, setSavedQueue] = useState<FrontDeskCase[]>([])
  const stopRef = useRef<(() => void) | null>(null)

  useEffect(() => {
    let cancelled = false
    findLiveService().then(async (found) => {
      if (cancelled) return
      setBase(found)
      setMode(found ? "live" : "demo")
      if (found) {
        try {
          const queue = await getReviewQueue(found)
          if (!cancelled) setSavedQueue(queue)
        } catch (error) {
          if (!cancelled) setProblem(error instanceof Error ? error.message : "Could not load the review queue")
        }
      }
    })
    return () => {
      cancelled = true
      stopRef.current?.()
    }
  }, [])

  const upsert = useCallback((item: FrontDeskCase) => {
    setCases((current) => {
      const next = current.filter((c) => c.case_id !== item.case_id)
      next.push(item)
      return next.sort((a, b) => a.message.id.localeCompare(b.message.id))
    })
  }, [])

  const refreshQueue = useCallback(async () => {
    if (mode !== "live" || !base) return
    try {
      setSavedQueue(await getReviewQueue(base))
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Could not load the review queue")
    }
  }, [base, mode])

  const run = useCallback(async () => {
    stopRef.current?.()
    setProblem(null)
    setStopped(null)
    setCases([])
    setRunning(true)
    if (mode === "live" && base) {
      try {
        const id = await startRun(base)
        setRunId(id)
        stopRef.current = followRun(base, id, upsert, async () => {
          try {
            const final = await getRun(base, id)
            setCases(final.cases)
            if (typeof final.summary.stopped === "string") setStopped(final.summary.stopped)
          } catch (error) {
            setProblem(error instanceof Error ? error.message : "Lost the connection to the run")
          } finally {
            setRunning(false)
            await refreshQueue()
          }
        })
      } catch (error) {
        setRunning(false)
        setProblem(error instanceof Error ? error.message : "Could not start a run")
      }
      return
    }
    // Demo: replay the recorded run one case at a time, like the live stream.
    setRunId(DEMO_RUN.run_id)
    const timers = DEMO_RUN.cases.map((item, index) => setTimeout(() => upsert(item), 250 * (index + 1)))
    const done = setTimeout(() => setRunning(false), 250 * (DEMO_RUN.cases.length + 1))
    stopRef.current = () => [...timers, done].forEach(clearTimeout)
  }, [base, mode, refreshQueue, upsert])

  const decide = useCallback(
    async (item: FrontDeskCase, decision: ReviewDecision, reviewer: string, editedReply?: string) => {
      if (mode === "live" && base) {
        try {
          const decided = await resumeCase(base, runOf(item), item.message.id, decision, reviewer, editedReply)
          if (runOf(item) === runId) upsert(decided)
        } finally {
          await refreshQueue() // also clears a card someone else already decided
        }
      } else {
        upsert(decideLocally(item, decision, reviewer, editedReply))
      }
    },
    [base, mode, refreshQueue, runId, upsert],
  )

  const queue = useMemo(() => {
    if (mode === "live") {
      // The saved queue, plus cases from the current run that paused since it was loaded.
      const fresh = cases.filter((c) => c.state === "waiting_for_review" && !savedQueue.some((s) => s.case_id === c.case_id))
      const decided = new Set(cases.filter((c) => c.state !== "waiting_for_review").map((c) => c.case_id))
      return [...savedQueue.filter((s) => !decided.has(s.case_id)), ...fresh]
    }
    return cases.filter((c) => c.state === "waiting_for_review")
  }, [cases, mode, savedQueue])
  const counts = useMemo(() => {
    const result: Partial<Record<CaseState, number>> = {}
    for (const c of cases) result[c.state] = (result[c.state] ?? 0) + 1
    return result
  }, [cases])

  return (
    <>
      <PageHeader
        title="AI front desk"
        description="A LangGraph agent reads the support inbox, sorts each message, drafts safe replies, and sends money questions and risky drafts to a person for approval."
      >
        <Badge variant="outline">{mode === "live" ? "Live service" : mode === "demo" ? "Demo mode" : "Checking…"}</Badge>
        <Button onClick={run} disabled={mode === "checking" || running}>
          {running ? "Running…" : "Run the sample inbox"}
        </Button>
      </PageHeader>

      {mode === "demo" && (
        <p className="mb-6 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          Demo mode: the AI service is not running here, so this page replays a recorded run made with the offline examples (not model output).
          Review decisions are kept in this page only.
        </p>
      )}
      {stopped && (
        <p className="mb-6 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          The run stopped early: {stopped}. Messages still marked Queued were not processed.
        </p>
      )}
      {problem && <p className="mb-6 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{problem}</p>}

      {cases.length > 0 && (
        <div className="mb-6 flex flex-wrap gap-2" aria-label="Run summary">
          {Object.entries(counts).map(([state, count]) => (
            <Badge key={state} className={STATE_STYLE[state as CaseState]}>
              {STATE_LABEL[state as CaseState]}: {count}
            </Badge>
          ))}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
        <Card>
          <CardContent className="divide-y divide-border p-0">
            <div className="p-5">
              <h2 className="text-lg font-semibold">Inbox</h2>
              <p className="text-sm text-muted-foreground">Each message, where the agent sent it, and what it wrote.</p>
            </div>
            {cases.length === 0 && (
              <p className="p-5 text-sm text-muted-foreground">Press “Run the sample inbox” to watch the agent work through 10 messages.</p>
            )}
            {cases.map((item) => (
              <div key={item.case_id} className="space-y-2 p-5" data-testid="inbox-row">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs text-muted-foreground">{item.message.id}</span>
                  <Badge variant="outline">{item.message.sender_role}</Badge>
                  {item.category && <Badge variant="outline">{item.category}</Badge>}
                  {item.confidence !== null && <span className="text-xs text-muted-foreground">confidence {item.confidence.toFixed(2)}</span>}
                  <Badge className={STATE_STYLE[item.state]}>{STATE_LABEL[item.state]}</Badge>
                </div>
                <p className="text-sm text-foreground">{item.message.text}</p>
                {output(item) && <p className="rounded-md bg-muted p-3 text-sm">{output(item)}</p>}
                {item.draft_warnings.length > 0 && <p className="text-xs text-amber-800">Check: {item.draft_warnings.join("; ")}</p>}
                {item.reviewer && (
                  <p className="text-xs text-muted-foreground">
                    {item.review_decision} by {item.reviewer}
                  </p>
                )}
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardContent className="divide-y divide-border p-0">
            <div className="p-5">
              <h2 className="text-lg font-semibold">Review queue ({queue.length})</h2>
              <p className="text-sm text-muted-foreground">Payouts, QA disputes and drafts that break the rules wait here for a person.</p>
            </div>
            {queue.length === 0 && <p className="p-5 text-sm text-muted-foreground">Nothing is waiting for review.</p>}
            {queue.map((item) => (
              <ReviewCard key={item.case_id} item={item} onDecide={decide} />
            ))}
          </CardContent>
        </Card>
      </div>
    </>
  )
}

function ReviewCard({
  item,
  onDecide,
}: {
  item: FrontDeskCase
  onDecide: (item: FrontDeskCase, decision: ReviewDecision, reviewer: string, editedReply?: string) => Promise<void>
}) {
  const request = item.review_request
  const [reviewer, setReviewer] = useState("")
  const [reply, setReply] = useState(item.draft_reply ?? "")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const allowed = request?.allowed_decisions ?? []

  async function submit(decision: ReviewDecision) {
    setBusy(true)
    setError(null)
    try {
      await onDecide(item, decision, reviewer, reply)
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not save the decision")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-3 p-5" data-testid="review-card">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs text-muted-foreground">{item.message.id}</span>
        {request?.category && <Badge variant="outline">{request.category}</Badge>}
      </div>
      {request?.summary && <p className="text-sm font-medium">{request.summary}</p>}
      <p className="text-sm text-muted-foreground">“{item.message.text}”</p>
      {request?.draft_warnings && request.draft_warnings.length > 0 && (
        <p className="text-xs text-amber-800">Why it is here: {request.draft_warnings.join("; ")}</p>
      )}
      {request?.draft_error && <p className="text-xs text-amber-800">Why it is here: {request.draft_error}</p>}
      <label className="block text-xs font-medium" htmlFor={`reply-${item.case_id}`}>
        Reply to send {request?.draft_reply ? "(edit the draft, or approve it as is)" : "(no draft: write one, or reject)"}
      </label>
      <Textarea id={`reply-${item.case_id}`} value={reply} onChange={(event) => setReply(event.target.value)} rows={3} />
      <Input aria-label="Reviewer name" placeholder="Your name" value={reviewer} onChange={(event) => setReviewer(event.target.value)} />
      <div className="flex flex-wrap gap-2">
        {allowed.includes("approve") && (
          <Button size="sm" disabled={busy || reply !== (item.draft_reply ?? "")} onClick={() => submit("approve")}>
            Approve draft
          </Button>
        )}
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => submit("edit")}>
          Send edited reply
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => submit("reject")}>
          Reject
        </Button>
      </div>
      {error && <p className="text-xs text-red-700">{error}</p>}
    </div>
  )
}
