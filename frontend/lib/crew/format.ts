// Small display helpers for the crew screens. All times show on the
// business's own clock, whatever time zone the phone is set to.

import { business } from "@/lib/services/sample-data"

export function formatCents(cents: number): string {
  return new Intl.NumberFormat("en-CA", { style: "currency", currency: "CAD" }).format(cents / 100)
}

export function formatTime(iso: string): string {
  return new Intl.DateTimeFormat("en-US", { timeZone: business.timezone, hour: "numeric", minute: "2-digit" }).format(
    new Date(iso),
  )
}

export function formatDay(iso: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: business.timezone,
    weekday: "long",
    month: "long",
    day: "numeric",
  }).format(new Date(iso))
}

// 72 -> "1 h 12 min", 45 -> "45 min"
export function formatMinutes(minutes: number): string {
  const whole = Math.floor(minutes)
  const hours = Math.floor(whole / 60)
  const rest = whole % 60
  if (hours === 0) return `${rest} min`
  return rest === 0 ? `${hours} h` : `${hours} h ${rest} min`
}

// "$40" or "40.50" typed by the crew -> 4000 or 4050 cents. Returns NaN if it
// isn't a price.
export function parseDollars(text: string): number {
  const cleaned = text.replace(/[$,\s]/g, "")
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return Number.NaN
  return Math.round(Number(cleaned) * 100)
}

// "Tue, Dec 15, 9:00 AM" on the business's clock.
export function formatDayTime(iso: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: business.timezone,
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(iso))
}

// 130 -> "2 h 10 min ago" style wait, shortened for a card.
export function formatWait(minutes: number): string {
  if (minutes < 1) return "just now"
  return `${formatMinutes(minutes)} ago`
}
