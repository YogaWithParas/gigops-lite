"use client"

import Link from "next/link"
import { useParams, useRouter } from "next/navigation"
import { useState } from "react"
import { Camera, ChevronLeft, FileText, MessageSquare, Phone, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { LeadStatusBadge, SourceIcon, sourceLabel } from "@/components/owner/lead-bits"
import { useDemoStore, type DemoChange } from "@/lib/demo/demo-store"
import { formatDayTime } from "@/lib/crew/format"
import { askForPhotos, detailsArrived, markLost, startQuote } from "@/lib/services/lead-actions"
import { autoReplyMessage } from "@/lib/services/rules"
import { business, customers, priceList } from "@/lib/services/sample-data"
import type { Lead } from "@/lib/services/types"

// One lead: who it is, what they asked for, the text GigOps already sent, and
// the one next step for the owner.
export default function OwnerLeadPage() {
  const params = useParams<{ id: string }>()
  const router = useRouter()
  const { leads, quotes, jobs, change } = useDemoStore()
  const [error, setError] = useState("")
  const [confirmLost, setConfirmLost] = useState(false)
  const lead = leads.find((item) => item.id === params.id)

  if (!lead) {
    return (
      <div className="mx-auto w-full max-w-md space-y-4">
        <BackLink />
        <p className="rounded-xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          This lead isn&apos;t on the list. It may have been reset.
        </p>
      </div>
    )
  }

  const customer = customers.find((item) => item.id === lead.customerId)
  const firstName = customer?.name.split(" ")[0] ?? "the customer"
  const quote = quotes.find((item) => item.leadId === lead.id && item.status !== "declined")
  const job = quote ? jobs.find((item) => item.quoteId === quote.id) : undefined

  // Change this lead with a lead action, and show why if it was refused.
  function updateLead(action: (lead: Lead) => { ok: true; value: Lead } | { ok: false; reason: string }) {
    const refused = change((data): DemoChange => {
      const current = data.leads.find((item) => item.id === lead!.id)
      if (!current) return { ok: false, reason: "This lead isn't on the list." }
      const result = action(current)
      if (!result.ok) return result
      return { ok: true, data: { leads: data.leads.map((item) => (item.id === current.id ? result.value : item)) } }
    })
    setError(refused ?? "")
  }

  function writeQuote() {
    if (quote) {
      router.push(`/owner/quotes/${quote.id}`)
      return
    }
    const id = `quote-${Date.now().toString(36)}`
    const refused = change((data, at): DemoChange => {
      const result = startQuote(lead!, id, priceList, business, at)
      if (!result.ok) return result
      return { ok: true, data: { quotes: [...data.quotes, result.value] } }
    })
    if (refused) setError(refused)
    else router.push(`/owner/quotes/${id}`)
  }

  const big = "h-14 w-full rounded-2xl text-base"

  return (
    <div className="mx-auto w-full max-w-md space-y-4">
      <BackLink />

      <header>
        <div className="flex items-center justify-between gap-2">
          <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
            <SourceIcon source={lead.source} />
            {sourceLabel[lead.source]}, {formatDayTime(lead.receivedAt)}
          </p>
          <LeadStatusBadge status={lead.status} />
        </div>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground">{customer?.name}</h1>
        <p className="text-muted-foreground">{lead.summary}</p>
        <p className="text-sm text-muted-foreground">
          {lead.trade === "moving" ? "Move" : "Handyman job"} · {customer?.address}
        </p>
      </header>

      <div className="grid grid-cols-2 gap-2">
        <Button variant="outline" size="lg" className="h-12 rounded-xl" asChild>
          <a href={`tel:${customer?.phone ?? ""}`}>
            <Phone className="size-4" aria-hidden="true" />
            Call
          </a>
        </Button>
        <Button variant="outline" size="lg" className="h-12 rounded-xl" asChild>
          <a href={`sms:${customer?.phone ?? ""}`}>
            <MessageSquare className="size-4" aria-hidden="true" />
            Text
          </a>
        </Button>
      </div>

      {/* The next step for the owner, as one big button. */}
      {lead.status === "ready_to_quote" ? (
        <Button className={big} onClick={writeQuote}>
          <FileText className="size-5" aria-hidden="true" />
          {quote ? "Keep writing the quote" : "Write the quote"}
        </Button>
      ) : null}
      {lead.status === "auto_replied" || lead.status === "waiting_for_photos" ? (
        <div className="space-y-2">
          <Button className={big} onClick={() => updateLead((current) => detailsArrived(current, current.trade === "moving" ? 0 : 2))}>
            <Camera className="size-5" aria-hidden="true" />
            {lead.trade === "moving" ? "Item list is in" : "Photos are in"}
          </Button>
          {lead.status === "auto_replied" ? (
            <Button variant="outline" className="h-12 w-full rounded-xl" onClick={() => updateLead(askForPhotos)}>
              Still waiting on {firstName}
            </Button>
          ) : null}
          <p className="text-center text-xs text-muted-foreground">
            Demo: tap when {firstName} replies. Real replies arrive by text in round 6.
          </p>
        </div>
      ) : null}
      {lead.status === "quoted" && quote ? (
        <div className="space-y-2">
          <Button className={big} asChild>
            <Link href={`/owner/quotes/${quote.id}`}>Open the quote</Link>
          </Button>
          <Button variant="outline" className="h-12 w-full rounded-xl" asChild>
            <Link href={`/q/${quote.id}`}>See {firstName}&apos;s quote page</Link>
          </Button>
        </div>
      ) : null}
      {lead.status === "won" ? (
        <p className="rounded-2xl bg-emerald-50 p-4 text-sm text-emerald-900">
          {firstName} approved the quote.{" "}
          {job ? (
            <>
              The job is booked for {formatDayTime(job.scheduledStart)}.{" "}
              <Link className="font-medium underline" href={`/crew/jobs/${job.id}`}>
                Open the job
              </Link>
            </>
          ) : null}
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-800">
          {error}
        </p>
      ) : null}

      {lead.autoReplySentAt && customer ? (
        <section className="rounded-2xl border border-border bg-card p-4 shadow-sm">
          <h2 className="mb-1 text-sm font-semibold text-foreground">First text, sent by GigOps</h2>
          <p className="mb-2 text-xs text-muted-foreground">
            {Date.parse(lead.autoReplySentAt) > Date.parse(lead.receivedAt) + 5 * 60000
              ? `Came in outside working hours, so it waited until ${formatDayTime(lead.autoReplySentAt)}.`
              : `Sent ${formatDayTime(lead.autoReplySentAt)}.`}
          </p>
          <p className="rounded-xl bg-secondary px-3 py-2 text-sm text-secondary-foreground">
            {autoReplyMessage(lead, customer, business)}
          </p>
        </section>
      ) : null}

      {lead.photoCount > 0 ? (
        <p className="text-sm text-muted-foreground">
          {lead.photoCount} photo{lead.photoCount === 1 ? "" : "s"} from {firstName}. Viewing photos comes with storage in round 5.
        </p>
      ) : null}

      {lead.status !== "won" && lead.status !== "lost" ? (
        confirmLost ? (
          <div className="flex gap-2">
            <Button variant="destructive" className="h-11 flex-1 rounded-xl" onClick={() => updateLead(markLost)}>
              Yes, mark as lost
            </Button>
            <Button variant="outline" className="h-11 flex-1 rounded-xl" onClick={() => setConfirmLost(false)}>
              Keep it
            </Button>
          </div>
        ) : (
          <Button variant="ghost" className="w-full text-muted-foreground" onClick={() => setConfirmLost(true)}>
            <X className="size-4" aria-hidden="true" />
            Mark as lost
          </Button>
        )
      ) : null}
    </div>
  )
}

function BackLink() {
  return (
    <Link
      href="/owner"
      className="-ml-2 inline-flex h-10 items-center gap-1 rounded-lg px-2 text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <ChevronLeft className="size-4" aria-hidden="true" />
      Leads
    </Link>
  )
}
