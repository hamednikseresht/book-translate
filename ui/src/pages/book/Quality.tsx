import { useState } from "react"
import { toast } from "sonner"
import { BadgeCheck, CheckCheck, RefreshCcw, ShieldCheck, Sparkles, Undo2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge, Progress, Skeleton, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/misc"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Tip } from "@/components/ui/overlay"
import { api, usePoll, type Book, type QaReport } from "@/lib/api"
import { Empty, Stat } from "@/components/common"
import { cn } from "@/lib/utils"

const score = (v: number | null | undefined) => v == null ? "—" : v.toFixed(2)
const tone = (v: number | null | undefined) => v == null ? "" : v >= 4.5 ? "text-success" : v >= 3.5 ? "" : "text-destructive"

export function QualityTab({ book, base, reload }: { book: Book; base: string; reload: () => void }) {
  const { data: r, reload: reloadR } = usePoll<QaReport>(base + "/qa", book.running ? 5000 : 0)
  const [rate, setRate] = useState("0.15")
  const judge = book.settings.qa

  const run = async () => { await api(base + "/qa/run", { body: { sample_rate: Number(rate) } }); toast.success("Quality check started"); reload() }
  const applySafe = async (ids?: number[]) => {
    const res = await api<{ applied: number; rejected: { id: number; reason: string }[] }>(base + "/qa/apply_fix", { body: { ids: ids || r!.flagged.filter(f => f.fixed).map(f => f.id), validate: true } })
    toast.success(`Applied ${res.applied} fix(es)` + (res.rejected.length ? `, rejected ${res.rejected.length} that failed the checks` : ""))
    reloadR()
  }
  const rejudge = async (ids: number[]) => { await api(base + "/qa/rejudge", { body: { ids } }); toast.success("Re-checking " + ids.length + " paragraph(s)"); reload() }
  const retranslate = async (ids: number[]) => { await api(base + "/qa/retranslate", { body: { ids } }); toast.success("Translating again"); reload() }

  if (!r) return <Skeleton className="h-96" />
  const edited = r.flagged.filter(f => f.edited_since).map(f => f.id)

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle>Quality check</CardTitle>
          <CardDescription>
            An independent model scores a sample of paragraphs for accuracy, completeness, terminology and fluency.
            Judge: <b>{judge?.model}</b>{judge?.fallbacks?.length ? <> (fallback: {judge.fallbacks.join(", ")})</> : null}. Each run stops itself at the spending cap.
          </CardDescription>
          <CardAction className="flex gap-2 items-center">
            <Select value={rate} onValueChange={setRate}>
              <SelectTrigger className="w-32"><SelectValue /></SelectTrigger>
              <SelectContent>{["0.1", "0.15", "0.3", "0.5", "1"].map(v => <SelectItem key={v} value={v}>{Math.round(Number(v) * 100)}% sample</SelectItem>)}</SelectContent>
            </Select>
            <Button onClick={run} disabled={book.running}><Sparkles /> Run check</Button>
          </CardAction>
        </CardHeader>
        <CardContent>
          {!r.judged ? <Empty icon={ShieldCheck} title="Not checked yet">Run a check after translation. 15% is usually enough and costs a few cents.</Empty> : (
            <div className="grid gap-3 grid-cols-2 lg:grid-cols-5">
              <Stat label="Print-ready" value={r.print_ready_share == null ? "—" : Math.round(r.print_ready_share * 100) + "%"} hint="score 4 or 5" />
              <Stat label="Overall" value={<span className={tone(r.averages.overall)}>{score(r.averages.overall)}</span>} hint="out of 5" />
              <Stat label="Accuracy" value={<span className={tone(r.averages.accuracy)}>{score(r.averages.accuracy)}</span>} />
              <Stat label="Fluency" value={<span className={tone(r.averages.fluency)}>{score(r.averages.fluency)}</span>} />
              <Stat label="Judged" value={`${Math.round(r.coverage * 100)}%`} hint={`${r.judged} of ${r.translated} paragraphs`} />
            </div>
          )}
        </CardContent>
      </Card>

      {r.chapters.length > 0 && (
        <Card>
          <CardHeader><CardTitle>By chapter</CardTitle></CardHeader>
          <CardContent>
            <Table>
              <TableHeader><TableRow><TableHead>Chapter</TableHead><TableHead className="w-48">Overall</TableHead><TableHead>Accuracy</TableHead><TableHead>Fluency</TableHead><TableHead>Judged</TableHead></TableRow></TableHeader>
              <TableBody>{r.chapters.map(c => (
                <TableRow key={String(c.no)}>
                  <TableCell className="max-w-80 truncate">{c.no ? `${c.no}. ${c.title}` : "Front matter"}</TableCell>
                  <TableCell><div className="flex items-center gap-2"><Progress value={((c.overall || 0) / 5) * 100} className="w-24" /><span className={cn("tabular-nums", tone(c.overall))}>{score(c.overall)}</span></div></TableCell>
                  <TableCell className={cn("tabular-nums", tone(c.accuracy))}>{score(c.accuracy)}</TableCell>
                  <TableCell className={cn("tabular-nums", tone(c.fluency))}>{score(c.fluency)}</TableCell>
                  <TableCell className="tabular-nums text-muted-foreground">{c.judged}</TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {r.judged > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Flagged paragraphs <span className="text-muted-foreground font-normal text-sm">({r.flagged.length}, score below {r.flag_below})</span></CardTitle>
            <CardDescription>Fixes are applied only if they pass the completeness and number checks, so a "fix" that drops a sentence is refused.</CardDescription>
            {r.flagged.length > 0 && (
              <CardAction className="flex gap-2">
                {edited.length > 0 && <Button variant="outline" onClick={() => rejudge(edited)}><RefreshCcw /> Re-check {edited.length} edited</Button>}
                <Button onClick={() => applySafe()}><CheckCheck /> Apply all safe fixes</Button>
              </CardAction>
            )}
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {!r.flagged.length && <Empty icon={BadgeCheck} title="Nothing flagged">Every judged paragraph scored 4 or higher.</Empty>}
            {r.flagged.map(f => (
              <div key={f.id} className="rounded-lg border p-4 flex flex-col gap-3">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge variant={f.scores.overall <= 2 ? "destructive" : "warning"}>score {f.scores.overall}</Badge>
                  <span className="text-muted-foreground">p. {f.page} · accuracy {f.scores.accuracy} · completeness {f.scores.completeness} · terms {f.scores.terminology} · fluency {f.scores.fluency}</span>
                  {f.edited_since && <Badge variant="secondary">edited since check</Badge>}
                  <div className="ml-auto flex gap-1.5">
                    <Tip content="Use the judge's corrected Persian (only if it passes the checks)"><Button size="sm" variant="outline" disabled={!f.fixed} onClick={() => applySafe([f.id])}><CheckCheck /> Apply fix</Button></Tip>
                    <Tip content="Translate and review this paragraph again"><Button size="sm" variant="ghost" onClick={() => retranslate([f.id])}><Undo2 /> Re-translate</Button></Tip>
                  </div>
                </div>
                <div className="grid md:grid-cols-2 gap-4">
                  <div className="text-sm leading-relaxed">
                    {f.en}
                    {f.back_translation && <div className="mt-2 text-xs text-muted-foreground"><b>What the Persian says:</b> {f.back_translation}</div>}
                  </div>
                  <div className="flex flex-col gap-2">
                    <div className="fa-book text-[15px]">{f.fa}</div>
                    <ul className="fa text-sm text-destructive list-disc pr-5">{f.issues.map((i, k) => <li key={k}>{i}</li>)}</ul>
                    {f.fixed && <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Judge's correction</summary><div className="fa-book text-[15px] mt-1 rounded-md bg-success/10 p-2">{f.fixed}</div></details>}
                  </div>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
