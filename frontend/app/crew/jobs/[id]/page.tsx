"use client"

import Link from "next/link"
import { useParams } from "next/navigation"
import { useRef, useState } from "react"
import {
  Camera,
  Check,
  ChevronLeft,
  CircleCheck,
  Clock,
  ImageIcon,
  MapPin,
  MessageSquareText,
  Phone,
  Plus,
  Square,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { JobStatusBadge, JobSteps } from "@/components/crew/job-status"
import { useCrewStore } from "@/lib/crew/crew-store"
import { formatCents, formatMinutes, formatTime, parseDollars } from "@/lib/crew/format"
import {
  addExtraWork,
  addPhoto,
  approveExtraWork,
  checkIn,
  finishJob,
  onMyWayMessage,
  removeExtraWork,
  runningEntry,
  startTrip,
  stopClock,
  switchActivity,
  toggleChecklistItem,
} from "@/lib/services/job-actions"
import { billableMinutes, checklistProgress } from "@/lib/services/rules"
import { business, crew, customers, quotes } from "@/lib/services/sample-data"
import type { Job, PhotoKind, TimeActivity } from "@/lib/services/types"
import { cn } from "@/lib/utils"

const activityLabel: Record<TimeActivity, string> = {
  work: "Work",
  pack: "Pack",
  load: "Load",
  drive: "Drive",
  unload: "Unload",
  break: "Break",
}

function newId(prefix: string) {
  return `${prefix}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
}

function Section({ title, children, aside }: { title: string; children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-border bg-card p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="font-semibold text-foreground">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

export default function CrewJobPage() {
  const params = useParams<{ id: string }>()
  const { jobs, crewMemberId, now, apply } = useCrewStore()
  const [message, setMessage] = useState<{ tone: "error" | "info"; text: string } | null>(null)
  const job = jobs.find((item) => item.id === params.id)

  if (!job) {
    return (
      <div className="space-y-4">
        <BackLink />
        <p className="rounded-xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          This job isn&apos;t on the list. It may have been reset.
        </p>
      </div>
    )
  }

  const customer = customers.find((item) => item.id === job.customerId)
  const me = crew.find((person) => person.id === crewMemberId)
  const onThisJob = job.crewMemberIds.includes(crewMemberId)

  // Run an action and show the reason if it was refused.
  function run(action: (job: Job, now: string) => ReturnType<typeof startTrip>, info?: string) {
    const refused = apply(job!.id, action)
    setMessage(refused ? { tone: "error", text: refused } : info ? { tone: "info", text: info } : null)
  }

  return (
    <div className="space-y-4">
      <BackLink />

      <header>
        <div className="flex items-center justify-between gap-2">
          <p className="text-sm tabular-nums text-muted-foreground">{formatTime(job.scheduledStart)}</p>
          <JobStatusBadge status={job.status} signed={Boolean(job.customerSignedAt)} />
        </div>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground">{job.title}</h1>
        <p className="text-muted-foreground">{customer?.name}</p>
      </header>

      <div className="grid grid-cols-2 gap-2">
        <Button variant="outline" size="lg" className="h-12 rounded-xl px-3" asChild>
          <a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(job.address)}`} target="_blank" rel="noreferrer">
            <MapPin className="size-4" aria-hidden="true" />
            <span className="truncate">{job.address}</span>
          </a>
        </Button>
        <Button variant="outline" size="lg" className="h-12 rounded-xl px-3" asChild>
          <a href={`tel:${customer?.phone ?? ""}`}>
            <Phone className="size-4" aria-hidden="true" />
            Call {customer?.name.split(" ")[0]}
          </a>
        </Button>
      </div>

      <div className="rounded-2xl border border-border bg-card px-3 py-4">
        <JobSteps status={job.status} />
      </div>

      {!onThisJob ? (
        <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900">
          {me?.name.split(" ")[0]} isn&apos;t on this job, so the buttons are off. Switch person on Today.
        </p>
      ) : null}

      {mainAction({ job, disabled: !onThisJob, run, customerFirst: customer?.name.split(" ")[0] ?? "" })}

      {message ? (
        <p
          role={message.tone === "error" ? "alert" : "status"}
          className={cn(
            "rounded-xl px-3 py-2 text-sm",
            message.tone === "error" ? "bg-rose-50 text-rose-800" : "bg-emerald-50 text-emerald-800",
          )}
        >
          {message.text}
        </p>
      ) : null}

      {job.status === "in_progress" && onThisJob ? <ClockCard job={job} crewMemberId={crewMemberId} nowIso={now()} run={run} /> : null}

      {job.trade === "moving" ? <MoveItems job={job} /> : null}

      <ChecklistCard job={job} disabled={!onThisJob} run={run} />
      <PhotosCard job={job} disabled={!onThisJob} run={run} />
      <ExtraWorkCard job={job} disabled={!onThisJob} run={run} />
    </div>
  )

  // The one big button for the next step, so the crew never hunts for it.
  // (A plain function that returns markup, not a component, because it lives
  // inside the page and uses the page's values.)
  function mainAction({
    job,
    disabled,
    run,
    customerFirst,
  }: {
    job: Job
    disabled: boolean
    run: (action: (job: Job, now: string) => ReturnType<typeof startTrip>, info?: string) => void
    customerFirst: string
  }) {
    const { done, total } = checklistProgress(job)
    const big = "h-14 w-full rounded-2xl text-base"

    if (job.status === "booked") {
      const text = customer && me ? onMyWayMessage(job, customer, me, business) : ""
      return (
        <div className="space-y-2">
          <Button className={big} disabled={disabled} onClick={() => run((current) => startTrip(current), `Text ready for ${customerFirst}: "${text}" Real texts start in round 6.`)}>
            <MessageSquareText className="size-5" aria-hidden="true" />
            On my way
          </Button>
          <p className="text-center text-xs text-muted-foreground">Tapping this texts {customerFirst} that you&apos;re coming.</p>
        </div>
      )
    }
    if (job.status === "on_the_way") {
      return (
        <Button className={big} disabled={disabled} onClick={() => run((current, at) => checkIn(current, crewMemberId, at), "Checked in. Your clock is running.")}>
          <MapPin className="size-5" aria-hidden="true" />
          Check in on site
        </Button>
      )
    }
    if (job.status === "in_progress") {
      const ready = done === total
      return (
        <div className="space-y-2">
          <Button className={big} disabled={disabled || !ready} onClick={() => run((current, at) => finishJob(current, at), "Job finished. Every clock on it stopped.")}>
            <CircleCheck className="size-5" aria-hidden="true" />
            Finish job
          </Button>
          {!ready ? (
            <p className="text-center text-xs text-muted-foreground">
              Tick the checklist first ({done} of {total} done).
            </p>
          ) : null}
        </div>
      )
    }
    if (job.status === "finished") {
      return (
        <Button className={big} disabled={disabled} asChild={!disabled}>
          {disabled ? (
            <span>Get signature and payment</span>
          ) : (
            <Link href={`/crew/jobs/${job.id}/finish`}>Get signature and payment</Link>
          )}
        </Button>
      )
    }
    return (
      <p className="flex h-14 items-center justify-center gap-2 rounded-2xl bg-emerald-50 text-base font-medium text-emerald-800">
        <Check className="size-5" aria-hidden="true" />
        Paid{job.paidAt ? ` at ${formatTime(job.paidAt)}` : ""}
      </p>
    )
  }
}

function BackLink() {
  return (
    <Link
      href="/crew"
      className="-ml-2 inline-flex h-10 items-center gap-1 rounded-lg px-2 text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <ChevronLeft className="size-4" aria-hidden="true" />
      Today
    </Link>
  )
}

type Run = (action: (job: Job, now: string) => ReturnType<typeof startTrip>, info?: string) => void

// The clock: what you're doing right now, and your time so far. Movers switch
// between pack, load, drive and unload; everyone can take a break, which is
// never billed or paid.
function ClockCard({ job, crewMemberId, nowIso, run }: { job: Job; crewMemberId: string; nowIso: string; run: Run }) {
  const running = runningEntry(job, crewMemberId)
  const mine = job.timeEntries.filter((entry) => entry.crewMemberId === crewMemberId)
  const minutes = billableMinutes(mine, nowIso)
  const options: TimeActivity[] = job.trade === "moving" ? ["pack", "load", "drive", "unload", "break"] : ["work", "break"]

  return (
    <Section
      title="Your clock"
      aside={
        <span className={cn("flex items-center gap-1.5 text-sm", running ? "text-primary" : "text-muted-foreground")}>
          <Clock className="size-4" aria-hidden="true" />
          {running ? `${activityLabel[running.activity]} since ${formatTime(running.startedAt)}` : "Stopped"}
        </span>
      }
    >
      <p className="text-3xl font-semibold tabular-nums text-foreground">{formatMinutes(minutes)}</p>
      <p className="text-xs text-muted-foreground">Paid time on this job. Breaks don&apos;t count.</p>
      <div className={cn("mt-3 grid gap-2", options.length > 2 ? "grid-cols-3" : "grid-cols-2")} role="group" aria-label="What are you doing?">
        {options.map((activity) => {
          const active = running?.activity === activity
          return (
            <button
              key={activity}
              type="button"
              aria-pressed={active}
              onClick={() => run((current, at) => switchActivity(current, crewMemberId, activity, at))}
              className={cn(
                "h-12 rounded-xl border text-sm font-medium transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                active ? "border-primary bg-primary text-primary-foreground" : "border-border bg-background hover:bg-muted",
              )}
            >
              {activityLabel[activity]}
            </button>
          )
        })}
      </div>
      {running ? (
        <Button variant="ghost" className="mt-2 w-full" onClick={() => run((current, at) => stopClock(current, crewMemberId, at), "Clock stopped.")}>
          <Square className="size-4" aria-hidden="true" />
          Stop my clock
        </Button>
      ) : null}
    </Section>
  )
}

// For moves: the rooms and big items from the approved quote, so the crew
// knows what to load without phoning the owner.
function MoveItems({ job }: { job: Job }) {
  const rooms = quotes.find((quote) => quote.id === job.quoteId)?.moveEstimate?.rooms ?? []
  if (rooms.length === 0) return null
  return (
    <Section title="What's moving">
      <ul className="space-y-1 text-sm text-foreground">
        {rooms.map((room) => (
          <li key={room}>{room}</li>
        ))}
      </ul>
    </Section>
  )
}

function ChecklistCard({ job, disabled, run }: { job: Job; disabled: boolean; run: Run }) {
  const { done, total } = checklistProgress(job)
  const locked = disabled || job.status !== "in_progress"
  return (
    <Section title="Checklist" aside={<span className="text-sm tabular-nums text-muted-foreground">{done} of {total}</span>}>
      <ul className="space-y-2">
        {job.checklist.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              role="checkbox"
              aria-checked={item.done}
              disabled={locked}
              onClick={() => run((current) => toggleChecklistItem(current, item.id))}
              className={cn(
                "flex min-h-12 w-full items-center gap-3 rounded-xl border px-3 text-left text-sm transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed",
                item.done ? "border-emerald-200 bg-emerald-50" : "border-border bg-background hover:bg-muted",
              )}
            >
              <span
                className={cn(
                  "flex size-6 shrink-0 items-center justify-center rounded-md border-2",
                  item.done ? "border-emerald-600 bg-emerald-600 text-white" : "border-border",
                )}
                aria-hidden="true"
              >
                {item.done ? <Check className="size-4" /> : null}
              </span>
              <span className={cn(item.done && "text-muted-foreground line-through")}>{item.label}</span>
            </button>
          </li>
        ))}
      </ul>
      {job.status === "booked" || job.status === "on_the_way" ? (
        <p className="mt-2 text-xs text-muted-foreground">You can tick these once you check in.</p>
      ) : null}
    </Section>
  )
}

// Photos are the proof pack. Movers take damage check photos when they
// arrive; handyman jobs take before and after photos.
function PhotosCard({ job, disabled, run }: { job: Job; disabled: boolean; run: Run }) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [kind, setKind] = useState<PhotoKind>(job.trade === "moving" ? "existing_damage" : "before")
  // Picture previews stay in this tab only; saving pictures comes with storage in round 5.
  const [previews, setPreviews] = useState<Record<string, string>>({})
  const kinds: { key: PhotoKind; label: string }[] =
    job.trade === "moving"
      ? [
          { key: "existing_damage", label: "Damage check" },
          { key: "after", label: "After" },
        ]
      : [
          { key: "before", label: "Before" },
          { key: "after", label: "After" },
        ]
  const canAdd = !disabled && job.status !== "booked" && job.status !== "paid"

  function onFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ""
    if (!file) return
    const id = newId("ph")
    const label = kinds.find((item) => item.key === kind)?.label ?? "Photo"
    run((current, at) => addPhoto(current, { id, kind, caption: `${label} photo` }, at))
    setPreviews((current) => ({ ...current, [id]: URL.createObjectURL(file) }))
  }

  return (
    <Section title="Photos" aside={<span className="text-sm tabular-nums text-muted-foreground">{job.photos.length}</span>}>
      {job.photos.length > 0 ? (
        <ul className="mb-3 grid grid-cols-3 gap-2">
          {job.photos.map((photo) => (
            <li key={photo.id} className="overflow-hidden rounded-xl border border-border bg-muted">
              {previews[photo.id] ? (
                // eslint-disable-next-line @next/next/no-img-element -- a local preview, not a hosted image
                <img src={previews[photo.id]} alt={photo.caption} className="aspect-square w-full object-cover" />
              ) : (
                <div className="flex aspect-square w-full items-center justify-center text-muted-foreground">
                  <ImageIcon className="size-6" aria-hidden="true" />
                </div>
              )}
              <p className="truncate px-1.5 py-1 text-[11px] text-muted-foreground">{photo.caption}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mb-3 text-sm text-muted-foreground">No photos yet.</p>
      )}
      {canAdd ? (
        <div className="space-y-2">
          <div className="grid grid-cols-2 gap-2" role="group" aria-label="Photo type">
            {kinds.map((item) => (
              <button
                key={item.key}
                type="button"
                aria-pressed={kind === item.key}
                onClick={() => setKind(item.key)}
                className={cn(
                  "h-10 rounded-xl border text-sm font-medium",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  kind === item.key ? "border-primary bg-secondary text-foreground" : "border-border bg-background",
                )}
              >
                {item.label}
              </button>
            ))}
          </div>
          <input ref={inputRef} type="file" accept="image/*" capture="environment" className="sr-only" onChange={onFile} tabIndex={-1} aria-hidden="true" />
          <Button variant="outline" className="h-12 w-full rounded-xl" onClick={() => inputRef.current?.click()}>
            <Camera className="size-4" aria-hidden="true" />
            Take a photo
          </Button>
        </div>
      ) : null}
    </Section>
  )
}

// Extra work found on site. The customer okays it before it's done, so the
// bill at the end never surprises them.
function ExtraWorkCard({ job, disabled, run }: { job: Job; disabled: boolean; run: Run }) {
  const [description, setDescription] = useState("")
  const [price, setPrice] = useState("")
  const [error, setError] = useState("")
  const canAdd = !disabled && job.status === "in_progress"

  if (job.extraWork.length === 0 && !canAdd) return null

  function add(event: React.FormEvent) {
    event.preventDefault()
    const cents = parseDollars(price)
    if (Number.isNaN(cents)) {
      setError("Enter a price like 40 or 40.50.")
      return
    }
    setError("")
    run((current) => addExtraWork(current, { id: newId("x"), description, priceCents: cents }), "Added. Ask the customer to okay it before you start.")
    setDescription("")
    setPrice("")
  }

  return (
    <Section title="Extra work">
      {job.extraWork.length > 0 ? (
        <ul className="mb-3 space-y-2">
          {job.extraWork.map((extra) => (
            <li key={extra.id} className="rounded-xl border border-border bg-background p-3">
              <div className="flex items-start justify-between gap-2">
                <span className="text-sm font-medium text-foreground">{extra.description}</span>
                <span className="text-sm tabular-nums text-foreground">{formatCents(extra.priceCents)}</span>
              </div>
              {extra.approvedByCustomerAt ? (
                <p className="mt-1 flex items-center gap-1 text-xs text-emerald-700">
                  <Check className="size-3.5" aria-hidden="true" />
                  Customer okayed at {formatTime(extra.approvedByCustomerAt)}
                </p>
              ) : (
                <div className="mt-2 grid grid-cols-2 gap-2">
                  <Button size="sm" disabled={disabled} onClick={() => run((current, at) => approveExtraWork(current, extra.id, at), "The customer okayed it. It's on the bill now.")}>
                    Customer okayed
                  </Button>
                  <Button size="sm" variant="outline" disabled={disabled} onClick={() => run((current) => removeExtraWork(current, extra.id), "Taken off the job.")}>
                    Customer said no
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {canAdd ? (
        <form onSubmit={add} className="space-y-2">
          <label className="sr-only" htmlFor="extra-description">What's the extra work?</label>
          <Input id="extra-description" placeholder="What's the extra work?" value={description} onChange={(event) => setDescription(event.target.value)} className="h-11" />
          <div className="flex gap-2">
            <label className="sr-only" htmlFor="extra-price">Price in dollars</label>
            <Input id="extra-price" inputMode="decimal" placeholder="Price, like 40" value={price} onChange={(event) => setPrice(event.target.value)} className="h-11" />
            <Button type="submit" variant="outline" className="h-11 shrink-0" disabled={!description.trim() || !price.trim()}>
              <Plus className="size-4" aria-hidden="true" />
              Add
            </Button>
          </div>
          {error ? <p role="alert" className="text-xs text-rose-700">{error}</p> : null}
        </form>
      ) : null}
    </Section>
  )
}
