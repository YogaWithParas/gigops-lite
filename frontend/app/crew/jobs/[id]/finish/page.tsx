"use client"

import Link from "next/link"
import { useParams } from "next/navigation"
import { useState } from "react"
import { Banknote, Check, ChevronLeft, CircleAlert, Send } from "lucide-react"
import { Button } from "@/components/ui/button"
import { SignaturePad } from "@/components/crew/signature-pad"
import { useDemoStore } from "@/lib/demo/demo-store"
import { formatCents, formatMinutes, formatTime } from "@/lib/crew/format"
import { jobBill, markPaid, signJob } from "@/lib/services/job-actions"
import { billableMinutes, missingProof } from "@/lib/services/rules"
import { business, customers, quotes } from "@/lib/services/sample-data"
import { cn } from "@/lib/utils"

// Sign and pay: the customer checks the bill, signs with a finger, and pays.
// Card payments come in round 6; for now the crew records cash or an
// Interac e-Transfer, which is how many small crews in Canada get paid today.
export default function CrewSignAndPayPage() {
  const params = useParams<{ id: string }>()
  const { jobs, crewMemberId, now, apply } = useDemoStore()
  const [hasInk, setHasInk] = useState(false)
  const [error, setError] = useState("")
  const [paidWith, setPaidWith] = useState("")
  const job = jobs.find((item) => item.id === params.id)
  const quote = job ? quotes.find((item) => item.id === job.quoteId) : undefined

  if (!job || !quote) {
    return (
      <p className="rounded-xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
        This job isn&apos;t on the list. <Link className="font-medium text-foreground underline" href="/crew">Back to Today</Link>
      </p>
    )
  }

  const customer = customers.find((item) => item.id === job.customerId)
  const firstName = customer?.name.split(" ")[0] ?? "the customer"
  const bill = jobBill(job, quote, business)
  const stillMissing = missingProof(job).filter((item) => item !== "Customer signature")
  const myMinutes = billableMinutes(job.timeEntries.filter((entry) => entry.crewMemberId === crewMemberId), now())
  const onThisJob = job.crewMemberIds.includes(crewMemberId)

  function sign() {
    const refused = apply(job!.id, (current, at) => signJob(current, at))
    setError(refused ?? "")
  }

  function pay(method: string) {
    const refused = apply(job!.id, (current, at) => markPaid(current, at))
    setError(refused ?? "")
    if (!refused) setPaidWith(method)
  }

  return (
    <div className="space-y-4">
      <Link
        href={`/crew/jobs/${job.id}`}
        className="-ml-2 inline-flex h-10 items-center gap-1 rounded-lg px-2 text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ChevronLeft className="size-4" aria-hidden="true" />
        Back to the job
      </Link>

      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Sign and pay</h1>
        <p className="text-muted-foreground">
          {job.title} for {customer?.name}
        </p>
      </header>

      {job.status === "booked" || job.status === "on_the_way" || job.status === "in_progress" ? (
        <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900">Finish the job first, then come back here.</p>
      ) : null}

      <section className="rounded-2xl border border-border bg-card p-4 shadow-sm" aria-label="The bill">
        <h2 className="mb-2 font-semibold text-foreground">What {firstName} pays</h2>
        <ul className="divide-y divide-border text-sm">
          {bill.lines.map((line) => (
            <li key={line.label} className="flex items-start justify-between gap-3 py-2">
              <span className="text-foreground">{line.label}</span>
              <span className="tabular-nums text-foreground">{formatCents(line.cents)}</span>
            </li>
          ))}
        </ul>
        <div className="mt-2 flex items-center justify-between border-t-2 border-foreground/80 pt-3">
          <span className="font-semibold text-foreground">Total</span>
          <span className="text-2xl font-semibold tabular-nums text-foreground">{formatCents(bill.totalCents)}</span>
        </div>
        <p className="mt-1 text-xs text-muted-foreground">Sample prices before tax. Tax comes with real invoices in a later round.</p>
      </section>

      {stillMissing.length > 0 ? (
        <section className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <p className="flex items-center gap-1.5 font-medium">
            <CircleAlert className="size-4" aria-hidden="true" />
            The proof pack is missing
          </p>
          <ul className="mt-1 list-disc pl-5">
            {stillMissing.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          <p className="mt-1 text-xs">You can still get paid. The pack just won&apos;t be complete.</p>
        </section>
      ) : null}

      {job.status === "finished" && !job.customerSignedAt ? (
        <section className="rounded-2xl border border-border bg-card p-4 shadow-sm">
          <h2 className="font-semibold text-foreground">Hand the phone to {firstName}</h2>
          <p className="mb-3 text-sm text-muted-foreground">
            Signing says the work is done and the total above is right.
          </p>
          <SignaturePad onChange={setHasInk} disabled={!onThisJob} />
          <Button className="mt-2 h-14 w-full rounded-2xl text-base" disabled={!hasInk || !onThisJob} onClick={sign}>
            <Check className="size-5" aria-hidden="true" />
            {firstName} signed
          </Button>
        </section>
      ) : null}

      {job.customerSignedAt ? (
        <p className="flex items-center gap-1.5 text-sm text-emerald-700">
          <Check className="size-4" aria-hidden="true" />
          {firstName} signed at {formatTime(job.customerSignedAt)}
        </p>
      ) : null}

      {job.status === "finished" && job.customerSignedAt ? (
        <section className="rounded-2xl border border-border bg-card p-4 shadow-sm">
          <h2 className="mb-1 font-semibold text-foreground">How did {firstName} pay?</h2>
          <p className="mb-3 text-sm text-muted-foreground">Card payments arrive in a later round.</p>
          <div className="grid grid-cols-2 gap-2">
            <Button className="h-14 rounded-2xl" disabled={!onThisJob} onClick={() => pay("an e-Transfer")}>
              <Send className="size-5" aria-hidden="true" />
              e-Transfer
            </Button>
            <Button variant="outline" className="h-14 rounded-2xl" disabled={!onThisJob} onClick={() => pay("cash")}>
              <Banknote className="size-5" aria-hidden="true" />
              Cash
            </Button>
          </div>
        </section>
      ) : null}

      {job.status === "paid" ? (
        <section className="rounded-2xl bg-emerald-50 p-4 text-emerald-900">
          <p className="flex items-center gap-2 text-lg font-semibold">
            <Check className="size-5" aria-hidden="true" />
            Paid {formatCents(bill.totalCents)}
          </p>
          <p className="mt-1 text-sm">
            {paidWith ? `Recorded as ${paidWith}` : "Recorded"}
            {job.paidAt ? ` at ${formatTime(job.paidAt)}` : ""}. Your time on this job: {formatMinutes(myMinutes)}.
          </p>
          <Button variant="outline" className="mt-3 h-12 w-full rounded-xl" asChild>
            <Link href="/crew">Back to Today</Link>
          </Button>
        </section>
      ) : null}

      {error ? (
        <p role="alert" className={cn("rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-800")}>
          {error}
        </p>
      ) : null}
    </div>
  )
}
