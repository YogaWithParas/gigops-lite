"use client"

import Link from "next/link"
import { useState } from "react"
import { ChevronRight, PhoneIncoming } from "lucide-react"
import { Button } from "@/components/ui/button"
import { LeadStatusBadge, SourceIcon, sourceLabel } from "@/components/owner/lead-bits"
import { useDemoStore } from "@/lib/demo/demo-store"
import { formatDayTime, formatWait } from "@/lib/crew/format"
import { minutesWaiting, needsOwner, sendAutoReply } from "@/lib/services/lead-actions"
import { inboxLeads } from "@/lib/services/rules"
import { business, customers } from "@/lib/services/sample-data"
import type { Lead } from "@/lib/services/types"
import { cn } from "@/lib/utils"

// The owner's leads inbox: every missed call, text, website form and
// Thumbtack lead in one list. Leads that need the owner come first, oldest on
// top, so nobody waits longest for a reply.
export default function OwnerLeadsPage() {
  const { leads, now, change } = useDemoStore()
  const [notice, setNotice] = useState("")
  const nowIso = now()
  const open = inboxLeads(leads)
  const needYou = open.filter(needsOwner)
  const waiting = open.filter((lead) => !needsOwner(lead))
  const closed = leads.filter((lead) => lead.status === "won" || lead.status === "lost")

  // Demo: a missed call arrives now. GigOps texts the caller by itself, or
  // queues the text for opening time if it's outside working hours.
  function missedCall() {
    const refused = change((data, at) => {
      const lead: Lead = {
        id: `lead-${Date.now().toString(36)}`,
        businessId: business.id,
        customerId: "cus-dana",
        source: "missed_call",
        trade: "handyman",
        summary: "Missed call, no details yet",
        status: "new",
        receivedAt: at,
        photoCount: 0,
      }
      const replied = sendAutoReply(lead, business)
      if (!replied.ok) return replied
      return { ok: true, data: { leads: [replied.value, ...data.leads] } }
    })
    setNotice(refused ?? "A missed call from Dana came in, and GigOps texted Dana back by itself. It's under Waiting on the customer.")
  }

  return (
    <div className="mx-auto w-full max-w-md">
      <header className="mb-4">
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Leads</h1>
        <p className="text-sm text-muted-foreground">
          {needYou.length === 0 ? "Nothing needs you right now." : `${needYou.length} need${needYou.length === 1 ? "s" : ""} you.`}
        </p>
      </header>

      <LeadGroup title="Needs you" leads={needYou} nowIso={nowIso} empty="No leads waiting on you." />
      <LeadGroup title="Waiting on the customer" leads={waiting} nowIso={nowIso} empty="Nothing out with customers." />

      {closed.length > 0 ? (
        <p className="mt-6 text-center text-xs text-muted-foreground">
          {closed.filter((lead) => lead.status === "won").length} booked and {closed.filter((lead) => lead.status === "lost").length} lost
          are off the list.
        </p>
      ) : null}

      <div className="mt-6 rounded-xl bg-muted p-3">
        <p className="mb-2 text-xs text-muted-foreground">Demo: see what happens when someone calls and you can&apos;t pick up.</p>
        <Button variant="outline" className="h-11 w-full rounded-xl" onClick={missedCall}>
          <PhoneIncoming className="size-4" aria-hidden="true" />
          A missed call comes in
        </Button>
        {notice ? (
          <p role="status" className="mt-2 text-xs text-emerald-800">
            {notice}
          </p>
        ) : null}
      </div>
    </div>
  )
}

function LeadGroup({ title, leads, nowIso, empty }: { title: string; leads: Lead[]; nowIso: string; empty: string }) {
  return (
    <section className="mb-5" aria-label={title}>
      <h2 className="mb-2 text-sm font-semibold text-muted-foreground">
        {title} <span className="tabular-nums">({leads.length})</span>
      </h2>
      {leads.length === 0 ? (
        <p className="rounded-xl border border-dashed border-border p-4 text-center text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ul className="space-y-2">
          {leads.map((lead) => {
            const customer = customers.find((item) => item.id === lead.customerId)
            const waited = minutesWaiting(lead, nowIso)
            return (
              <li key={lead.id}>
                <Link
                  href={`/owner/leads/${lead.id}`}
                  className={cn(
                    "flex items-center gap-3 rounded-2xl border bg-card p-3 shadow-sm transition-colors hover:bg-muted/40",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    needsOwner(lead) ? "border-primary/40" : "border-border",
                  )}
                >
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-secondary text-secondary-foreground">
                    <SourceIcon source={lead.source} />
                    <span className="sr-only">{sourceLabel[lead.source]}</span>
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate font-medium text-foreground">{customer?.name}</p>
                      <LeadStatusBadge status={lead.status} />
                    </div>
                    <p className="truncate text-sm text-muted-foreground">{lead.summary}</p>
                    <p className="text-xs text-muted-foreground">
                      {waited !== null ? `Came in ${formatWait(waited)}` : `${sourceLabel[lead.source]}, ${formatDayTime(lead.receivedAt)}`}
                      {lead.photoCount > 0 ? ` · ${lead.photoCount} photo${lead.photoCount === 1 ? "" : "s"}` : ""}
                    </p>
                  </div>
                  <ChevronRight className="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
