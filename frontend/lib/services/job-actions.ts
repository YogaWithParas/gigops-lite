// What the crew can do to a job from their phone, one tap at a time.
//
// Like rules.ts, every function here is pure: it takes a job and returns a new
// job (the old one is never changed), and the clock is passed in as `now`.
// A tap that isn't allowed yet returns { ok: false, reason } with a sentence
// the screen can show, instead of quietly doing nothing.
//
// Value imports use the .ts extension so Node's built-in test runner can load
// this file directly (type-only imports are erased and need no extension).

import { billableMinutes, canFinishJob, canMoveJob, jobTotalCents, lineTotalCents } from "./rules.ts"
import type { Business, Customer, CrewMember, Job, PhotoKind, Quote, TimeActivity } from "./types"

export type ActionResult = { ok: true; job: Job } | { ok: false; reason: string }

function ok(job: Job): ActionResult {
  return { ok: true, job }
}

function refuse(reason: string): ActionResult {
  return { ok: false, reason }
}

// ---------- Today's list ----------

// The jobs one crew member has on a given day (in the business's time zone),
// earliest first. `day` is "YYYY-MM-DD".
export function jobsForCrewOnDay(jobs: Job[], crewMemberId: string, day: string, business: Business): Job[] {
  const dayOf = (iso: string) =>
    new Intl.DateTimeFormat("en-CA", { timeZone: business.timezone, year: "numeric", month: "2-digit", day: "2-digit" }).format(
      new Date(iso),
    )
  return jobs
    .filter((job) => job.crewMemberIds.includes(crewMemberId) && dayOf(job.scheduledStart) === day)
    .slice()
    .sort((a, b) => Date.parse(a.scheduledStart) - Date.parse(b.scheduledStart))
}

// ---------- On my way ----------

// The text the customer gets when the crew taps On my way.
export function onMyWayMessage(job: Job, customer: Customer, crewMember: CrewMember, business: Business): string {
  const firstName = customer.name.split(" ")[0]
  const crewFirst = crewMember.name.split(" ")[0]
  const time = new Intl.DateTimeFormat("en-US", { timeZone: business.timezone, hour: "numeric", minute: "2-digit" }).format(
    new Date(job.scheduledStart),
  )
  return `Hi ${firstName}, ${crewFirst} from ${business.name} is on the way for your ${time} booking.`
}

export function startTrip(job: Job): ActionResult {
  if (!canMoveJob(job.status, "on_the_way")) return refuse("This job has already started.")
  return ok({ ...job, status: "on_the_way" })
}

// ---------- On site: the clock ----------

// The first activity when someone checks in. Movers start with the damage
// check and loading; handyman jobs are plain work.
export function firstActivity(job: Job): TimeActivity {
  return job.trade === "moving" ? "load" : "work"
}

export function runningEntry(job: Job, crewMemberId: string) {
  return job.timeEntries.find((entry) => entry.crewMemberId === crewMemberId && !entry.endedAt)
}

// Close this person's running clock (if any) at `now`.
function closeClock(job: Job, crewMemberId: string, now: string): Job {
  return {
    ...job,
    timeEntries: job.timeEntries.map((entry) =>
      entry.crewMemberId === crewMemberId && !entry.endedAt ? { ...entry, endedAt: now } : entry,
    ),
  }
}

// Check in on site: the job starts and this person's clock starts.
export function checkIn(job: Job, crewMemberId: string, now: string): ActionResult {
  if (!job.crewMemberIds.includes(crewMemberId)) return refuse("You're not on this job.")
  if (!canMoveJob(job.status, "in_progress")) {
    return refuse(job.status === "booked" ? "Tap On my way first." : "You're already checked in.")
  }
  return ok({
    ...job,
    status: "in_progress",
    checkedInAt: now,
    timeEntries: [...job.timeEntries, { crewMemberId, activity: firstActivity(job), startedAt: now }],
  })
}

// Switch what you're doing (for example from Load to Drive, or onto a Break).
// The old block of time ends and a new one starts at the same moment, so no
// minute is lost or counted twice.
export function switchActivity(job: Job, crewMemberId: string, activity: TimeActivity, now: string): ActionResult {
  if (job.status !== "in_progress") return refuse("Check in before you start the clock.")
  if (!job.crewMemberIds.includes(crewMemberId)) return refuse("You're not on this job.")
  if (runningEntry(job, crewMemberId)?.activity === activity) return ok(job)
  const closed = closeClock(job, crewMemberId, now)
  return ok({ ...closed, timeEntries: [...closed.timeEntries, { crewMemberId, activity, startedAt: now }] })
}

export function stopClock(job: Job, crewMemberId: string, now: string): ActionResult {
  if (!runningEntry(job, crewMemberId)) return refuse("Your clock isn't running.")
  return ok(closeClock(job, crewMemberId, now))
}

// ---------- On site: checklist, photos, extra work ----------

export function toggleChecklistItem(job: Job, itemId: string): ActionResult {
  if (job.status !== "in_progress") return refuse("Check in before you tick things off.")
  if (!job.checklist.some((item) => item.id === itemId)) return refuse("That checklist item doesn't exist.")
  return ok({
    ...job,
    checklist: job.checklist.map((item) => (item.id === itemId ? { ...item, done: !item.done } : item)),
  })
}

export function addPhoto(job: Job, photo: { id: string; kind: PhotoKind; caption: string }, now: string): ActionResult {
  if (job.status === "booked" || job.status === "paid") return refuse("Photos can be added once you're on site.")
  return ok({ ...job, photos: [...job.photos, { ...photo, takenAt: now }] })
}

// Extra work found on site. It is added unapproved; it only counts toward the
// bill once the customer okays it.
export function addExtraWork(job: Job, extra: { id: string; description: string; priceCents: number }): ActionResult {
  if (job.status !== "in_progress") return refuse("Extra work can only be added during the job.")
  if (!extra.description.trim()) return refuse("Say what the extra work is.")
  if (!Number.isInteger(extra.priceCents) || extra.priceCents <= 0) return refuse("Enter a price above $0.")
  return ok({ ...job, extraWork: [...job.extraWork, { ...extra, description: extra.description.trim() }] })
}

export function approveExtraWork(job: Job, extraId: string, now: string): ActionResult {
  const extra = job.extraWork.find((item) => item.id === extraId)
  if (!extra) return refuse("That extra work doesn't exist.")
  if (extra.approvedByCustomerAt) return ok(job)
  return ok({
    ...job,
    extraWork: job.extraWork.map((item) => (item.id === extraId ? { ...item, approvedByCustomerAt: now } : item)),
  })
}

// Extra work the customer said no to is taken off the job.
export function removeExtraWork(job: Job, extraId: string): ActionResult {
  const extra = job.extraWork.find((item) => item.id === extraId)
  if (!extra) return refuse("That extra work doesn't exist.")
  if (extra.approvedByCustomerAt) return refuse("The customer already approved this, so it stays on the bill.")
  return ok({ ...job, extraWork: job.extraWork.filter((item) => item.id !== extraId) })
}

// ---------- Finish, sign and pay ----------

// Finish the work: every running clock stops at the same moment.
export function finishJob(job: Job, now: string): ActionResult {
  if (!canFinishJob(job)) {
    return refuse(job.status === "in_progress" ? "Tick every checklist item first." : "Only a job in progress can be finished.")
  }
  let stopped = job
  for (const crewMemberId of job.crewMemberIds) stopped = closeClock(stopped, crewMemberId, now)
  return ok({ ...stopped, status: "finished" })
}

export function signJob(job: Job, now: string): ActionResult {
  if (job.status !== "finished") return refuse("Finish the job before the customer signs.")
  return ok({ ...job, customerSignedAt: now })
}

export function markPaid(job: Job, now: string): ActionResult {
  if (!canMoveJob(job.status, "paid")) return refuse("Finish the job first.")
  if (!job.customerSignedAt) return refuse("Get the customer's signature first.")
  return ok({ ...job, status: "paid", paidAt: now })
}

// ---------- The bill the customer sees before signing ----------

export interface BillLine {
  label: string
  cents: number
}

// The lines of the bill, in the order the customer reads them. They always
// add up to jobTotalCents, so the screen and the rules can't disagree.
export function jobBill(job: Job, quote: Quote, business: Business): { lines: BillLine[]; totalCents: number } {
  const lines: BillLine[] = quote.lines.map((line) => ({
    label: line.quantity > 1 ? `${line.description} (${line.quantity})` : line.description,
    cents: lineTotalCents(line),
  }))
  if (job.trade === "moving") {
    const leadId = job.crewMemberIds[0]
    const leadEntries = job.timeEntries.filter((entry) => entry.crewMemberId === leadId)
    const lastEnd = leadEntries.map((entry) => entry.endedAt ?? entry.startedAt).sort().at(-1) ?? job.scheduledStart
    const minutes = billableMinutes(leadEntries, lastEnd)
    const hours = Math.max(minutes / 60, business.moving.minimumHours)
    const movers = job.crewMemberIds.length
    const shownHours = Number.isInteger(hours) ? `${hours}` : hours.toFixed(2)
    const minimumNote = minutes / 60 < business.moving.minimumHours ? " (minimum)" : ""
    lines.push({
      label: `Labour: ${shownHours} h${minimumNote} x ${movers} movers`,
      cents: Math.round(hours * movers * business.moving.hourlyRatePerMoverCents),
    })
  } else if (quote.moveEstimate) {
    lines.push({ label: "Labour estimate", cents: jobTotalCents(job, quote, business) - lines.reduce((sum, line) => sum + line.cents, 0) })
  }
  for (const extra of job.extraWork) {
    if (extra.approvedByCustomerAt) lines.push({ label: `Extra: ${extra.description}`, cents: extra.priceCents })
  }
  const totalCents = lines.reduce((sum, line) => sum + line.cents, 0)
  return { lines, totalCents }
}
