"use client"

import { useMemo } from "react"
import { CircleDollarSign, Hourglass, WalletCards } from "lucide-react"
import { PageHeader } from "@/components/page-header"
import { StatCard } from "@/components/stat-card"
import { Card, CardContent } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { payouts } from "@/lib/gig-data"
import { usePersona } from "@/lib/persona-context"
import { formatDay, formatDue, formatMoney } from "@/lib/format"

function statusTone(status: string) {
  if (status === "paid") return "bg-emerald-100 text-emerald-800"
  if (status === "processing") return "bg-sky-100 text-sky-800"
  return "bg-amber-100 text-amber-800"
}

export default function WorkerPayoutsPage() {
  const { workerId } = usePersona()
  const myPayouts = useMemo(() => payouts.filter((payout) => payout.workerId === workerId), [workerId])

  const queued = myPayouts.filter((payout) => payout.status === "queued").length
  const processing = myPayouts.filter((payout) => payout.status === "processing").length
  const upcomingTotal = myPayouts
    .filter((payout) => payout.status !== "paid")
    .reduce((sum, payout) => sum + payout.amount, 0)
  const paidTotal = myPayouts
    .filter((payout) => payout.status === "paid")
    .reduce((sum, payout) => sum + payout.amount, 0)

  return (
    <>
      <PageHeader
        title="My Payouts"
        description="Payout status for your approved work. Same synthetic data as the ops Payouts view, scoped to you."
      />

      {/* Phone summary: one card with the two totals a worker cares about */}
      <Card className="sm:hidden">
        <CardContent className="grid grid-cols-2 divide-x divide-border p-0">
          <div className="p-4">
            <p className="text-xs text-muted-foreground">Paid so far</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight text-foreground">{formatMoney(paidTotal)}</p>
          </div>
          <div className="p-4">
            <p className="text-xs text-muted-foreground">On the way</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight text-foreground">{formatMoney(upcomingTotal)}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {queued} queued · {processing} processing
            </p>
          </div>
        </CardContent>
      </Card>

      <section aria-label="My payout metrics" className="hidden gap-4 sm:grid sm:grid-cols-3">
        <StatCard label="Queued" value={queued} hint="Awaiting processing" icon={WalletCards} />
        <StatCard label="Processing" value={processing} hint="Moving through batch" icon={Hourglass} />
        <StatCard label="Paid total" value={formatMoney(paidTotal)} hint="Completed transfers" icon={CircleDollarSign} />
      </section>

      <Card className="mt-4 sm:mt-6">
        <CardContent className="divide-y divide-border p-0">
          {myPayouts.length === 0 ? (
            <p className="p-5 text-sm text-muted-foreground">No payout records for this worker yet.</p>
          ) : (
            myPayouts.map((payout) => (
              <div key={payout.id} className="flex items-center justify-between gap-3 p-4 sm:p-5">
                <div className="min-w-0">
                  <p className="font-semibold text-foreground">{payout.taskId}</p>
                  <p className="text-xs text-muted-foreground">
                    Scheduled {formatDay(payout.scheduledFor)}
                    <span className="hidden sm:inline"> · Updated {formatDue(payout.updatedAt)}</span>
                  </p>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  <p className="text-lg font-semibold tabular-nums text-foreground">{formatMoney(payout.amount)}</p>
                  <Badge className={statusTone(payout.status)}>{payout.status}</Badge>
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </>
  )
}
