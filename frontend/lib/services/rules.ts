// The business rules for GigOps as an app for handyman and moving teams.
//
// Every function here is "pure": it only reads what you pass in and returns a
// result. Nothing is saved, nothing is sent, and the clock is always passed in.
// That makes each rule easy to test, and the same rules can run in the browser
// today and on the server once real data arrives.

import type {
  Business,
  Customer,
  Job,
  JobStatus,
  Lead,
  LeadStatus,
  MoveEstimate,
  Quote,
  QuoteLine,
  TimeEntry,
} from "./types"

// ---------- Money ----------

export function lineTotalCents(line: QuoteLine): number {
  return line.quantity * line.unitPriceCents
}

// Movers charge each mover's hourly rate, with a minimum number of hours.
export function moveEstimateCents(estimate: MoveEstimate, business: Business): number {
  const hours = Math.max(estimate.estimatedHours, business.moving.minimumHours)
  return Math.round(hours * estimate.movers * business.moving.hourlyRatePerMoverCents)
}

// A handyman quote is the sum of its lines. A moving quote adds the labour
// estimate to its lines (such as a truck fee).
export function quoteTotalCents(quote: Quote, business: Business): number {
  const lines = quote.lines.reduce((sum, line) => sum + lineTotalCents(line), 0)
  const labour = quote.moveEstimate ? moveEstimateCents(quote.moveEstimate, business) : 0
  return lines + labour
}

// Only extra work the customer okayed counts toward the bill.
export function approvedExtrasCents(job: Job): number {
  return job.extraWork
    .filter((extra) => extra.approvedByCustomerAt)
    .reduce((sum, extra) => sum + extra.priceCents, 0)
}

// What the customer pays at the end of the job.
// Handyman: the quoted price plus approved extras.
// Moving: the hours the crew lead's clock shows (breaks left out, the minimum
// applied) times the number of movers, plus fixed lines like the truck fee.
export function jobTotalCents(job: Job, quote: Quote, business: Business): number {
  if (job.trade === "moving") {
    const fixedLines = quote.lines.reduce((sum, line) => sum + lineTotalCents(line), 0)
    const leadId = job.crewMemberIds[0]
    const minutes = billableMinutes(job.timeEntries.filter((entry) => entry.crewMemberId === leadId), endOfJob(job))
    const hours = Math.max(minutes / 60, business.moving.minimumHours)
    const labour = Math.round(hours * job.crewMemberIds.length * business.moving.hourlyRatePerMoverCents)
    return fixedLines + labour + approvedExtrasCents(job)
  }
  return quoteTotalCents(quote, business) + approvedExtrasCents(job)
}

// ---------- Time ----------

function minutesBetween(startIso: string, endIso: string): number {
  return Math.max(0, (Date.parse(endIso) - Date.parse(startIso)) / 60000)
}

// The latest end time on the job, used to close a clock that is still running
// when we need a number now. Callers can pass "now" instead.
function endOfJob(job: Job): string {
  const ends = job.timeEntries.map((entry) => entry.endedAt ?? entry.startedAt)
  return ends.sort().at(-1) ?? job.scheduledStart
}

// Minutes that count for billing and pay: everything except breaks.
// A clock that is still running is measured up to `now`.
export function billableMinutes(entries: TimeEntry[], now: string): number {
  return entries
    .filter((entry) => entry.activity !== "break")
    .reduce((sum, entry) => sum + minutesBetween(entry.startedAt, entry.endedAt ?? now), 0)
}

// What each crew member earns on this job, from their own clock.
export function crewPayCents(
  job: Job,
  payRates: { id: string; hourlyPayCents: number }[],
  now: string,
): { crewMemberId: string; minutes: number; payCents: number }[] {
  return job.crewMemberIds.map((crewMemberId) => {
    const minutes = billableMinutes(job.timeEntries.filter((entry) => entry.crewMemberId === crewMemberId), now)
    const rate = payRates.find((person) => person.id === crewMemberId)?.hourlyPayCents ?? 0
    return { crewMemberId, minutes, payCents: Math.round((minutes / 60) * rate) }
  })
}

// ---------- Quiet hours for automatic texts ----------

// The hour (0 to 23) on the business's own clock at a given moment.
function localHour(date: Date, timezone: string): number {
  const hour = new Intl.DateTimeFormat("en-US", { timeZone: timezone, hour: "numeric", hourCycle: "h23" }).format(date)
  return Number(hour)
}

export function isWithinWorkingHours(iso: string, business: Business): boolean {
  const hour = localHour(new Date(iso), business.timezone)
  return hour >= business.workingHours.startHour && hour < business.workingHours.endHour
}

// When the automatic first text should go out. Inside working hours it goes
// straight away. Outside them, it waits for the next opening time, so nobody
// gets a business text at 2 AM. Returns a UTC ISO string.
export function autoReplySendTime(receivedAt: string, business: Business): string {
  if (isWithinWorkingHours(receivedAt, business)) return new Date(receivedAt).toISOString()

  // Walk forward minute by minute (at most one day) to the first minute that
  // falls inside working hours. Simple, and correct across daylight saving.
  const start = new Date(receivedAt)
  start.setUTCSeconds(0, 0)
  for (let step = 1; step <= 24 * 60; step++) {
    const candidate = new Date(start.getTime() + step * 60000)
    if (isWithinWorkingHours(candidate.toISOString(), business)) return candidate.toISOString()
  }
  throw new Error("Working hours are empty: startHour must be lower than endHour")
}

// The set message for a new lead. It asks for what the owner needs to quote.
export function autoReplyMessage(lead: Lead, customer: Customer, business: Business): string {
  const firstName = customer.name.split(" ")[0]
  const ask =
    lead.trade === "moving"
      ? "Can you send a list of rooms and big items, and your moving date? I'll send you an estimate soon."
      : "Can you text 2 photos of the job? I'll send you a price soon."
  return `Hi ${firstName}, thanks for contacting ${business.name}. ${ask}`
}

// ---------- The leads inbox ----------

// Leads the owner should act on come first; within a group, whoever has
// waited longest is on top. Won and lost leads leave the inbox.
const inboxRank: Record<LeadStatus, number> = {
  new: 0,
  ready_to_quote: 1,
  auto_replied: 2,
  waiting_for_photos: 3,
  quoted: 4,
  won: 99,
  lost: 99,
}

export function inboxLeads(leads: Lead[]): Lead[] {
  return leads
    .filter((lead) => inboxRank[lead.status] < 99)
    .slice()
    .sort((a, b) => inboxRank[a.status] - inboxRank[b.status] || Date.parse(a.receivedAt) - Date.parse(b.receivedAt))
}

// ---------- Allowed steps (state machines) ----------

// Each status lists the statuses it may move to. Anything else is refused, so
// a lead can't jump from "new" to "won" without a quote.
const leadSteps: Record<LeadStatus, LeadStatus[]> = {
  new: ["auto_replied", "waiting_for_photos", "ready_to_quote", "lost"],
  auto_replied: ["waiting_for_photos", "ready_to_quote", "lost"],
  waiting_for_photos: ["ready_to_quote", "lost"],
  ready_to_quote: ["quoted", "lost"],
  quoted: ["won", "lost", "ready_to_quote"],
  won: [],
  lost: [],
}

export function canMoveLead(from: LeadStatus, to: LeadStatus): boolean {
  return leadSteps[from].includes(to)
}

const jobSteps: Record<JobStatus, JobStatus[]> = {
  booked: ["on_the_way"],
  on_the_way: ["in_progress"],
  in_progress: ["finished"],
  finished: ["paid"],
  paid: [],
}

export function canMoveJob(from: JobStatus, to: JobStatus): boolean {
  return jobSteps[from].includes(to)
}

// ---------- Finishing a job and the proof pack ----------

export function checklistProgress(job: Job): { done: number; total: number } {
  return { done: job.checklist.filter((item) => item.done).length, total: job.checklist.length }
}

// What is still missing before the job's proof pack is complete. An empty
// list means the pack is ready to send to the customer.
export function missingProof(job: Job): string[] {
  const missing: string[] = []
  const neededPhoto = job.trade === "moving" ? "existing_damage" : "before"
  if (!job.photos.some((photo) => photo.kind === neededPhoto)) {
    missing.push(job.trade === "moving" ? "Damage check photos" : "Before photos")
  }
  const { done, total } = checklistProgress(job)
  if (done < total) missing.push(`Checklist (${done} of ${total} done)`)
  if (!job.customerSignedAt) missing.push("Customer signature")
  return missing
}

// The crew can tap Finish job only when every checklist item is ticked.
export function canFinishJob(job: Job): boolean {
  const { done, total } = checklistProgress(job)
  return job.status === "in_progress" && done === total
}
