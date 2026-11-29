import { toast } from "sonner"
import { AlertTriangle, CheckCircle2, Circle, Loader2, RotateCcw, XCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge, Progress, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/misc"
import { api, usePoll, STAGE_LABEL, type Book, type Cost } from "@/lib/api"
import { cn, num, pct, usd } from "@/lib/utils"

export function OverviewTab({ book, base, reload }: { book: Book; base: string; reload: () => void }) {
  const { data: cost } = usePoll<Cost>(base + "/cost", 5000)
  const { data: est } = usePoll<any>(book.extracted ? base + "/estimate" : null)
  const c = book.counts
  const current = book.running ? book.job.stage : undefined
  const steps = [
    { key: "extract", done: book.extracted, detail: book.extract_stats ? `${book.extract_stats.pages} pages${book.extract_stats.ocr_pages?.length ? `, OCR on ${book.extract_stats.ocr_pages.length}` : ""}` : "" },
    { key: "glossary", counts: c.glossary, detail: book.glossary_approved ? "approved" : c.glossary?.total ? "needs approval" : "" },
    { key: "translate", counts: c.translate },
    { key: "review", counts: c.review },
    { key: "qa", counts: c.qa, optional: true },
    { key: "render", done: book.outputs.length > 0, detail: book.outputs.length ? book.outputs.length + " files" : "" },
  ]

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader><CardTitle>Pipeline</CardTitle><CardDescription>Each step saves its work; a stopped job continues where it left off.</CardDescription></CardHeader>
        <CardContent className="flex flex-col">
          {steps.map((s, i) => {
            const total = s.counts?.total || 0
            const done = s.counts ? s.counts.done : 0
            const finished = s.done ?? (total > 0 && done === total)
            const active = current === s.key
            const failed = s.counts?.failed || 0
            const Icon = active ? Loader2 : failed ? AlertTriangle : finished ? CheckCircle2 : Circle
            return (
              <div key={s.key} className="flex gap-3">
                <div className="flex flex-col items-center">
                  <Icon className={cn("size-5 mt-0.5", active && "animate-spin text-primary", finished && !failed && "text-success", failed > 0 && "text-warning", !finished && !active && "text-muted-foreground/50")} />
                  {i < steps.length - 1 && <div className="w-px flex-1 bg-border my-1" />}
                </div>
                <div className="flex-1 pb-4 min-w-0">
                  <div className="flex items-center gap-2 text-sm font-medium">
                    {STAGE_LABEL[s.key]} {s.optional && <Badge variant="outline">optional</Badge>}
                    {failed > 0 && <Badge variant="warning">{failed} failed</Badge>}
                    <span className="ml-auto text-xs text-muted-foreground tabular-nums">{s.counts && total ? `${done} / ${total} chunks` : s.detail}</span>
                  </div>
                  {s.counts && total > 0 && <Progress value={pct(done, total)} className="mt-2" indicatorClassName={finished ? "bg-success" : undefined} />}
                  {s.counts && s.detail && <div className="text-xs text-muted-foreground mt-1">{s.detail}</div>}
                </div>
              </div>
            )
          })}
        </CardContent>
      </Card>

      <div className="flex flex-col gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Cost</CardTitle>
            <CardDescription>Actual spend from recorded tokens</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <div className="text-3xl font-semibold tabular-nums">{cost ? usd(cost.total_usd) : "—"}</div>
            {cost && !cost.complete && <div className="text-xs text-destructive">No price for {cost.missing_prices.join(", ")}: add it on the Pricing page.</div>}
            {cost && Object.entries(cost.stages).map(([st, s]) => s.rows.map(r => (
              <div key={st + r.model} className="flex items-center justify-between text-sm">
                <span className="text-muted-foreground">{STAGE_LABEL[st] || st} <span className="text-xs">· {r.model}</span></span>
                <span className="tabular-nums">{usd(r.usd)}</span>
              </div>
            )))}
            {cost && <div className="text-xs text-muted-foreground">{num(cost.tokens_in)} input · {num(cost.tokens_out)} output tokens</div>}
          </CardContent>
        </Card>
        {est && (
          <Card>
            <CardHeader><CardTitle>Estimate</CardTitle><CardDescription>{num(est.source_tokens)} source tokens · {num(est.segments)} paragraphs</CardDescription></CardHeader>
            <CardContent className="flex flex-col gap-1.5 text-sm">
              {Object.entries(est.stages as Record<string, any>).map(([k, v]) => (
                <div key={k} className="flex justify-between"><span className="text-muted-foreground">{STAGE_LABEL[k]} <span className="text-xs">· {v.model}</span></span><span className="tabular-nums">{v.usd == null ? "no price" : usd(v.usd)}</span></div>
              ))}
              <div className="flex justify-between font-medium border-t pt-1.5 mt-1"><span>Whole book</span><span className="tabular-nums">{usd(est.total_usd)}</span></div>
            </CardContent>
          </Card>
        )}
      </div>

      {book.failed.length > 0 && (
        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle>Failed chunks</CardTitle>
            <CardDescription>These failed after all retries. Retry them, or edit the text in the Translation tab.</CardDescription>
            <CardAction><Button size="sm" variant="outline" onClick={async () => { await api(base + "/retry_failed", { body: {} }); toast.success("Queued again — press Resume"); reload() }}><RotateCcw /> Retry all</Button></CardAction>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader><TableRow><TableHead>Stage</TableHead><TableHead>Paragraphs</TableHead><TableHead>Error</TableHead></TableRow></TableHeader>
              <TableBody>{book.failed.map(f => (
                <TableRow key={f.id}><TableCell>{STAGE_LABEL[f.stage]}</TableCell><TableCell className="tabular-nums">{f.segs[0]}{f.segs.length > 1 ? `–${f.segs[f.segs.length - 1]}` : ""}</TableCell><TableCell className="text-destructive text-xs">{f.error}</TableCell></TableRow>
              ))}</TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {book.health && (
        <Card className="lg:col-span-3">
          <CardHeader><CardTitle>Health check</CardTitle><CardDescription>Runs automatically before every job.</CardDescription></CardHeader>
          <CardContent className="grid gap-x-6 gap-y-1.5 md:grid-cols-2 text-sm">
            {book.health.map(h => (
              <div key={h.name} className="flex items-start gap-2">
                {h.ok ? <CheckCircle2 className="size-4 mt-0.5 text-success shrink-0" /> : <XCircle className={cn("size-4 mt-0.5 shrink-0", h.required ? "text-destructive" : "text-muted-foreground")} />}
                <div className="min-w-0"><div>{h.name}</div><div className="text-xs text-muted-foreground break-words">{h.detail}</div></div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
