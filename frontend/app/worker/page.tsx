"use client"

import { useEffect, useMemo, useState } from "react"
import { CheckCircle2, ListTodo, Send } from "lucide-react"
import { PageHeader } from "@/components/page-header"
import { StatCard } from "@/components/stat-card"
import { WorkerTaskCard } from "@/components/worker-task-card"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { gigWorkers } from "@/lib/gig-data"
import { getAgents, getTasks, updateTaskLifecycleStatus } from "@/lib/api-client"
import { usePersona } from "@/lib/persona-context"
import type { GigWorker, TaskItem } from "@/lib/types"
import { workerBucket, type WorkerBucket } from "@/lib/format"
import { cn } from "@/lib/utils"

const bucketTabs: { key: WorkerBucket; label: string }[] = [
  { key: "todo", label: "To do" },
  { key: "waiting", label: "Waiting" },
  { key: "done", label: "Done" },
]

// Fix requests first (the worker owes QA a change), then the nearest due date.
function sortForWorker(a: TaskItem, b: TaskItem) {
  const aFix = a.status === "correction_needed" ? 0 : 1
  const bFix = b.status === "correction_needed" ? 0 : 1
  if (aFix !== bFix) return aFix - bFix
  return a.dueAt.localeCompare(b.dueAt)
}

export default function WorkerPage() {
  const { workerId, setWorkerId } = usePersona()
  const [workers, setWorkers] = useState<GigWorker[]>(gigWorkers)
  const [tasksData, setTasksData] = useState<TaskItem[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [submittingId, setSubmittingId] = useState<string | null>(null)
  const [bucket, setBucket] = useState<WorkerBucket>("todo")
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")

  useEffect(() => {
    let cancelled = false

    async function load() {
      setIsLoading(true)

      try {
        const [nextWorkers, nextTasks] = await Promise.all([getAgents(), getTasks()])
        if (cancelled) return

        setWorkers(nextWorkers)
        setTasksData(nextTasks)
      } catch (err) {
        if (cancelled) return
        console.error("Failed to load worker view", err)
      } finally {
        if (cancelled) return
        setIsLoading(false)
      }
    }

    load()

    return () => {
      cancelled = true
    }
  }, [])

  const myTasks = useMemo(() => tasksData.filter((task) => task.assignedWorkerId === workerId), [tasksData, workerId])
  const activeCount = myTasks.filter(
    (task) => task.status === "assigned" || task.status === "in_review" || task.status === "correction_needed",
  ).length
  const doneCount = myTasks.filter(
    (task) => task.status === "approved" || task.status === "queued_for_payout" || task.status === "paid",
  ).length
  const currentWorker = workers.find((worker) => worker.id === workerId)
  const bucketCounts: Record<WorkerBucket, number> = { todo: 0, waiting: 0, done: 0 }
  for (const task of myTasks) bucketCounts[workerBucket(task.status)] += 1
  const visibleTasks = myTasks.filter((task) => workerBucket(task.status) === bucket).sort(sortForWorker)
  const emptyMessage: Record<WorkerBucket, string> = {
    todo: "Nothing to do right now. New tasks show up here when ops assigns them.",
    waiting: "Nothing waiting on QA or ops.",
    done: "No finished tasks yet.",
  }

  async function handleSubmitForReview(taskId: string) {
    setSubmittingId(taskId)
    setError("")
    setNotice("")

    try {
      const updated = await updateTaskLifecycleStatus(taskId, "in_review")
      setTasksData((current) => current.map((task) => (task.id === updated.id ? { ...task, ...updated } : task)))
      // The card leaves the To do list, so say where it went.
      setNotice(`${taskId} was sent to QA. You'll find it under Waiting.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit task for review")
    } finally {
      setSubmittingId(null)
    }
  }

  return (
    <>
      <PageHeader
        title="My Tasks"
        description="Tasks assigned to you. Submit your work when it's ready for QA review."
      >
        <div className="flex w-full flex-col gap-1.5 sm:w-auto">
          <Label htmlFor="worker-picker" className="text-xs font-medium text-muted-foreground">
            Demo as worker
          </Label>
          <Select value={workerId} onValueChange={(value) => value && setWorkerId(value)}>
            <SelectTrigger id="worker-picker" className="w-full bg-card sm:w-56">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {workers.map((worker) => (
                <SelectItem key={worker.id} value={worker.id}>
                  {worker.name} ({worker.id})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </PageHeader>

      {/* On phones the filter tabs below carry the counts, so the big cards start at sm */}
      <section aria-label="My task metrics" className="hidden gap-4 sm:grid sm:grid-cols-3">
        <StatCard label="My tasks" value={myTasks.length} hint={currentWorker?.name ?? "Select a worker"} icon={ListTodo} />
        <StatCard label="Active" value={activeCount} hint="Assigned, in review, or needs correction" icon={Send} />
        <StatCard label="Done" value={doneCount} hint="Approved or paid" icon={CheckCircle2} />
      </section>

      <div
        role="tablist"
        aria-label="Filter my tasks"
        className="sticky top-0 z-10 -mx-4 flex gap-2 bg-background/95 px-4 py-2 backdrop-blur sm:static sm:mx-0 sm:mt-6 sm:bg-transparent sm:px-0 sm:backdrop-blur-none"
      >
        {bucketTabs.map((tab) => {
          const selected = bucket === tab.key
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => {
                setBucket(tab.key)
                setNotice("")
              }}
              className={cn(
                "flex h-10 flex-1 items-center justify-center gap-2 rounded-full border text-sm font-medium transition-colors sm:flex-none sm:px-4",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                selected
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-card text-foreground hover:bg-muted",
              )}
            >
              {tab.label}
              <span
                className={cn(
                  "min-w-5 rounded-full px-1.5 text-xs tabular-nums",
                  selected ? "bg-primary-foreground/20" : "bg-muted text-muted-foreground",
                )}
              >
                {bucketCounts[tab.key]}
              </span>
            </button>
          )
        })}
      </div>

      {error ? (
        <p role="alert" className="mt-4 text-sm text-rose-700">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p role="status" className="mt-4 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          {notice}
        </p>
      ) : null}

      <div className="mt-4 space-y-4" role="tabpanel" aria-live="polite">
        {isLoading ? <p className="text-sm text-muted-foreground">Loading your tasks...</p> : null}
        {!isLoading && visibleTasks.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
            {emptyMessage[bucket]}
          </p>
        ) : null}
        {visibleTasks.map((task) => (
          <WorkerTaskCard
            key={task.id}
            task={task}
            onSubmitForReview={handleSubmitForReview}
            isSubmitting={submittingId === task.id}
            isBusy={submittingId !== null}
          />
        ))}
      </div>
    </>
  )
}
