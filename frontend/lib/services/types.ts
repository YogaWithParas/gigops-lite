// The data shapes for GigOps as an app for handyman and moving teams.
//
// One small business (the owner and their crew) gets work like this:
//   a lead comes in -> the owner sends a quote -> the customer approves it
//   -> it becomes a job -> the crew does the job -> the customer signs and pays.
//
// Each step below has its own type. Money is always stored in whole cents
// (an integer), so $175.50 is 17550. That avoids rounding errors with decimals.
// Times are ISO 8601 strings with a time zone offset, like "2026-12-14T09:00:00-08:00".

export type Trade = "handyman" | "moving"

// ---------- The business and its people ----------

export interface Business {
  id: string
  name: string
  trades: Trade[]
  timezone: string // an IANA name, like "America/Vancouver"
  // Automatic texts only go out inside working hours. Hours are 0 to 23 in the
  // business's own time zone; a reply to a lead at 2 AM waits until startHour.
  workingHours: { startHour: number; endHour: number }
  // Movers charge by the hour with a minimum number of hours per job.
  moving: { hourlyRatePerMoverCents: number; minimumHours: number }
}

export type CrewRole = "owner" | "crew"

export interface CrewMember {
  id: string
  businessId: string
  name: string
  role: CrewRole
  phone: string
  hourlyPayCents: number // what the business pays this person per hour
}

export interface Customer {
  id: string
  businessId: string
  name: string
  phone: string
  email?: string
  address: string
}

// ---------- Step 1: a lead comes in ----------

// Where the lead came from. Every source lands in the same inbox.
export type LeadSource = "missed_call" | "text" | "web_form" | "thumbtack"

export type LeadStatus =
  | "new" // just arrived, nobody has answered yet
  | "auto_replied" // GigOps sent the automatic first text
  | "waiting_for_photos" // asked the customer for photos or an item list
  | "ready_to_quote" // photos or details are in; the owner can quote
  | "quoted" // a quote was sent
  | "won" // the customer approved the quote, so it became a job
  | "lost" // the customer said no, or went quiet

export interface Lead {
  id: string
  businessId: string
  customerId: string
  source: LeadSource
  trade: Trade
  summary: string // a few words on what they want, like "Door and 2 shelves"
  status: LeadStatus
  receivedAt: string
  autoReplySentAt?: string
  photoCount: number
}

// ---------- Step 2: the owner sends a quote ----------

// The owner's own price list. The AI quote helper (a later round) may only use
// prices from this list, so it can never invent a price the owner never set.
export interface PriceListItem {
  id: string
  businessId: string
  trade: Trade
  name: string
  unit: "each" | "hour" | "visit"
  priceCents: number
}

export interface QuoteLine {
  priceListItemId: string
  description: string
  quantity: number
  unitPriceCents: number
}

// Movers don't price item by item. They estimate hours for a crew and a truck.
export interface MoveEstimate {
  movers: number
  estimatedHours: number
  rooms: string[] // a short inventory, like "Bedroom: bed, dresser"
}

export type QuoteStatus = "draft" | "sent" | "approved" | "declined"

export interface Quote {
  id: string
  leadId: string
  businessId: string
  status: QuoteStatus
  lines: QuoteLine[] // handyman quotes
  moveEstimate?: MoveEstimate // moving quotes
  createdAt: string
  sentAt?: string
  approvedAt?: string
  earliestSlot?: string // the first time offered to the customer
}

// ---------- Steps 3 to 6: the job and the visit ----------

export type JobStatus =
  | "booked" // approved and on the calendar
  | "on_the_way" // a crew member tapped On my way
  | "in_progress" // checked in on site
  | "finished" // work done, waiting for signature and payment
  | "paid"

// Extra work found on site. It needs the customer's okay before it is done,
// so nobody argues about the bill at the end.
export interface ExtraWork {
  id: string
  description: string
  priceCents: number
  approvedByCustomerAt?: string
}

export interface ChecklistItem {
  id: string
  label: string
  done: boolean
}

// What the crew is doing for each block of time. Movers bill pack, load,
// drive and unload; breaks are tracked so they are never billed.
export type TimeActivity = "work" | "pack" | "load" | "drive" | "unload" | "break"

export interface TimeEntry {
  crewMemberId: string
  activity: TimeActivity
  startedAt: string
  endedAt?: string // missing while the clock is still running
}

export type PhotoKind = "before" | "after" | "existing_damage"

export interface JobPhoto {
  id: string
  kind: PhotoKind
  caption: string
  takenAt: string
}

export interface Job {
  id: string
  businessId: string
  quoteId: string
  customerId: string
  trade: Trade
  title: string
  address: string
  status: JobStatus
  scheduledStart: string
  crewMemberIds: string[]
  checklist: ChecklistItem[]
  extraWork: ExtraWork[]
  timeEntries: TimeEntry[]
  photos: JobPhoto[]
  checkedInAt?: string
  customerSignedAt?: string
  paidAt?: string
}
