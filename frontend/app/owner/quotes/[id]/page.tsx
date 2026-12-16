"use client"

import Link from "next/link"
import { useParams } from "next/navigation"
import { useEffect, useState } from "react"
import { Check, ChevronLeft, Copy, Minus, Plus, Send } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { useDemoStore, type DemoChange } from "@/lib/demo/demo-store"
import { formatCents, formatDayTime } from "@/lib/crew/format"
import {
  addLine,
  quoteMessage,
  quoteProblems,
  sendQuote,
  setEarliestSlot,
  setMoveEstimate,
  setQuantity,
  type Result,
} from "@/lib/services/lead-actions"
import { lineTotalCents, moveEstimateCents, quoteTotalCents } from "@/lib/services/rules"
import { business, customers, priceList } from "@/lib/services/sample-data"
import type { Quote } from "@/lib/services/types"
import { cn } from "@/lib/utils"

// Times the owner can offer: 9 AM and 1 PM on each of the next three days,
// on the business's clock. Real calendar checks come with the database.
function slotOptions(nowIso: string): string[] {
  const today = new Intl.DateTimeFormat("en-CA", {
    timeZone: business.timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(nowIso))
  const base = Date.parse(`${today}T00:00:00Z`)
  const slots: string[] = []
  for (let day = 1; day <= 3; day++) {
    const date = new Date(base + day * 86_400_000).toISOString().slice(0, 10)
    // BC stays on UTC-7 all year from 2026, so -07:00 is right in every month.
    for (const hour of ["09:00", "13:00"]) slots.push(`${date}T${hour}:00-07:00`)
  }
  return slots
}

function Stepper({
  label,
  value,
  display,
  onChange,
  step,
  disabled,
}: {
  label: string
  value: number
  display: string
  onChange: (next: number) => void
  step: number
  disabled?: boolean
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="text-sm text-foreground">{label}</span>
      <div className="flex items-center gap-2">
        <Button variant="outline" size="icon" className="size-10 rounded-full" disabled={disabled} onClick={() => onChange(value - step)} aria-label={`Less: ${label}`}>
          <Minus className="size-4" aria-hidden="true" />
        </Button>
        <span className="w-16 text-center text-sm font-semibold tabular-nums text-foreground">{display}</span>
        <Button variant="outline" size="icon" className="size-10 rounded-full" disabled={disabled} onClick={() => onChange(value + step)} aria-label={`More: ${label}`}>
          <Plus className="size-4" aria-hidden="true" />
        </Button>
      </div>
    </div>
  )
}

// The quote builder: tap items from your own price list (or set movers and
// hours for a move), pick a time to offer, and send. The total updates as you go.
export default function OwnerQuotePage() {
  const params = useParams<{ id: string }>()
  const { leads, quotes, now, change } = useDemoStore()
  const [error, setError] = useState("")
  const [copied, setCopied] = useState(false)
  // The page's own address, read after loading so the server and the phone
  // draw the same first screen.
  const [origin, setOrigin] = useState("")
  useEffect(() => setOrigin(window.location.origin), [])
  const quote = quotes.find((item) => item.id === params.id)
  const lead = quote ? leads.find((item) => item.id === quote.leadId) : undefined
  // The rooms box keeps exactly what was typed (blank lines included) while
  // the quote stores the cleaned list. Fill the box once the quote is loaded.
  const [roomsText, setRoomsText] = useState("")
  const [roomsFor, setRoomsFor] = useState<string | null>(null)
  if (quote && roomsFor !== quote.id) {
    setRoomsFor(quote.id)
    setRoomsText(quote.moveEstimate?.rooms.join("\n") ?? "")
  }

  if (!quote || !lead) {
    return (
      <div className="mx-auto w-full max-w-md">
        <p className="rounded-xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          This quote isn&apos;t on the list. <Link className="font-medium text-foreground underline" href="/owner">Back to leads</Link>
        </p>
      </div>
    )
  }

  const customer = customers.find((item) => item.id === lead.customerId)
  const firstName = customer?.name.split(" ")[0] ?? "the customer"
  const isDraft = quote.status === "draft"
  const total = quoteTotalCents(quote, business)
  const problems = quoteProblems(quote, business)
  const tradeItems = priceList.filter((item) => item.trade === lead.trade)
  const link = `${origin}/q/${quote.id}`

  function updateQuote(action: (quote: Quote) => Result<Quote>) {
    const refused = change((data): DemoChange => {
      const current = data.quotes.find((item) => item.id === quote!.id)
      if (!current) return { ok: false, reason: "This quote isn't on the list." }
      const result = action(current)
      if (!result.ok) return result
      return { ok: true, data: { quotes: data.quotes.map((item) => (item.id === current.id ? result.value : item)) } }
    })
    setError(refused ?? "")
  }

  function send() {
    const refused = change((data, at): DemoChange => {
      const currentQuote = data.quotes.find((item) => item.id === quote!.id)
      const currentLead = data.leads.find((item) => item.id === lead!.id)
      if (!currentQuote || !currentLead) return { ok: false, reason: "This quote isn't on the list." }
      const result = sendQuote(currentQuote, currentLead, business, at)
      if (!result.ok) return result
      return {
        ok: true,
        data: {
          quotes: data.quotes.map((item) => (item.id === currentQuote.id ? result.value.quote : item)),
          leads: data.leads.map((item) => (item.id === currentLead.id ? result.value.lead : item)),
        },
      }
    })
    setError(refused ?? "")
  }

  async function copyText(text: string) {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      setError("Couldn't copy on this phone. Press and hold the text to copy it.")
    }
  }

  const estimate = quote.moveEstimate
  const message = quoteMessage(firstName, business, total, link)

  return (
    <div className="mx-auto w-full max-w-md space-y-4 pb-4">
      <Link
        href={`/owner/leads/${lead.id}`}
        className="-ml-2 inline-flex h-10 items-center gap-1 rounded-lg px-2 text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ChevronLeft className="size-4" aria-hidden="true" />
        {customer?.name}
      </Link>

      <header>
        <p className="text-sm text-muted-foreground">{isDraft ? "Draft quote" : quote.status === "sent" ? "Quote sent" : `Quote ${quote.status}`}</p>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">{lead.summary}</h1>
      </header>

      {estimate ? (
        <section className="space-y-3 rounded-2xl border border-border bg-card p-4 shadow-sm">
          <h2 className="font-semibold text-foreground">Crew and hours</h2>
          <Stepper
            label="Movers"
            value={estimate.movers}
            display={`${estimate.movers}`}
            step={1}
            disabled={!isDraft}
            onChange={(movers) => updateQuote((current) => setMoveEstimate(current, { ...current.moveEstimate!, movers }))}
          />
          <Stepper
            label="Hours (estimate)"
            value={estimate.estimatedHours}
            display={`${estimate.estimatedHours} h`}
            step={0.5}
            disabled={!isDraft}
            onChange={(estimatedHours) => updateQuote((current) => setMoveEstimate(current, { ...current.moveEstimate!, estimatedHours }))}
          />
          <p className="text-xs text-muted-foreground">
            {formatCents(business.moving.hourlyRatePerMoverCents)} per mover per hour, {business.moving.minimumHours} hour minimum:{" "}
            <span className="font-medium text-foreground">{formatCents(moveEstimateCents(estimate, business))}</span>
          </p>
          <div>
            <label htmlFor="rooms" className="text-sm font-medium text-foreground">
              Rooms and big items, one per line
            </label>
            <Textarea
              id="rooms"
              className="mt-1 min-h-24"
              placeholder={"Bedroom: bed, dresser\nLiving room: sofa"}
              value={roomsText}
              disabled={!isDraft}
              onChange={(event) => {
                const text = event.target.value
                setRoomsText(text)
                updateQuote((current) => setMoveEstimate(current, { ...current.moveEstimate!, rooms: text.split("\n") }))
              }}
            />
          </div>
        </section>
      ) : null}

      <section className="rounded-2xl border border-border bg-card p-4 shadow-sm">
        <h2 className="mb-2 font-semibold text-foreground">On the quote</h2>
        {quote.lines.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing yet. Tap items from your price list below.</p>
        ) : (
          <ul className="divide-y divide-border">
            {quote.lines.map((line) => (
              <li key={line.priceListItemId} className="flex items-center gap-2 py-2">
                <div className="min-w-0 flex-1">
                  <p className="text-sm text-foreground">{line.description}</p>
                  <p className="text-xs text-muted-foreground tabular-nums">
                    {formatCents(line.unitPriceCents)} each · {formatCents(lineTotalCents(line))}
                  </p>
                </div>
                {isDraft ? (
                  <div className="flex items-center gap-1">
                    <Button
                      variant="outline"
                      size="icon"
                      className="size-9 rounded-full"
                      aria-label={`One less: ${line.description}`}
                      onClick={() => updateQuote((current) => setQuantity(current, line.priceListItemId, line.quantity - 1))}
                    >
                      <Minus className="size-4" aria-hidden="true" />
                    </Button>
                    <span className="w-6 text-center text-sm font-semibold tabular-nums">{line.quantity}</span>
                    <Button
                      variant="outline"
                      size="icon"
                      className="size-9 rounded-full"
                      aria-label={`One more: ${line.description}`}
                      onClick={() => updateQuote((current) => setQuantity(current, line.priceListItemId, line.quantity + 1))}
                    >
                      <Plus className="size-4" aria-hidden="true" />
                    </Button>
                  </div>
                ) : (
                  <span className="text-sm tabular-nums text-muted-foreground">x {line.quantity}</span>
                )}
              </li>
            ))}
          </ul>
        )}

        {isDraft ? (
          <>
            <h3 className="mb-2 mt-4 text-sm font-medium text-muted-foreground">Your price list</h3>
            <div className="flex flex-wrap gap-2">
              {tradeItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => updateQuote((current) => addLine(current, item))}
                  className="flex min-h-11 items-center gap-1.5 rounded-full border border-border bg-background px-3 text-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Plus className="size-3.5" aria-hidden="true" />
                  {item.name}
                  <span className="tabular-nums text-muted-foreground">{formatCents(item.priceCents)}</span>
                </button>
              ))}
            </div>
            <p className="mt-2 text-xs text-muted-foreground">Prices only come from your own list, so a quote never shows a price you didn&apos;t set.</p>
          </>
        ) : null}
      </section>

      <section className="rounded-2xl border border-border bg-card p-4 shadow-sm">
        <h2 className="mb-2 font-semibold text-foreground">Time to offer</h2>
        {isDraft ? (
          <div className="grid grid-cols-2 gap-2" role="group" aria-label="Time to offer">
            {slotOptions(now()).map((slot) => {
              const selected = quote.earliestSlot === slot
              return (
                <button
                  key={slot}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => updateQuote((current) => setEarliestSlot(current, slot))}
                  className={cn(
                    "h-11 rounded-xl border text-sm font-medium",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    selected ? "border-primary bg-primary text-primary-foreground" : "border-border bg-background hover:bg-muted",
                  )}
                >
                  {formatDayTime(slot)}
                </button>
              )
            })}
          </div>
        ) : (
          <p className="text-sm text-foreground">{quote.earliestSlot ? formatDayTime(quote.earliestSlot) : "No time offered"}</p>
        )}
      </section>

      <section className="rounded-2xl border-2 border-foreground/80 bg-card p-4">
        <div className="flex items-center justify-between">
          <span className="font-semibold text-foreground">Total</span>
          <span className="text-2xl font-semibold tabular-nums text-foreground">{formatCents(total)}</span>
        </div>
        <p className="text-xs text-muted-foreground">Before tax. Tax comes with real invoices in a later round.</p>

        {isDraft ? (
          <>
            {problems.length > 0 ? (
              <ul className="mt-3 list-disc pl-5 text-sm text-muted-foreground">
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            ) : null}
            <Button className="mt-3 h-14 w-full rounded-2xl text-base" disabled={problems.length > 0} onClick={send}>
              <Send className="size-5" aria-hidden="true" />
              Send quote to {firstName}
            </Button>
          </>
        ) : null}
      </section>

      {error ? (
        <p role="alert" className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-800">
          {error}
        </p>
      ) : null}

      {quote.status === "sent" ? (
        <section className="space-y-2 rounded-2xl bg-emerald-50 p-4 text-emerald-900">
          <p className="flex items-center gap-1.5 font-semibold">
            <Check className="size-5" aria-hidden="true" />
            Quote sent{quote.sentAt ? ` ${formatDayTime(quote.sentAt)}` : ""}
          </p>
          <p className="text-sm">The text {firstName} gets (real texts start in round 6):</p>
          <p className="rounded-xl bg-white/70 px-3 py-2 text-sm text-foreground">{message}</p>
          <div className="grid grid-cols-2 gap-2">
            <Button variant="outline" className="h-11 rounded-xl" onClick={() => copyText(message)}>
              <Copy className="size-4" aria-hidden="true" />
              {copied ? "Copied" : "Copy text"}
            </Button>
            <Button className="h-11 rounded-xl" asChild>
              <Link href={`/q/${quote.id}`}>Open {firstName}&apos;s page</Link>
            </Button>
          </div>
        </section>
      ) : null}
      {quote.status === "approved" ? (
        <p className="rounded-2xl bg-emerald-50 p-4 text-sm text-emerald-900">
          {firstName} approved this quote{quote.approvedAt ? ` ${formatDayTime(quote.approvedAt)}` : ""}. The job is on the crew&apos;s list.
        </p>
      ) : null}
    </div>
  )
}
