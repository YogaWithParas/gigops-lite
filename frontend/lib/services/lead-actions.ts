// What the owner (and the customer, on their quote link) can do to leads and
// quotes, one tap at a time.
//
// Same pattern as job-actions.ts: every function is pure, the clock is passed
// in as `now`, and a tap that isn't allowed returns a plain sentence saying why.
// Value imports use the .ts extension so Node's test runner can load this file.

import { autoReplySendTime, canMoveLead, quoteTotalCents } from "./rules.ts"
import type {
  Business,
  ChecklistItem,
  Job,
  Lead,
  LeadStatus,
  MoveEstimate,
  PriceListItem,
  Quote,
  QuoteLine,
} from "./types"

export type Result<T> = { ok: true; value: T } | { ok: false; reason: string }

function ok<T>(value: T): Result<T> {
  return { ok: true, value }
}

function refuse<T>(reason: string): Result<T> {
  return { ok: false, reason }
}

// ---------- The leads inbox ----------

// How long a lead has waited for the owner, in whole minutes. Only leads that
// need the owner (new, or photos in and ready to quote) are "waiting".
export function minutesWaiting(lead: Lead, now: string): number | null {
  if (lead.status !== "new" && lead.status !== "ready_to_quote") return null
  return Math.max(0, Math.floor((Date.parse(now) - Date.parse(lead.receivedAt)) / 60000))
}

export function needsOwner(lead: Lead): boolean {
  return lead.status === "new" || lead.status === "ready_to_quote"
}

function moveLead(lead: Lead, to: LeadStatus, why: string): Result<Lead> {
  if (!canMoveLead(lead.status, to)) return refuse(why)
  return ok({ ...lead, status: to })
}

// The automatic first text. It goes now inside working hours, or waits for
// opening time. Either way the lead records when it was (or will be) sent.
export function sendAutoReply(lead: Lead, business: Business): Result<Lead> {
  if (lead.status !== "new") return refuse("The first text already went out.")
  return ok({ ...lead, status: "auto_replied", autoReplySentAt: autoReplySendTime(lead.receivedAt, business) })
}

export function askForPhotos(lead: Lead): Result<Lead> {
  return moveLead(lead, "waiting_for_photos", "This lead is past asking for photos.")
}

// The customer sent photos or an item list, so the owner can quote.
export function detailsArrived(lead: Lead, photos: number): Result<Lead> {
  const moved = moveLead(lead, "ready_to_quote", "This lead is past waiting for details.")
  if (!moved.ok) return moved
  return ok({ ...moved.value, photoCount: lead.photoCount + Math.max(0, photos) })
}

export function markLost(lead: Lead): Result<Lead> {
  return moveLead(lead, "lost", "This lead is already closed.")
}

// ---------- The quote builder ----------

// A fresh draft for a lead that's ready to quote. Moves start with a truck
// fee and a 2-mover, minimum-hours estimate the owner then adjusts.
export function startQuote(lead: Lead, id: string, priceList: PriceListItem[], business: Business, now: string): Result<Quote> {
  if (lead.status !== "ready_to_quote") return refuse("Quote once the photos or item list are in.")
  const truck = priceList.find((item) => item.trade === "moving" && item.unit === "visit")
  const lines: QuoteLine[] =
    lead.trade === "moving" && truck
      ? [{ priceListItemId: truck.id, description: truck.name, quantity: 1, unitPriceCents: truck.priceCents }]
      : []
  const moveEstimate: MoveEstimate | undefined =
    lead.trade === "moving" ? { movers: 2, estimatedHours: business.moving.minimumHours, rooms: [] } : undefined
  return ok({ id, leadId: lead.id, businessId: lead.businessId, status: "draft", lines, moveEstimate, createdAt: now })
}

function editable(quote: Quote): string | null {
  return quote.status === "draft" ? null : "This quote was already sent, so it can't be changed."
}

// Add a line from the owner's price list. Tapping an item that's already on
// the quote adds one more of it. Prices only ever come from the price list.
export function addLine(quote: Quote, item: PriceListItem): Result<Quote> {
  const locked = editable(quote)
  if (locked) return refuse(locked)
  if (quote.lines.some((line) => line.priceListItemId === item.id)) return setQuantity(quote, item.id, lineQuantity(quote, item.id) + 1)
  return ok({
    ...quote,
    lines: [...quote.lines, { priceListItemId: item.id, description: item.name, quantity: 1, unitPriceCents: item.priceCents }],
  })
}

function lineQuantity(quote: Quote, priceListItemId: string): number {
  return quote.lines.find((line) => line.priceListItemId === priceListItemId)?.quantity ?? 0
}

// Set how many of a line. Zero takes the line off.
export function setQuantity(quote: Quote, priceListItemId: string, quantity: number): Result<Quote> {
  const locked = editable(quote)
  if (locked) return refuse(locked)
  if (!Number.isInteger(quantity) || quantity < 0 || quantity > 99) return refuse("Use a whole number from 0 to 99.")
  if (!quote.lines.some((line) => line.priceListItemId === priceListItemId)) return refuse("That item isn't on the quote.")
  const lines =
    quantity === 0
      ? quote.lines.filter((line) => line.priceListItemId !== priceListItemId)
      : quote.lines.map((line) => (line.priceListItemId === priceListItemId ? { ...line, quantity } : line))
  return ok({ ...quote, lines })
}

// For moves: how many movers, how many hours, and the rooms and big items.
export function setMoveEstimate(quote: Quote, estimate: MoveEstimate): Result<Quote> {
  const locked = editable(quote)
  if (locked) return refuse(locked)
  if (!quote.moveEstimate) return refuse("Only a moving quote has an estimate.")
  if (!Number.isInteger(estimate.movers) || estimate.movers < 1 || estimate.movers > 6) return refuse("Use 1 to 6 movers.")
  if (estimate.estimatedHours <= 0 || estimate.estimatedHours > 16 || (estimate.estimatedHours * 2) % 1 !== 0) {
    return refuse("Use hours in half-hour steps, up to 16.")
  }
  const rooms = estimate.rooms.map((room) => room.trim()).filter(Boolean)
  return ok({ ...quote, moveEstimate: { ...estimate, rooms } })
}

export function setEarliestSlot(quote: Quote, slot: string): Result<Quote> {
  const locked = editable(quote)
  if (locked) return refuse(locked)
  if (Number.isNaN(Date.parse(slot))) return refuse("Pick a time for the visit.")
  return ok({ ...quote, earliestSlot: slot })
}

// What has to be there before a quote can go out.
export function quoteProblems(quote: Quote, business: Business): string[] {
  const problems: string[] = []
  const hasWork = quote.moveEstimate ? quote.moveEstimate.rooms.length > 0 : quote.lines.length > 0
  if (!hasWork) problems.push(quote.moveEstimate ? "List at least one room or big item" : "Add at least one item")
  if (!quote.earliestSlot) problems.push("Pick a time to offer")
  if (quoteTotalCents(quote, business) <= 0) problems.push("The total is $0")
  return problems
}

// Send the quote: the quote is locked and the lead becomes "quoted".
export function sendQuote(quote: Quote, lead: Lead, business: Business, now: string): Result<{ quote: Quote; lead: Lead }> {
  if (quote.status !== "draft") return refuse("This quote was already sent.")
  if (quote.leadId !== lead.id) return refuse("This quote belongs to another lead.")
  const problems = quoteProblems(quote, business)
  if (problems.length > 0) return refuse(`Before sending: ${problems.join(", ").toLowerCase()}.`)
  const moved = moveLead(lead, "quoted", "This lead isn't ready for a quote.")
  if (!moved.ok) return moved
  return ok({ quote: { ...quote, status: "sent", sentAt: now }, lead: moved.value })
}

// The text that carries the customer's quote link.
export function quoteMessage(firstName: string, business: Business, totalCents: number, link: string): string {
  const total = new Intl.NumberFormat("en-CA", { style: "currency", currency: "CAD" }).format(totalCents / 100)
  return `Hi ${firstName}, here's your quote from ${business.name}: ${total}. See it and book here: ${link}`
}

// ---------- The customer's quote link ----------

// A job's checklist comes from the quote: one item per line of work (the trip
// charge and truck fee aren't work to tick off). Moves get the standard steps,
// starting with the damage check on arrival.
export function checklistFromQuote(quote: Quote): ChecklistItem[] {
  if (quote.moveEstimate) {
    return [
      { id: "m1", label: "Damage check with customer", done: false },
      { id: "m2", label: "Load truck", done: false },
      { id: "m3", label: "Unload and place furniture", done: false },
    ]
  }
  return quote.lines
    .filter((line) => !/trip|truck/i.test(line.description))
    .map((line, index) => ({
      id: `w${index + 1}`,
      label: line.quantity > 1 ? `${line.description} (${line.quantity})` : line.description,
      done: false,
    }))
}

// The customer taps Approve and book: the quote is approved, the lead is won,
// and a booked job lands on the crew's day at the offered time.
export function approveQuote(
  quote: Quote,
  lead: Lead,
  job: { id: string; customerAddress: string; crewMemberIds: string[] },
  now: string,
): Result<{ quote: Quote; lead: Lead; job: Job }> {
  if (quote.status === "approved") return refuse("You already approved this quote. See you then!")
  if (quote.status !== "sent") return refuse("This quote isn't open any more.")
  if (!quote.earliestSlot) return refuse("This quote has no time yet. The business will text you one.")
  const moved = moveLead(lead, "won", "This quote isn't open any more.")
  if (!moved.ok) return moved
  return ok({
    quote: { ...quote, status: "approved", approvedAt: now },
    lead: moved.value,
    job: {
      id: job.id,
      businessId: quote.businessId,
      quoteId: quote.id,
      customerId: lead.customerId,
      trade: lead.trade,
      title: lead.summary,
      address: job.customerAddress,
      status: "booked",
      scheduledStart: quote.earliestSlot,
      crewMemberIds: job.crewMemberIds,
      checklist: checklistFromQuote(quote),
      extraWork: [],
      timeEntries: [],
      photos: [],
    },
  })
}

export function declineQuote(quote: Quote, lead: Lead): Result<{ quote: Quote; lead: Lead }> {
  if (quote.status !== "sent") return refuse("This quote isn't open any more.")
  const moved = moveLead(lead, "lost", "This quote isn't open any more.")
  if (!moved.ok) return moved
  return ok({ quote: { ...quote, status: "declined" }, lead: moved.value })
}
