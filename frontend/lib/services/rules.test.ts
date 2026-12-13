// Tests for the handyman and moving business rules.
// Run with: npm test (from the frontend folder). Uses Node's built-in test
// runner, so no extra packages are needed.

import { describe, test } from "node:test"
import assert from "node:assert/strict"
import {
  approvedExtrasCents,
  autoReplyMessage,
  autoReplySendTime,
  billableMinutes,
  canFinishJob,
  canMoveJob,
  canMoveLead,
  crewPayCents,
  inboxLeads,
  isWithinWorkingHours,
  jobTotalCents,
  missingProof,
  moveEstimateCents,
  quoteTotalCents,
} from "./rules.ts"
import { business, crew, customers, jobs, leads, priceList, quotes } from "./sample-data.ts"
import type { Job } from "./types"

function find<T extends { id: string }>(items: T[], id: string): T {
  const item = items.find((candidate) => candidate.id === id)
  if (!item) throw new Error(`Missing sample item ${id}`)
  return item
}

describe("money", () => {
  test("a handyman quote is the sum of its lines", () => {
    // $90 door + 2 shelves at $30 + $25 trip charge = $175
    assert.equal(quoteTotalCents(find(quotes, "quote-201"), business), 17500)
  })

  test("a moving quote adds movers x hours x rate to the truck fee", () => {
    // $95 truck + 2 movers x 4 hours x $65 = $615
    assert.equal(quoteTotalCents(find(quotes, "quote-202"), business), 61500)
  })

  test("a short move is charged the minimum hours", () => {
    // 1 hour estimated, but the minimum is 3 hours: 2 movers x 3 x $65 = $390
    assert.equal(moveEstimateCents({ movers: 2, estimatedHours: 1, rooms: [] }, business), 39000)
  })

  test("only extra work the customer okayed is added to the bill", () => {
    const job = find(jobs, "job-301")
    const withUnapproved: Job = {
      ...job,
      extraWork: [...job.extraWork, { id: "x2", description: "Paint the door", priceCents: 8000 }],
    }
    assert.equal(approvedExtrasCents(withUnapproved), 3000)
  })

  test("the handyman job total is the quote plus approved extras ($205)", () => {
    const job = find(jobs, "job-301")
    assert.equal(jobTotalCents(job, find(quotes, job.quoteId), business), 20500)
  })

  test("a move is billed from the crew lead's clock, without the break", () => {
    // Load 70 + drive 30 + unload 80 = 180 minutes = 3 hours (the 20-minute break is left out)
    // $95 truck + 2 movers x 3 hours x $65 = $485
    const job = find(jobs, "job-302")
    assert.equal(jobTotalCents(job, find(quotes, job.quoteId), business), 48500)
  })
})

describe("time and pay", () => {
  test("a running clock counts up to now", () => {
    const job = find(jobs, "job-301")
    // Checked in at 9:04, now 10:16: 1 hour 12 minutes
    assert.equal(billableMinutes(job.timeEntries, "2026-12-14T10:16:00-07:00"), 72)
  })

  test("each mover is paid for their own hours, not their break", () => {
    const job = find(jobs, "job-302")
    const pay = crewPayCents(job, crew, "2026-12-14T17:00:00-07:00")
    assert.deepEqual(pay, [
      { crewMemberId: "crew-ana", minutes: 180, payCents: 7800 },
      { crewMemberId: "crew-leo", minutes: 180, payCents: 7800 },
    ])
  })
})

describe("quiet hours for the automatic first text", () => {
  // These tests use a fixed UTC-7 zone with no daylight saving ("Etc/GMT+7";
  // the sign is reversed in these names), so a future change to real-world
  // time zone rules can't break them.
  const fixedZone = { ...business, timezone: "Etc/GMT+7" }

  test("inside working hours the text goes straight away", () => {
    const received = "2026-12-14T10:41:00-07:00"
    assert.equal(autoReplySendTime(received, fixedZone), new Date(received).toISOString())
  })

  test("a lead at 11:10 PM gets its text at 8 AM the next morning", () => {
    assert.equal(autoReplySendTime("2026-12-13T23:10:00-07:00", fixedZone), "2026-12-14T15:00:00.000Z")
  })

  test("closing time counts as outside working hours", () => {
    assert.equal(isWithinWorkingHours("2026-12-14T19:00:00-07:00", fixedZone), false)
    assert.equal(isWithinWorkingHours("2026-12-14T18:59:00-07:00", fixedZone), true)
  })

  test("a lead at 7:59 AM waits one minute, until 8 AM", () => {
    assert.equal(autoReplySendTime("2026-12-14T07:59:00-07:00", fixedZone), "2026-12-14T15:00:00.000Z")
  })

  test("the message asks handyman leads for photos and movers for an item list", () => {
    const tom = find(customers, "cus-tom")
    const omar = find(customers, "cus-omar")
    const handyman = autoReplyMessage(find(leads, "lead-101"), tom, business)
    const moving = autoReplyMessage(find(leads, "lead-104"), omar, business)
    assert.match(handyman, /^Hi Tom, thanks for contacting Maple Home Crew\./)
    assert.match(handyman, /2 photos/)
    assert.match(moving, /list of rooms and big items/)
  })
})

describe("leads inbox", () => {
  test("leads that need the owner come first, oldest first; won leads leave", () => {
    assert.deepEqual(
      inboxLeads(leads).map((lead) => lead.id),
      ["lead-103", "lead-101", "lead-104", "lead-102"],
    )
  })

  test("a lead can't jump to won without a quote", () => {
    assert.equal(canMoveLead("new", "won"), false)
    assert.equal(canMoveLead("ready_to_quote", "quoted"), true)
    assert.equal(canMoveLead("quoted", "won"), true)
    assert.equal(canMoveLead("lost", "new"), false)
  })
})

describe("finishing a job", () => {
  test("a job moves one step at a time", () => {
    assert.equal(canMoveJob("booked", "on_the_way"), true)
    assert.equal(canMoveJob("booked", "paid"), false)
  })

  test("Finish job stays locked until every checklist item is ticked", () => {
    const job = find(jobs, "job-301")
    assert.equal(canFinishJob(job), false)
    const allDone: Job = { ...job, checklist: job.checklist.map((item) => ({ ...item, done: true })) }
    assert.equal(canFinishJob(allDone), true)
  })

  test("the proof pack lists what is still missing", () => {
    assert.deepEqual(missingProof(find(jobs, "job-301")), ["Checklist (2 of 3 done)", "Customer signature"])
    assert.deepEqual(missingProof(find(jobs, "job-302")), ["Customer signature"])
  })

  test("a move needs damage check photos, not before photos", () => {
    const move: Job = { ...find(jobs, "job-302"), photos: [], customerSignedAt: "2026-12-14T16:25:00-07:00" }
    assert.deepEqual(missingProof(move), ["Damage check photos"])
  })
})

describe("sample data stays consistent", () => {
  test("every quote line uses a price from the owner's own price list", () => {
    for (const quote of quotes) {
      for (const line of quote.lines) {
        const item = find(priceList, line.priceListItemId)
        assert.equal(line.unitPriceCents, item.priceCents, `${quote.id}: ${line.description}`)
      }
    }
  })

  test("every job comes from an approved quote on a won lead", () => {
    for (const job of jobs) {
      const quote = find(quotes, job.quoteId)
      assert.equal(quote.status, "approved", job.id)
      assert.equal(find(leads, quote.leadId).status, "won", job.id)
      find(customers, job.customerId)
      for (const id of job.crewMemberIds) find(crew, id)
    }
  })
})
