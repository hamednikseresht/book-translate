import { CheckCircle2, CircleDashed, Loader2, PauseCircle, AlertTriangle, Clock } from "lucide-react"
import { Badge } from "@/components/ui/misc"
import type { Counts } from "@/lib/api"

export const STATE: Record<string, { label: string; variant: "default" | "secondary" | "success" | "warning" | "destructive" | "outline"; icon: any }> = {
  new: { label: "Not started", variant: "outline", icon: CircleDashed },
  idle: { label: "Ready", variant: "outline", icon: CircleDashed },
  running: { label: "Running", variant: "default", icon: Loader2 },
  paused: { label: "Paused", variant: "warning", icon: PauseCircle },
  awaiting_glossary: { label: "Review glossary", variant: "warning", icon: Clock },
  done: { label: "Done", variant: "success", icon: CheckCircle2 },
  error: { label: "Error", variant: "destructive", icon: AlertTriangle },
  interrupted: { label: "Interrupted", variant: "warning", icon: PauseCircle },
}

export function StateBadge({ state }: { state?: string }) {
  const s = STATE[state || "idle"] || STATE.idle
  return (
    <Badge variant={s.variant}>
      <s.icon className={state === "running" ? "animate-spin" : ""} /> {s.label}
    </Badge>
  )
}

/** Overall completion across the LLM stages (weights reflect typical time spent). */
export function overall(progress: Record<string, Counts> | undefined) {
  if (!progress) return 0
  const w: Record<string, number> = { glossary: 0.1, translate: 0.45, review: 0.45 }
  let sum = 0
  for (const [k, wt] of Object.entries(w)) {
    const c = progress[k]
    if (c && c.total) sum += wt * (c.done / c.total)
  }
  return Math.round(sum * 100)
}

export function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: React.ReactNode }) {
  return (
    <div className="rounded-lg border bg-card p-4">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="mt-1 text-xs text-muted-foreground">{hint}</div>}
    </div>
  )
}

export function Empty({ icon: Icon, title, children }: { icon: any; title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center text-center gap-2 py-12 text-muted-foreground">
      <Icon className="size-8 opacity-60" />
      <div className="font-medium text-foreground">{title}</div>
      <div className="text-sm max-w-md">{children}</div>
    </div>
  )
}
