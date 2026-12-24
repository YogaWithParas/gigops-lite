"use client"

import Link from "next/link"
import { useParams } from "next/navigation"
import { useState } from "react"
import { CalendarCheck, Check } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useDemoStore, type DemoChange } from "@/lib/demo/demo-store"
import { formatCents, formatDayTime } from "@/lib/crew/format"
import { approveQuote, declineQuote } from "@/lib/services/lead-actions"
import { lineTotalCents, moveEstimateCents, quoteTotalCents } from "@/lib/services/rules"
import { business, crew, customers } from "@/lib/services/sample-data"
import type { Quote } from "@/lib/services/types"

// Who gets a newly booked job, until the owner can assign crew in a later
// round: Ravi takes handyman jobs; moves get as many movers as the quote says.
function defaultCrew(quote: Quote): string[] {
  if (!quote.moveEstimate) return ["crew-ravi"]
  return ["crew-ana", "crew-leo", "crew-ravi"].slice(0, Math.min(quote.moveEstimate.movers, 3))
}

// The page a customer opens from the quote text. No login, no app to install:
// they see the price and the time, and book with one tap.
export default function CustomerQuotePage() {
  const params = useParams<{ id: string }>()
  const { quotes, leads, jobs, change } = useDemoStore()
  const [error, setError] = useState("")
  const [confirmNo, setConfirmNo] = useState(false)
  const quote = quotes.find((item) => item.id === params.id)
  const lead = quote ? leads.find((item) => item.id === quote.leadId) : undefined

  if (!quote || !lead || quote.status === "draft") {
    return (
      <p className="rounded-xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
        This quote link isn&apos;t working. Please text {business.name} for a new one.
      </p>
    )
  }

  const customer = customers.find((item) => item.id === lead.customerId)
  const firstName = customer?.name.split(" ")[0] ?? ""
  const total = quoteTotalCents(quote, business)
  const job = jobs.find((item) => item.quoteId === quote.id)
  const crewNames = job ? job.crewMemberIds.map((id) => crew.find((person) => person.id === id)?.name.split(" ")[0]).filter(Boolean) : []

  function approve() {
    const refused = change((data, at): DemoChange => {
      const result = approveQuote(
        quote!,
        lead!,
        { id: `job-${Date.now().toString(36)}`, customerAddress: customer?.address ?? "", crewMemberIds: defaultCrew(quote!) },
        at,
      )
      if (!result.ok) return result
      return {
        ok: true,
        data: {
          quotes: data.quotes.map((item) => (item.id === quote!.id ? result.value.quote : item)),
          leads: data.leads.map((item) => (item.id === lead!.id ? result.value.lead : item)),
          jobs: [...data.jobs, result.value.job],
        },
      }
    })
    setError(refused ?? "")
  }

  function decline() {
    const refused = change((data): DemoChange => {
      const result = declineQuote(quote!, lead!)
      if (!result.ok) return result
      return {
        ok: true,
        data: {
          quotes: data.quotes.map((item) => (item.id === quote!.id ? result.value.quote : item)),
          leads: data.leads.map((item) => (item.id === lead!.id ? result.value.lead : item)),
        },
      }
    })
    setError(refused ?? "")
  }

  return (
    <div className="space-y-4">
      <p className="rounded-lg bg-muted px-3 py-2 text-center text-xs text-muted-foreground">
        Demo: this is the page the customer sees from the text.
      </p>

      <header>
        <p className="text-sm font-medium text-primary">{business.name}</p>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">
          {firstName ? `Hi ${firstName}, here's your quote` : "Your quote"}
        </h1>
        <p className="text-muted-foreground">{lead.summary}</p>
      </header>

      <section className="rounded-2xl border border-border bg-card p-4 shadow-sm" aria-label="Price">
        <ul className="divide-y divide-border text-sm">
          {quote.lines.map((line) => (
            <li key={line.priceListItemId} className="flex items-start justify-between gap-3 py-2">
              <span className="text-foreground">
                {line.description}
                {line.quantity > 1 ? ` x ${line.quantity}` : ""}
              </span>
              <span className="tabular-nums text-foreground">{formatCents(lineTotalCents(line))}</span>
            </li>
          ))}
          {quote.moveEstimate ? (
            <li className="flex items-start justify-between gap-3 py-2">
              <span className="text-foreground">
                {quote.moveEstimate.movers} movers, about {Math.max(quote.moveEstimate.estimatedHours, business.moving.minimumHours)} hours
              </span>
              <span className="tabular-nums text-foreground">{formatCents(moveEstimateCents(quote.moveEstimate, business))}</span>
            </li>
          ) : null}
        </ul>
        <div className="mt-2 flex items-center justify-between border-t-2 border-foreground/80 pt-3">
          <span className="font-semibold text-foreground">{quote.moveEstimate ? "Estimate" : "Total"}</span>
          <span className="text-2xl font-semibold tabular-nums text-foreground">{formatCents(total)}</span>
        </div>
        {quote.moveEstimate ? (
          <p className="mt-1 text-xs text-muted-foreground">
            Moves are billed by the hour: {formatCents(business.moving.hourlyRatePerMoverCents)} per mover per hour, with a{" "}
            {business.moving.minimumHours} hour minimum. Breaks are never billed.
          </p>
        ) : null}
      </section>

      {quote.moveEstimate && quote.moveEstimate.rooms.length > 0 ? (
        <section className="rounded-2xl border border-border bg-card p-4 shadow-sm">
          <h2 className="mb-1 font-semibold text-foreground">What we&apos;ll move</h2>
          <ul className="space-y-1 text-sm text-foreground">
            {quote.moveEstimate.rooms.map((room) => (
              <li key={room}>{room}</li>
            ))}
          </ul>
        </section>
      ) : null}

      {quote.earliestSlot ? (
        <p className="flex items-center gap-2 rounded-2xl border border-border bg-card p-4 text-sm text-foreground shadow-sm">
          <CalendarCheck className="size-5 text-primary" aria-hidden="true" />
          We can come {formatDayTime(quote.earliestSlot)}.
        </p>
      ) : null}

      {quote.status === "sent" ? (
        <div className="space-y-2">
          <Button className="h-14 w-full rounded-2xl text-base" onClick={approve}>
            <Check className="size-5" aria-hidden="true" />
            Approve and book
          </Button>
          {confirmNo ? (
            <div className="flex gap-2">
              <Button variant="outline" className="h-11 flex-1 rounded-xl" onClick={decline}>
                Yes, no thanks
              </Button>
              <Button variant="ghost" className="h-11 flex-1 rounded-xl" onClick={() => setConfirmNo(false)}>
                Go back
              </Button>
            </div>
          ) : (
            <Button variant="ghost" className="w-full text-muted-foreground" onClick={() => setConfirmNo(true)}>
              No thanks
            </Button>
          )}
          <p className="text-center text-xs text-muted-foreground">You pay when the job is done. Nothing is charged now.</p>
        </div>
      ) : null}

      {quote.status === "approved" ? (
        <section className="rounded-2xl bg-emerald-50 p-4 text-emerald-900">
          <p className="flex items-center gap-2 text-lg font-semibold">
            <Check className="size-5" aria-hidden="true" />
            You&apos;re booked
          </p>
          <p className="mt-1 text-sm">
            {quote.earliestSlot ? `See you ${formatDayTime(quote.earliestSlot)}. ` : ""}
            {crewNames.length > 0 ? `${crewNames.join(" and ")} will text you when they're on the way.` : "We'll text you when we're on the way."}
          </p>
        </section>
      ) : null}

      {quote.status === "declined" ? (
        <p className="rounded-2xl bg-muted p-4 text-sm text-muted-foreground">
          No problem. Thanks for considering {business.name}.
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-800">
          {error}
        </p>
      ) : null}

      {/* Keep the customer preview self-contained, with a way back for demo visitors. */}
      <Button variant="outline" className="h-12 w-full rounded-xl" asChild>
        <Link href={`/owner/leads/${lead.id}`}>Back to owner demo</Link>
      </Button>
    </div>
  )
}
