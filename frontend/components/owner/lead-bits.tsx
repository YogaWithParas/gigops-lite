import { Globe, MessageSquare, PhoneMissed, Star } from "lucide-react"
import type { LeadSource, LeadStatus } from "@/lib/services/types"
import { cn } from "@/lib/utils"

export const sourceLabel: Record<LeadSource, string> = {
  missed_call: "Missed call",
  text: "Text",
  web_form: "Website form",
  thumbtack: "Thumbtack",
}

const sourceIcon = { missed_call: PhoneMissed, text: MessageSquare, web_form: Globe, thumbtack: Star }

export function SourceIcon({ source, className }: { source: LeadSource; className?: string }) {
  const Icon = sourceIcon[source]
  return <Icon className={cn("size-4", className)} aria-hidden="true" />
}

export const leadStatusLabel: Record<LeadStatus, string> = {
  new: "New",
  auto_replied: "First text sent",
  waiting_for_photos: "Waiting for photos",
  ready_to_quote: "Ready to quote",
  quoted: "Quote sent",
  won: "Booked",
  lost: "Lost",
}

const tone: Record<LeadStatus, string> = {
  new: "bg-rose-100 text-rose-800",
  auto_replied: "bg-muted text-muted-foreground",
  waiting_for_photos: "bg-muted text-muted-foreground",
  ready_to_quote: "bg-amber-100 text-amber-900",
  quoted: "bg-sky-100 text-sky-800",
  won: "bg-emerald-100 text-emerald-800",
  lost: "bg-muted text-muted-foreground line-through",
}

export function LeadStatusBadge({ status }: { status: LeadStatus }) {
  return (
    <span className={cn("inline-flex h-6 shrink-0 items-center rounded-full px-2.5 text-xs font-medium", tone[status])}>
      {leadStatusLabel[status]}
    </span>
  )
}
