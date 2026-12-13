// Tests for what the crew can do to a job from their phone.
// Run with: npm test (from the frontend folder).

import { describe, test } from "node:test"
import assert from "node:assert/strict"
import {
  addExtraWork,
  addPhoto,
  approveExtraWork,
  checkIn,
  finishJob,
  jobBill,
  jobsForCrewOnDay,
  markPaid,
  onMyWayMessage,
  removeExtraWork,
  runningEntry,
  signJob,
  startTrip,
  stopClock,
  switchActivity,
  toggleChecklistItem,
  type ActionResult,
} from "./job-actions.ts"
import { billableMinutes, jobTotalCents } from "./rules.ts"
import { business, crew, customers, jobs, quotes } from "./sample-data.ts"
import type { Job } from "./types"

function find<T extends { id: string }>(list: T[], id: string): T {
  const item = list.find((entry) => entry.id === id)
  assert.ok(item, `missing ${id}`)
  return item
}

// Unwrap a result, failing the test if the tap was refused.
function done(result: ActionResult): Job {
  assert.ok(result.ok, result.ok ? "" : result.reason)
  return result.job
}

const ravi = find(crew, "crew-ravi")
const tapJob = find(jobs, "job-303") // booked, not started
const doorJob = find(jobs, "job-301") // in progress
const move = find(jobs, "job-302") // finished move

describe("today's list", () => {
  test("Ravi sees his two jobs in time order; Ana sees only the move", () => {
    assert.deepEqual(
      jobsForCrewOnDay(jobs, "crew-ravi", "2026-12-14", business).map((job) => job.id),
      ["job-301", "job-303"],
    )
    assert.deepEqual(
      jobsForCrewOnDay(jobs, "crew-ana", "2026-12-14", business).map((job) => job.id),
      ["job-302"],
    )
    assert.equal(jobsForCrewOnDay(jobs, "crew-ravi", "2026-12-15", business).length, 0)
  })
})

describe("a handyman job from start to paid", () => {
  test("the whole day works one tap at a time", () => {
    let job = done(startTrip(tapJob))
    assert.equal(job.status, "on_the_way")

    job = done(checkIn(job, "crew-ravi", "2026-12-14T14:02:00-07:00"))
    assert.equal(job.status, "in_progress")
    assert.equal(runningEntry(job, "crew-ravi")?.activity, "work")

    job = done(addPhoto(job, { id: "ph1", kind: "before", caption: "Old tap" }, "2026-12-14T14:03:00-07:00"))
    for (const item of job.checklist) job = done(toggleChecklistItem(job, item.id))

    job = done(finishJob(job, "2026-12-14T14:47:00-07:00"))
    assert.equal(job.status, "finished")
    assert.equal(runningEntry(job, "crew-ravi"), undefined, "Finish stops the clock")
    assert.equal(billableMinutes(job.timeEntries, "2026-12-14T15:00:00-07:00"), 45)

    job = done(signJob(job, "2026-12-14T14:48:00-07:00"))
    job = done(markPaid(job, "2026-12-14T14:49:00-07:00"))
    assert.equal(job.status, "paid")
    assert.equal(job.paidAt, "2026-12-14T14:49:00-07:00")
  })

  test("steps can't be skipped, and each refusal says why", () => {
    const skip = checkIn(tapJob, "crew-ravi", "2026-12-14T14:00:00-07:00")
    assert.deepEqual(skip, { ok: false, reason: "Tap On my way first." })

    const early = finishJob(doorJob, "2026-12-14T10:00:00-07:00")
    assert.deepEqual(early, { ok: false, reason: "Tick every checklist item first." })

    const unsigned = markPaid(move, "2026-12-14T16:30:00-07:00")
    assert.deepEqual(unsigned, { ok: false, reason: "Get the customer's signature first." })

    assert.equal(checkIn({ ...tapJob, status: "on_the_way" }, "crew-ana", "2026-12-14T14:00:00-07:00").ok, false)
  })

  test("actions never change the job they were given", () => {
    const before = JSON.stringify(doorJob)
    toggleChecklistItem(doorJob, "c3")
    switchActivity(doorJob, "crew-ravi", "break", "2026-12-14T10:00:00-07:00")
    assert.equal(JSON.stringify(doorJob), before)
  })
})

describe("the clock", () => {
  test("switching to a break ends work at the same minute, and breaks aren't counted", () => {
    let job = done(switchActivity(doorJob, "crew-ravi", "break", "2026-12-14T10:00:00-07:00"))
    job = done(switchActivity(job, "crew-ravi", "work", "2026-12-14T10:15:00-07:00"))
    job = done(stopClock(job, "crew-ravi", "2026-12-14T10:45:00-07:00"))
    // 9:04 to 10:00 is 56 minutes, then 30 more after the break.
    assert.equal(billableMinutes(job.timeEntries, "2026-12-14T11:00:00-07:00"), 86)
    assert.equal(job.timeEntries.length, 3)
  })

  test("tapping the activity that's already running changes nothing", () => {
    const result = switchActivity(doorJob, "crew-ravi", "work", "2026-12-14T10:00:00-07:00")
    assert.ok(result.ok)
    assert.equal(result.job, doorJob)
  })
})

describe("extra work", () => {
  test("extra work counts toward the bill only after the customer approves it", () => {
    const quote = find(quotes, doorJob.quoteId)
    const base = jobTotalCents(doorJob, quote, business) // 175 quoted + 30 approved hinge

    let job = done(addExtraWork(doorJob, { id: "x2", description: " Patch wall ", priceCents: 4000 }))
    assert.equal(job.extraWork.at(-1)?.description, "Patch wall")
    assert.equal(jobTotalCents(job, quote, business), base)

    job = done(approveExtraWork(job, "x2", "2026-12-14T10:05:00-07:00"))
    assert.equal(jobTotalCents(job, quote, business), base + 4000)
  })

  test("a price of $0 or a blank description is refused", () => {
    assert.equal(addExtraWork(doorJob, { id: "x3", description: "Paint", priceCents: 0 }).ok, false)
    assert.equal(addExtraWork(doorJob, { id: "x3", description: "  ", priceCents: 500 }).ok, false)
  })

  test("declined extra work comes off; approved extra work stays", () => {
    const job = done(addExtraWork(doorJob, { id: "x4", description: "Oil hinges", priceCents: 1000 }))
    assert.equal(done(removeExtraWork(job, "x4")).extraWork.length, 1)
    assert.equal(removeExtraWork(job, "x1").ok, false)
  })
})

describe("on my way text", () => {
  test("names the customer, the crew member, the business and the booking time", () => {
    assert.equal(
      onMyWayMessage(tapJob, find(customers, "cus-lena"), ravi, business),
      "Hi Lena, Ravi from Maple Home Crew is on the way for your 2:00 PM booking.",
    )
  })
})

describe("the bill", () => {
  test("its lines always add up to the job total the rules work out", () => {
    for (const job of jobs) {
      const quote = find(quotes, job.quoteId)
      assert.equal(jobBill(job, quote, business).totalCents, jobTotalCents(job, quote, business), job.id)
    }
  })

  test("a move shows the hours, the movers and the truck fee", () => {
    const bill = jobBill(move, find(quotes, move.quoteId), business)
    assert.deepEqual(
      bill.lines.map((line) => [line.label, line.cents]),
      [
        ["Truck fee", 9500],
        ["Labour: 3 h x 2 movers", 39000],
      ],
    )
  })

  test("a short move is billed the minimum hours, and the bill says so", () => {
    const short: Job = {
      ...move,
      timeEntries: move.timeEntries.filter((entry) => entry.activity === "load"), // 70 minutes each
    }
    const labour = jobBill(short, find(quotes, move.quoteId), business).lines[1]
    assert.deepEqual([labour.label, labour.cents], ["Labour: 3 h (minimum) x 2 movers", 39000])
  })
})
