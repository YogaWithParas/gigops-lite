import { CalendarClock, CheckCircle2, Clock, Loader2, Send } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { WorkflowStepper } from "@/components/workflow-stepper"
import { formatDue, formatMoney, workerStatusLabel } from "@/lib/format"
import { TASK_STAGES, getTaskFlag, getTaskStageIndex, getTaskStageSubLabel } from "@/lib/workflow-stages"
import type { TaskItem } from "@/lib/types"
import { cn } from "@/lib/utils"

// Deliberately not TaskDetailPanel: that component exposes assignment and QA
// actions that belong to Ops. A worker can only see their task and submit it.
function statusStyle(status: TaskItem["status"]) {
  switch (status) {
    case "approved":
    case "queued_for_payout":
    case "paid":
      return "bg-emerald-100 text-emerald-800"
    case "correction_needed":
      return "bg-amber-100 text-amber-800"
    case "escalated":
      return "bg-rose-100 text-rose-800"
    default:
      return "bg-secondary text-secondary-foreground"
  }
}

function actionLabel(status: TaskItem["status"]) {
  switch (status) {
    case "assigned":
      return "Submit for review"
    case "correction_needed":
      return "Resubmit for review"
    case "in_review":
      return "Submitted, awaiting QA"
    case "escalated":
      return "Escalated, awaiting ops"
    case "approved":
    case "queued_for_payout":
    case "paid":
      return "Completed"
    default:
      return "No action needed yet"
  }
}

export function WorkerTaskCard({
  task,
  onSubmitForReview,
  isSubmitting,
  isBusy,
}: {
  task: TaskItem
  onSubmitForReview: (taskId: string) => void
  // True only for the card whose submit is in flight.
  isSubmitting: boolean
  // True while any submit is in flight, so two submits never overlap.
  isBusy: boolean
}) {
  const canSubmitForReview = task.status === "assigned" || task.status === "correction_needed"
  const stageIndex = getTaskStageIndex(task.status)
  const stage = TASK_STAGES[stageIndex]
  const flag = getTaskFlag(task.status)
  const subLabel = getTaskStageSubLabel(task.status)
  const isDone = task.status === "approved" || task.status === "queued_for_payout" || task.status === "paid"

  return (
    <Card className={cn(task.status === "correction_needed" && "ring-1 ring-amber-300")}>
      <CardContent className="space-y-4 p-4 sm:p-5">
        {/* Title row: what the task is and where it stands */}
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="font-semibold leading-snug text-foreground">{task.title}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {task.id} · {task.jobId}
            </p>
          </div>
          <Badge className={statusStyle(task.status)}>{workerStatusLabel(task.status)}</Badge>
        </div>

        {/* The two facts a worker checks first: what it pays and when it's due */}
        <div className="flex items-end justify-between gap-3">
          <div>
            <p className="text-xs text-muted-foreground">Pays</p>
            <p className="text-2xl font-semibold tracking-tight text-foreground">{formatMoney(task.payoutAmount)}</p>
          </div>
          <div className="space-y-1 text-right text-sm">
            <p className="flex items-center justify-end gap-1.5 text-foreground">
              <CalendarClock className="size-4 text-muted-foreground" aria-hidden="true" />
              <span className="sr-only">Due </span>
              {formatDue(task.dueAt)}
            </p>
            <p className="flex items-center justify-end gap-1.5 text-muted-foreground">
              <Clock className="size-4" aria-hidden="true" />
              About {task.estimatedMinutes} min
            </p>
          </div>
        </div>

        {/* Progress: a compact bar on phones, the full five-step tracker from sm up */}
        <div className="sm:hidden">
          <div className="mb-1.5 flex items-center justify-between text-xs">
            <span className="font-medium text-foreground">{stage?.label ?? "Queued"}</span>
            <span className="text-muted-foreground">
              Step {stageIndex + 1} of {TASK_STAGES.length}
            </span>
          </div>
          <Progress value={((stageIndex + 1) / TASK_STAGES.length) * 100} aria-label="Task progress" />
          {flag || subLabel ? (
            <p className="mt-1.5 text-xs text-muted-foreground">{flag?.label ?? subLabel}</p>
          ) : null}
        </div>
        <div className="hidden sm:block">
          <WorkflowStepper stages={TASK_STAGES} currentIndex={stageIndex} flag={flag} subLabel={subLabel} />
        </div>

        <ul className="flex flex-wrap gap-1.5" aria-label="Skills needed">
          {task.requiredSkills.length > 0 ? (
            task.requiredSkills.map((skill) => (
              <li key={skill} className="rounded-full bg-muted px-2.5 py-1 text-xs text-muted-foreground">
                {skill}
              </li>
            ))
          ) : (
            <li className="text-xs text-muted-foreground">No skills listed</li>
          )}
        </ul>

        {task.notes ? <p className="text-sm leading-relaxed text-muted-foreground">{task.notes}</p> : null}

        <Button
          type="button"
          variant={canSubmitForReview ? "default" : "secondary"}
          className="h-12 w-full text-base sm:h-10 sm:text-sm"
          disabled={!canSubmitForReview || isBusy}
          onClick={() => onSubmitForReview(task.id)}
        >
          {isSubmitting ? (
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          ) : isDone ? (
            <CheckCircle2 className="size-4" aria-hidden="true" />
          ) : (
            <Send className="size-4" aria-hidden="true" />
          )}
          {isSubmitting ? "Submitting..." : actionLabel(task.status)}
        </Button>
      </CardContent>
    </Card>
  )
}
