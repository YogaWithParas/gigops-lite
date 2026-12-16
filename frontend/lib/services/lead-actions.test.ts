// Tests for the owner's leads inbox, the quote builder and the customer's
// quote link. Run with: npm test (from the frontend folder).

import { describe, test } from "node:test"
import assert from "node:assert/strict"
import {
  addLine,
  approveQuote,
  checklistFromQuote,
  declineQuote,
  detailsArrived,
  markLost,
  minutesWaiting,
  quoteMessage,
  quoteProblems,
  sendAutoReply,
  sendQuote,
  setEarliestSlot,
  setMoveEstimate,
  setQuantity,
  startQuote,
  type Result,
} from "./lead-actions.ts"
import { quoteTotalCents } from "./rules.ts"
import { business, leads, priceList, quotes } from "./sample-data.ts"
import type { Lead } from "./types"

function find<T extends { id: string }>(list: T[], id: string): T {
  const item = list.find((entry) => entry.id === id)
  assert.ok(item, `missing ${id}`)
  return item
}

function done<T>(result: Result<T>): T {
  assert.ok(result.ok, result.ok ? "" : result.reason)
  return result.value
}

const tvLead = find(leads, "lead-103") // handyman, ready to quote
const studioMove = find(leads, "lead-104") // moving, waiting for photos
const item = (id: string) => find(priceList, id)
const NOW = "2026-12-14T10:30:00-07:00"

describe("leads inbox", () => {
  test("a lead that needs the owner shows how long it has waited", () => {
    assert.equal(minutesWaiting(tvLead, NOW), 130) // 8:20 to 10:30
    assert.equal(minutesWaiting(studioMove, NOW), null) // waiting on the customer, not the owner
  })

  test("a lead that arrives at night gets its first text at 8 AM", () => {
    const night: Lead = { ...tvLead, id: "lead-n", status: "new", receivedAt: "2026-12-14T23:40:00-07:00", autoReplySentAt: undefined }
    const replied = done(sendAutoReply(night, business))
    assert.equal(replied.status, "auto_replied")
    assert.equal(replied.autoReplySentAt, "2026-12-15T15:00:00.000Z") // 8:00 AM at UTC-7
    assert.equal(sendAutoReply(replied, business).ok, false)
  })

  test("photos arriving makes a lead ready to quote; a closed lead can't reopen", () => {
    const ready = done(detailsArrived(studioMove, 3))
    assert.equal(ready.status, "ready_to_quote")
    assert.equal(ready.photoCount, 3)
    const lost = done(markLost(ready))
    assert.equal(detailsArrived(lost, 1).ok, false)
  })
})

describe("quote builder", () => {
  test("a handyman quote is built only from the owner's price list", () => {
    let quote = done(startQuote(tvLead, "q-new", priceList, business, NOW))
    assert.equal(quote.status, "draft")
    assert.deepEqual(quote.lines, [])

    quote = done(addLine(quote, item("pl-tv")))
    quote = done(addLine(quote, item("pl-shelf")))
    quote = done(addLine(quote, item("pl-shelf"))) // a second tap adds one more
    quote = done(addLine(quote, item("pl-trip")))
    assert.equal(quoteTotalCents(quote, business), 12000 + 2 * 3000 + 2500)

    quote = done(setQuantity(quote, "pl-trip", 0))
    assert.equal(quote.lines.length, 2, "zero takes the line off")
    assert.equal(setQuantity(quote, "pl-tv", 1.5).ok, false)
  })

  test("a quote can't be written before the photos are in", () => {
    assert.equal(startQuote(studioMove, "q-x", priceList, business, NOW).ok, false)
  })

  test("a moving quote starts with the truck fee and the minimum hours", () => {
    const ready = done(detailsArrived(studioMove, 0))
    let quote = done(startQuote(ready, "q-move", priceList, business, NOW))
    assert.deepEqual(quote.lines.map((line) => line.priceListItemId), ["pl-truck"])
    assert.deepEqual(quote.moveEstimate, { movers: 2, estimatedHours: 3, rooms: [] })

    quote = done(setMoveEstimate(quote, { movers: 2, estimatedHours: 3.5, rooms: [" Studio: bed, desk ", ""] }))
    assert.deepEqual(quote.moveEstimate?.rooms, ["Studio: bed, desk"])
    assert.equal(quoteTotalCents(quote, business), 9500 + 3.5 * 2 * 6500)
    assert.equal(setMoveEstimate(quote, { movers: 2, estimatedHours: 3.2, rooms: [] }).ok, false)
  })

  test("sending is refused until the quote has work and a time, then the quote locks", () => {
    let quote = done(startQuote(tvLead, "q-send", priceList, business, NOW))
    assert.deepEqual(quoteProblems(quote, business), ["Add at least one item", "Pick a time to offer", "The total is $0"])
    const early = sendQuote(quote, tvLead, business, NOW)
    assert.equal(early.ok, false)

    quote = done(addLine(quote, item("pl-tv")))
    quote = done(setEarliestSlot(quote, "2026-12-15T09:00:00-07:00"))
    const sent = done(sendQuote(quote, tvLead, business, NOW))
    assert.equal(sent.quote.status, "sent")
    assert.equal(sent.lead.status, "quoted")
    assert.equal(addLine(sent.quote, item("pl-shelf")).ok, false, "a sent quote can't change")
  })

  test("the quote text names the customer, the business, the total and the link", () => {
    assert.equal(
      quoteMessage("Aisha", business, 18000, "https://example.test/q/q-1"),
      "Hi Aisha, here's your quote from Maple Home Crew: $180.00. See it and book here: https://example.test/q/q-1",
    )
  })
})

describe("the customer's quote link", () => {
  const sentMove = find(quotes, "quote-202")
  const marcoLead = find(leads, "lead-102")

  test("approving books a job at the offered time with a checklist from the quote", () => {
    const result = done(
      approveQuote(sentMove, marcoLead, { id: "job-new", customerAddress: "410 Cedar St, unit 3", crewMemberIds: ["crew-ana", "crew-leo"] }, NOW),
    )
    assert.equal(result.quote.status, "approved")
    assert.equal(result.lead.status, "won")
    assert.equal(result.job.status, "booked")
    assert.equal(result.job.scheduledStart, sentMove.earliestSlot)
    assert.equal(result.job.checklist[0].label, "Damage check with customer")
    assert.equal(approveQuote(result.quote, result.lead, { id: "j2", customerAddress: "", crewMemberIds: [] }, NOW).ok, false)
  })

  test("a handyman checklist has one item per line of work, without the trip charge", () => {
    assert.deepEqual(
      checklistFromQuote(find(quotes, "quote-201")).map((entry) => entry.label),
      ["Rehang sticking door", "Hang 2 shelves (2)"],
    )
  })

  test("saying no closes the lead as lost", () => {
    const result = done(declineQuote(sentMove, marcoLead))
    assert.equal(result.quote.status, "declined")
    assert.equal(result.lead.status, "lost")
  })
})
