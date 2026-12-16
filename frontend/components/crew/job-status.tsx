import type { JobStatus } from "@/lib/services/types"
import { cn } from "@/lib/utils"

export const jobStatusLabel: Record<JobStatus, string> = {
  booked: "Booked",
  on_the_way: "On the way",
  in_progress: "On site",
  finished: "Needs signature",
  paid: "Paid",
}

const tone: Record<JobStatus, string> = {
  booked: "bg-muted text-muted-foreground",
  on_the_way: "bg-sky-100 text-sky-800",
  in_progress: "bg-amber-100 text-amber-900",
  finished: "bg-violet-100 text-violet-800",
  paid: "bg-emerald-100 text-emerald-800",
}

// A finished job first needs the customer's signature, then payment.
export function JobStatusBadge({ status, signed, className }: { status: JobStatus; signed?: boolean; className?: string }) {
  const label = status === "finished" && signed ? "Needs payment" : jobStatusLabel[status]
  return (
    <span className={cn("inline-flex h-6 items-center rounded-full px-2.5 text-xs font-medium", tone[status], className)}>
      {label}
    </span>
  )
}

const steps: JobStatus[] = ["booked", "on_the_way", "in_progress", "finished", "paid"]
const stepLabel: Record<JobStatus, string> = {
  booked: "Booked",
  on_the_way: "On the way",
  in_progress: "On site",
  finished: "Done",
  paid: "Paid",
}

// The five steps of a job as a row of dots, so the crew can see where they are.
export function JobSteps({ status }: { status: JobStatus }) {
  const current = steps.indexOf(status)
  return (
    <ol className="flex items-start justify-between gap-1" aria-label={`Job step: ${jobStatusLabel[status]}`}>
      {steps.map((step, index) => {
        const reached = index <= current
        return (
          <li key={step} className="flex flex-1 flex-col items-center gap-1 text-center">
            <span
              className={cn(
                "flex size-3 rounded-full border-2",
                reached ? "border-primary bg-primary" : "border-border bg-card",
                index === current && "ring-4 ring-primary/20",
              )}
              aria-hidden="true"
            />
            <span className={cn("text-[11px] leading-tight", index === current ? "font-semibold text-foreground" : "text-muted-foreground")}>
              {stepLabel[step]}
              {index === current ? <span className="sr-only"> (now)</span> : null}
            </span>
          </li>
        )
      })}
    </ol>
  )
}
