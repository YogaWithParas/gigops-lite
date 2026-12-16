// Made-up sample data for one small business that does handyman jobs and
// small moves. Every name, phone number, address and price here is invented
// for the demo. Real data moves into a database in a later round.

import type {
  Business,
  CrewMember,
  Customer,
  Job,
  Lead,
  PriceListItem,
  Quote,
} from "./types"

export const business: Business = {
  id: "biz-maple",
  name: "Maple Home Crew",
  trades: ["handyman", "moving"],
  timezone: "America/Vancouver",
  workingHours: { startHour: 8, endHour: 19 },
  moving: { hourlyRatePerMoverCents: 6500, minimumHours: 3 },
}

export const crew: CrewMember[] = [
  { id: "crew-sam", businessId: "biz-maple", name: "Sam Rivera", role: "owner", phone: "555-0100", hourlyPayCents: 0 },
  { id: "crew-ravi", businessId: "biz-maple", name: "Ravi Singh", role: "crew", phone: "555-0101", hourlyPayCents: 2800 },
  { id: "crew-ana", businessId: "biz-maple", name: "Ana Costa", role: "crew", phone: "555-0102", hourlyPayCents: 2600 },
  { id: "crew-leo", businessId: "biz-maple", name: "Leo Park", role: "crew", phone: "555-0103", hourlyPayCents: 2600 },
]

export const customers: Customer[] = [
  { id: "cus-priya", businessId: "biz-maple", name: "Priya K.", phone: "555-0201", address: "22 Birch Rd" },
  { id: "cus-marco", businessId: "biz-maple", name: "Marco D.", phone: "555-0202", address: "410 Cedar St, unit 3" },
  { id: "cus-jen", businessId: "biz-maple", name: "Jen L.", phone: "555-0203", address: "9 Spruce Ln" },
  { id: "cus-tom", businessId: "biz-maple", name: "Tom W.", phone: "555-0204", address: "77 Alder Ave" },
  { id: "cus-aisha", businessId: "biz-maple", name: "Aisha N.", phone: "555-0205", address: "15 Willow Ct" },
  { id: "cus-omar", businessId: "biz-maple", name: "Omar F.", phone: "555-0206", address: "301 Fir St" },
  { id: "cus-lena", businessId: "biz-maple", name: "Lena B.", phone: "555-0207", address: "58 Hemlock Dr" },
  // No lead yet: the "a missed call comes in" demo button uses this customer.
  { id: "cus-dana", businessId: "biz-maple", name: "Dana R.", phone: "555-0208", address: "12 Poplar Pl" },
]

export const priceList: PriceListItem[] = [
  { id: "pl-door", businessId: "biz-maple", trade: "handyman", name: "Rehang a sticking door", unit: "each", priceCents: 9000 },
  { id: "pl-shelf", businessId: "biz-maple", trade: "handyman", name: "Hang a shelf", unit: "each", priceCents: 3000 },
  { id: "pl-tv", businessId: "biz-maple", trade: "handyman", name: "Mount a TV", unit: "each", priceCents: 12000 },
  { id: "pl-tap", businessId: "biz-maple", trade: "handyman", name: "Replace a kitchen tap", unit: "each", priceCents: 11000 },
  { id: "pl-hour", businessId: "biz-maple", trade: "handyman", name: "General labour", unit: "hour", priceCents: 7500 },
  { id: "pl-trip", businessId: "biz-maple", trade: "handyman", name: "Trip charge", unit: "visit", priceCents: 2500 },
  { id: "pl-truck", businessId: "biz-maple", trade: "moving", name: "Truck fee", unit: "visit", priceCents: 9500 },
]

// Monday, December 14, 2026 is the demo's "today". British Columbia stays on
// UTC-7 all year from 2026 (time zone data 2026e), so every time here is -07:00.
export const leads: Lead[] = [
  {
    id: "lead-101",
    businessId: "biz-maple",
    customerId: "cus-tom",
    source: "missed_call",
    trade: "handyman",
    summary: "Leaky kitchen tap",
    status: "auto_replied",
    receivedAt: "2026-12-14T10:41:00-07:00",
    autoReplySentAt: "2026-12-14T10:41:30-07:00",
    photoCount: 0,
  },
  {
    id: "lead-102",
    businessId: "biz-maple",
    customerId: "cus-marco",
    source: "thumbtack",
    trade: "moving",
    summary: "Move a 2-bed apartment on Jan 4",
    status: "quoted",
    receivedAt: "2026-12-13T16:05:00-07:00",
    autoReplySentAt: "2026-12-13T16:05:40-07:00",
    photoCount: 0,
  },
  {
    id: "lead-103",
    businessId: "biz-maple",
    customerId: "cus-aisha",
    source: "web_form",
    trade: "handyman",
    summary: "Mount a TV and hang 2 shelves",
    status: "ready_to_quote",
    receivedAt: "2026-12-14T08:20:00-07:00",
    autoReplySentAt: "2026-12-14T08:20:30-07:00",
    photoCount: 2,
  },
  {
    // Came in late at night, so the automatic text waited until 8 AM.
    id: "lead-104",
    businessId: "biz-maple",
    customerId: "cus-omar",
    source: "text",
    trade: "moving",
    summary: "Studio move, this Saturday",
    status: "waiting_for_photos",
    receivedAt: "2026-12-13T23:10:00-07:00",
    autoReplySentAt: "2026-12-14T08:00:00-07:00",
    photoCount: 0,
  },
  {
    id: "lead-105",
    businessId: "biz-maple",
    customerId: "cus-priya",
    source: "web_form",
    trade: "handyman",
    summary: "Door and 2 shelves",
    status: "won",
    receivedAt: "2026-12-10T12:00:00-07:00",
    autoReplySentAt: "2026-12-10T12:00:30-07:00",
    photoCount: 2,
  },
  {
    id: "lead-106",
    businessId: "biz-maple",
    customerId: "cus-jen",
    source: "missed_call",
    trade: "moving",
    summary: "1-bed move across town",
    status: "won",
    receivedAt: "2026-12-08T09:15:00-07:00",
    autoReplySentAt: "2026-12-08T09:15:30-07:00",
    photoCount: 0,
  },
  {
    id: "lead-107",
    businessId: "biz-maple",
    customerId: "cus-lena",
    source: "text",
    trade: "handyman",
    summary: "New kitchen tap",
    status: "won",
    receivedAt: "2026-12-11T18:30:00-07:00",
    autoReplySentAt: "2026-12-11T18:30:30-07:00",
    photoCount: 1,
  },
]

export const quotes: Quote[] = [
  {
    id: "quote-201",
    leadId: "lead-105",
    businessId: "biz-maple",
    status: "approved",
    lines: [
      { priceListItemId: "pl-door", description: "Rehang sticking door", quantity: 1, unitPriceCents: 9000 },
      { priceListItemId: "pl-shelf", description: "Hang 2 shelves", quantity: 2, unitPriceCents: 3000 },
      { priceListItemId: "pl-trip", description: "Trip charge", quantity: 1, unitPriceCents: 2500 },
    ],
    createdAt: "2026-12-10T13:30:00-07:00",
    sentAt: "2026-12-10T13:35:00-07:00",
    approvedAt: "2026-12-10T15:02:00-07:00",
    earliestSlot: "2026-12-14T09:00:00-07:00",
  },
  {
    id: "quote-202",
    leadId: "lead-102",
    businessId: "biz-maple",
    status: "sent",
    lines: [{ priceListItemId: "pl-truck", description: "Truck fee", quantity: 1, unitPriceCents: 9500 }],
    moveEstimate: {
      movers: 2,
      estimatedHours: 4,
      rooms: ["Bedroom 1: queen bed, dresser", "Bedroom 2: desk, bookshelf", "Living room: sofa, TV stand"],
    },
    createdAt: "2026-12-13T17:00:00-07:00",
    sentAt: "2026-12-13T17:10:00-07:00",
    earliestSlot: "2027-01-04T08:30:00-07:00",
  },
  {
    id: "quote-203",
    leadId: "lead-106",
    businessId: "biz-maple",
    status: "approved",
    lines: [{ priceListItemId: "pl-truck", description: "Truck fee", quantity: 1, unitPriceCents: 9500 }],
    moveEstimate: { movers: 2, estimatedHours: 3, rooms: ["Bedroom: bed, dresser", "Living room: sofa, shelves"] },
    createdAt: "2026-12-08T10:00:00-07:00",
    sentAt: "2026-12-08T10:05:00-07:00",
    approvedAt: "2026-12-08T11:20:00-07:00",
    earliestSlot: "2026-12-14T13:00:00-07:00",
  },
  {
    id: "quote-204",
    leadId: "lead-107",
    businessId: "biz-maple",
    status: "approved",
    lines: [
      { priceListItemId: "pl-tap", description: "Replace kitchen tap", quantity: 1, unitPriceCents: 11000 },
      { priceListItemId: "pl-trip", description: "Trip charge", quantity: 1, unitPriceCents: 2500 },
    ],
    createdAt: "2026-12-12T09:00:00-07:00",
    sentAt: "2026-12-12T09:05:00-07:00",
    approvedAt: "2026-12-12T11:40:00-07:00",
    earliestSlot: "2026-12-14T14:00:00-07:00",
  },
]

export const jobs: Job[] = [
  {
    // The handyman job from the sketch: in progress, with approved extra work.
    id: "job-301",
    businessId: "biz-maple",
    quoteId: "quote-201",
    customerId: "cus-priya",
    trade: "handyman",
    title: "Door and shelves",
    address: "22 Birch Rd",
    status: "in_progress",
    scheduledStart: "2026-12-14T09:00:00-07:00",
    crewMemberIds: ["crew-ravi"],
    checklist: [
      { id: "c1", label: "Rehang door", done: true },
      { id: "c2", label: "Shelf 1", done: true },
      { id: "c3", label: "Shelf 2", done: false },
    ],
    extraWork: [
      { id: "x1", description: "Fix loose hinge", priceCents: 3000, approvedByCustomerAt: "2026-12-14T09:31:00-07:00" },
    ],
    timeEntries: [{ crewMemberId: "crew-ravi", activity: "work", startedAt: "2026-12-14T09:04:00-07:00" }],
    photos: [
      { id: "p1", kind: "before", caption: "Door before", takenAt: "2026-12-14T09:05:00-07:00" },
      { id: "p2", kind: "before", caption: "Wall before", takenAt: "2026-12-14T09:06:00-07:00" },
    ],
    checkedInAt: "2026-12-14T09:04:00-07:00",
  },
  {
    // A finished move with a break that is not billed.
    id: "job-302",
    businessId: "biz-maple",
    quoteId: "quote-203",
    customerId: "cus-jen",
    trade: "moving",
    title: "1-bed move across town",
    address: "9 Spruce Ln",
    status: "finished",
    scheduledStart: "2026-12-14T13:00:00-07:00",
    crewMemberIds: ["crew-ana", "crew-leo"],
    checklist: [
      { id: "m1", label: "Damage check with customer", done: true },
      { id: "m2", label: "Load truck", done: true },
      { id: "m3", label: "Unload and place furniture", done: true },
    ],
    extraWork: [],
    timeEntries: [
      { crewMemberId: "crew-ana", activity: "load", startedAt: "2026-12-14T13:00:00-07:00", endedAt: "2026-12-14T14:10:00-07:00" },
      { crewMemberId: "crew-ana", activity: "drive", startedAt: "2026-12-14T14:10:00-07:00", endedAt: "2026-12-14T14:40:00-07:00" },
      { crewMemberId: "crew-ana", activity: "break", startedAt: "2026-12-14T14:40:00-07:00", endedAt: "2026-12-14T15:00:00-07:00" },
      { crewMemberId: "crew-ana", activity: "unload", startedAt: "2026-12-14T15:00:00-07:00", endedAt: "2026-12-14T16:20:00-07:00" },
      { crewMemberId: "crew-leo", activity: "load", startedAt: "2026-12-14T13:00:00-07:00", endedAt: "2026-12-14T14:10:00-07:00" },
      { crewMemberId: "crew-leo", activity: "drive", startedAt: "2026-12-14T14:10:00-07:00", endedAt: "2026-12-14T14:40:00-07:00" },
      { crewMemberId: "crew-leo", activity: "break", startedAt: "2026-12-14T14:40:00-07:00", endedAt: "2026-12-14T15:00:00-07:00" },
      { crewMemberId: "crew-leo", activity: "unload", startedAt: "2026-12-14T15:00:00-07:00", endedAt: "2026-12-14T16:20:00-07:00" },
    ],
    photos: [
      { id: "p3", kind: "existing_damage", caption: "Scratch on dresser top", takenAt: "2026-12-14T13:02:00-07:00" },
      { id: "p4", kind: "existing_damage", caption: "Dent in hallway wall", takenAt: "2026-12-14T13:03:00-07:00" },
    ],
    checkedInAt: "2026-12-14T13:00:00-07:00",
  },
  {
    // Ravi's second job of the day, not started yet.
    id: "job-303",
    businessId: "biz-maple",
    quoteId: "quote-204",
    customerId: "cus-lena",
    trade: "handyman",
    title: "New kitchen tap",
    address: "58 Hemlock Dr",
    status: "booked",
    scheduledStart: "2026-12-14T14:00:00-07:00",
    crewMemberIds: ["crew-ravi"],
    checklist: [
      { id: "t1", label: "Shut off the water", done: false },
      { id: "t2", label: "Swap the tap", done: false },
      { id: "t3", label: "Check for leaks", done: false },
    ],
    extraWork: [],
    timeEntries: [],
    photos: [],
  },
]
