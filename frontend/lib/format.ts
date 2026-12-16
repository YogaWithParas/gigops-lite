import type { TaskStatus } from "@/lib/types"

// Display helpers for the phone-first Worker view. Times are shown in UTC on
// purpose: the page is rendered on the server and again in the browser, and a
// fixed time zone keeps both renders identical (no hydration mismatch).
const dueFormatter = new Intl.DateTimeFormat("en-CA", {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZone: "UTC",
})

export function formatDue(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return `${dueFormatter.format(date)} UTC`
}

const dayFormatter = new Intl.DateTimeFormat("en-CA", { month: "short", day: "numeric", timeZone: "UTC" })

// For date-only values such as "2026-06-16" (a payout's scheduled day).
export function formatDay(isoDate: string): string {
  const date = new Date(isoDate)
  if (Number.isNaN(date.getTime())) return isoDate
  return dayFormatter.format(date)
}

export function formatMoney(amount: number): string {
  return `$${amount.toFixed(2)}`
}

const statusLabels: Record<TaskStatus, string> = {
  queued: "Queued",
  assigned: "To do",
  in_review: "In QA review",
  approved: "Approved",
  correction_needed: "Fix requested",
  escalated: "With ops",
  queued_for_payout: "Payout queued",
  paid: "Paid",
}

export function workerStatusLabel(status: TaskStatus): string {
  return statusLabels[status]
}

// The three buckets a worker thinks in: what I need to do, what I'm waiting on,
// and what is finished.
export type WorkerBucket = "todo" | "waiting" | "done"

export function workerBucket(status: TaskStatus): WorkerBucket {
  if (status === "assigned" || status === "correction_needed" || status === "queued") return "todo"
  if (status === "in_review" || status === "escalated") return "waiting"
  return "done"
}
