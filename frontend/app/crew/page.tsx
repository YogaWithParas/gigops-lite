"use client"

import Link from "next/link"
import { ChevronRight, Clock, MapPin, RotateCcw, Truck, Wrench } from "lucide-react"
import { JobStatusBadge } from "@/components/crew/job-status"
import { DEMO_DAY, useDemoStore } from "@/lib/demo/demo-store"
import { formatDay, formatDayTime, formatMinutes, formatTime } from "@/lib/crew/format"
import { jobsForCrewOnDay, runningEntry } from "@/lib/services/job-actions"
import { billableMinutes, checklistProgress } from "@/lib/services/rules"
import { business, crew, customers } from "@/lib/services/sample-data"
import { cn } from "@/lib/utils"

// Today: the crew member's jobs for the day, in order. The first job that
// isn't paid yet is "Up next", so they always know where to go.
export default function CrewTodayPage() {
  const { jobs, crewMemberId, setCrewMemberId, now, resetDemo } = useDemoStore()
  const crewMembers = crew.filter((person) => person.role === "crew")
  const me = crew.find((person) => person.id === crewMemberId)
  const today = jobsForCrewOnDay(jobs, crewMemberId, DEMO_DAY, business)
  const nextId = today.find((job) => job.status !== "paid")?.id
  // Jobs booked for later days, such as one a customer just approved.
  const comingUp = jobs
    .filter((job) => job.crewMemberIds.includes(crewMemberId) && Date.parse(job.scheduledStart) >= Date.parse(`${DEMO_DAY}T23:59:59-07:00`))
    .sort((a, b) => Date.parse(a.scheduledStart) - Date.parse(b.scheduledStart))
  const nowIso = now()

  return (
    <>
      <header className="mb-4">
        <p className="text-sm text-muted-foreground">{formatDay(`${DEMO_DAY}T12:00:00-07:00`)}</p>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Today</h1>
      </header>

      <div role="group" aria-label="Demo as crew member" className="mb-5 flex gap-2">
        {crewMembers.map((person) => {
          const selected = person.id === crewMemberId
          return (
            <button
              key={person.id}
              type="button"
              aria-pressed={selected}
              onClick={() => setCrewMemberId(person.id)}
              className={cn(
                "h-10 flex-1 rounded-full border text-sm font-medium transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                selected ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card hover:bg-muted",
              )}
            >
              {person.name.split(" ")[0]}
            </button>
          )
        })}
      </div>

      {today.length === 0 ? (
        <p className="rounded-xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          No jobs for {me?.name.split(" ")[0] ?? "you"} today.
        </p>
      ) : (
        <ul className="space-y-3">
          {today.map((job) => {
            const customer = customers.find((item) => item.id === job.customerId)
            const { done, total } = checklistProgress(job)
            const running = runningEntry(job, crewMemberId)
            const myMinutes = billableMinutes(
              job.timeEntries.filter((entry) => entry.crewMemberId === crewMemberId),
              nowIso,
            )
            const isNext = job.id === nextId
            const TradeIcon = job.trade === "moving" ? Truck : Wrench
            return (
              <li key={job.id}>
                <Link
                  href={`/crew/jobs/${job.id}`}
                  className={cn(
                    "block rounded-2xl border bg-card p-4 shadow-sm transition-colors hover:bg-muted/40",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    isNext ? "border-primary/60 ring-1 ring-primary/30" : "border-border",
                    job.status === "paid" && "opacity-70",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-lg font-semibold tabular-nums text-foreground">{formatTime(job.scheduledStart)}</span>
                    <div className="flex items-center gap-2">
                      {isNext ? <span className="text-xs font-semibold text-primary">Up next</span> : null}
                      <JobStatusBadge status={job.status} signed={Boolean(job.customerSignedAt)} />
                    </div>
                  </div>
                  <div className="mt-2 flex items-start gap-3">
                    <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl bg-secondary text-secondary-foreground">
                      <TradeIcon className="size-5" aria-hidden="true" />
                      <span className="sr-only">{job.trade === "moving" ? "Move" : "Handyman job"}</span>
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="font-medium text-foreground">{job.title}</p>
                      <p className="text-sm text-muted-foreground">{customer?.name}</p>
                      <p className="mt-1 flex items-center gap-1 text-sm text-muted-foreground">
                        <MapPin className="size-3.5 shrink-0" aria-hidden="true" />
                        {job.address}
                      </p>
                    </div>
                    <ChevronRight className="mt-2 size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
                  </div>
                  {job.status === "in_progress" ? (
                    <div className="mt-3 flex items-center justify-between rounded-xl bg-muted px-3 py-2 text-sm">
                      <span className="flex items-center gap-1.5">
                        <Clock className={cn("size-4", running && "text-primary")} aria-hidden="true" />
                        {running ? "Clock running" : "Clock stopped"}: {formatMinutes(myMinutes)}
                      </span>
                      <span className="tabular-nums text-muted-foreground">
                        {done} of {total} done
                      </span>
                    </div>
                  ) : null}
                </Link>
              </li>
            )
          })}
        </ul>
      )}

      {comingUp.length > 0 ? (
        <section className="mt-6" aria-label="Coming up">
          <h2 className="mb-2 text-sm font-semibold text-muted-foreground">Coming up</h2>
          <ul className="space-y-2">
            {comingUp.map((job) => (
              <li key={job.id}>
                <Link
                  href={`/crew/jobs/${job.id}`}
                  className="flex items-center justify-between gap-3 rounded-xl border border-border bg-card px-3 py-3 text-sm hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <span className="min-w-0">
                    <span className="block truncate font-medium text-foreground">{job.title}</span>
                    <span className="text-muted-foreground">{formatDayTime(job.scheduledStart)}</span>
                  </span>
                  <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <div className="mt-8 flex items-center justify-between gap-3 rounded-xl bg-muted px-3 py-3 text-xs text-muted-foreground">
        <span>Demo day. Every job, name and price is made up.</span>
        <button
          type="button"
          onClick={resetDemo}
          className="flex shrink-0 items-center gap-1 rounded-md px-2 py-1 font-medium text-foreground hover:bg-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <RotateCcw className="size-3.5" aria-hidden="true" />
          Reset demo
        </button>
      </div>
    </>
  )
}
