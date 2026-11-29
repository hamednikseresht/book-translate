import { useMemo, useState } from "react"
import { toast } from "sonner"
import { CloudDownload, Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge, Input, Label, Skeleton, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/misc"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/overlay"
import { api, usePoll, type Book, type BookSummary, type PriceRow, type Provider } from "@/lib/api"
import { num, usd } from "@/lib/utils"

export default function PricingPage() {
  const { data: books } = usePoll<BookSummary[]>("/api/books")
  const { data: ps } = usePoll<Provider[]>("/api/providers")
  const started = (books || []).filter(b => b.state !== "new")
  const [bookId, setBookId] = useState("")
  const bid = bookId || started[0]?.id || ""
  const { data, reload } = usePoll<{ rows: PriceRow[]; estimate: any }>(`/api/pricing?book=${encodeURIComponent(bid)}`)
  const { data: book } = usePoll<Book>(bid ? "/api/book/" + encodeURIComponent(bid) : null)
  const [prov, setProv] = useState("")
  const [q, setQ] = useState("")
  const [manual, setManual] = useState({ model: "", input: "", output: "" })

  const used = useMemo(() => {
    const m: Record<string, string[]> = {}
    for (const [st, s] of Object.entries(book?.settings || {})) if (s.model) (m[s.model] ||= []).push(st === "qa" ? "judge" : st === "qa2" ? "confirm" : st)
    return m
  }, [book])
  const rows = (data?.rows || []).filter(r => !q || r.model.toLowerCase().includes(q.toLowerCase()))
  const est = data?.estimate
  const imp = async () => {
    const r = await api<{ imported: number; skipped: string[] }>("/api/pricing/import", { body: { provider: prov } })
    toast.success(`Imported ${r.imported} prices`); reload()
  }
  const saveManual = async () => {
    await api("/api/prices", { body: manual }); toast.success("Price saved"); setManual({ model: "", input: "", output: "" }); reload()
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Pricing</h1>
        <p className="text-sm text-muted-foreground">USD per 1 million tokens, and what each model would cost for one of your books. Batch jobs are charged at 50%.</p>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Model prices</CardTitle>
          <CardDescription>Import the published list from your provider (New API / One API gateways), or set prices by hand.</CardDescription>
          <CardAction className="flex gap-2">
            <Select value={prov} onValueChange={setProv}>
              <SelectTrigger className="w-40"><SelectValue placeholder="Provider" /></SelectTrigger>
              <SelectContent>{(ps || []).filter(p => p.kind === "openai_compat" && !p.local).map(p => <SelectItem key={p.name} value={p.name}>{p.name}</SelectItem>)}</SelectContent>
            </Select>
            <Button disabled={!prov} onClick={imp}><CloudDownload /> Import prices</Button>
          </CardAction>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-wrap gap-3 items-center">
            <div className="relative w-60"><Search className="size-4 absolute left-2.5 top-2.5 text-muted-foreground" /><Input className="pl-8" placeholder="Filter models" value={q} onChange={e => setQ(e.target.value)} /></div>
            <div className="ml-auto flex items-center gap-2 text-sm">
              <Label className="text-muted-foreground font-normal">Cost columns for</Label>
              <Select value={bid} onValueChange={setBookId}>
                <SelectTrigger className="w-72"><SelectValue placeholder="Book" /></SelectTrigger>
                <SelectContent>{started.map(b => <SelectItem key={b.id} value={b.id}>{b.name.replace(/_/g, " ").slice(0, 60)}</SelectItem>)}</SelectContent>
              </Select>
            </div>
          </div>
          {est && <div className="text-xs text-muted-foreground">{num(est.source_tokens)} source tokens · judge sample {Math.round(est.profile.qa_sample_rate * 100)}% · estimates ±30%</div>}
          {!data ? <Skeleton className="h-96" /> : (
            <Table>
              <TableHeader><TableRow>
                <TableHead>Model</TableHead><TableHead className="text-right">Input</TableHead><TableHead className="text-right">Output</TableHead>
                {est && <><TableHead className="text-right">Translate book</TableHead><TableHead className="text-right">Quality check</TableHead></>}
                <TableHead>Source</TableHead><TableHead>Used for</TableHead>
              </TableRow></TableHeader>
              <TableBody>{rows.map(r => (
                <TableRow key={r.model} className={used[r.model] ? "bg-accent/40" : ""}>
                  <TableCell className="font-medium">{r.model}</TableCell>
                  <TableCell className="text-right tabular-nums">${r.input}</TableCell>
                  <TableCell className="text-right tabular-nums">${r.output}</TableCell>
                  {est && <><TableCell className="text-right tabular-nums">{usd(r.book_translate_usd)}</TableCell><TableCell className="text-right tabular-nums">{usd(r.book_judge_usd)}</TableCell></>}
                  <TableCell className="text-xs text-muted-foreground">{r.source || "config.yaml"}{r.note ? ` · ${r.note}` : ""}</TableCell>
                  <TableCell className="flex gap-1 flex-wrap">{(used[r.model] || []).map(u => <Badge key={u} variant="secondary">{u}</Badge>)}</TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Set a price by hand</CardTitle></CardHeader>
        <CardContent className="flex flex-wrap gap-2 items-end">
          <div className="grid gap-1.5"><Label>Model</Label><Input className="w-56" value={manual.model} onChange={e => setManual({ ...manual, model: e.target.value })} /></div>
          <div className="grid gap-1.5"><Label>Input $ / 1M</Label><Input className="w-28" type="number" step="0.01" value={manual.input} onChange={e => setManual({ ...manual, input: e.target.value })} /></div>
          <div className="grid gap-1.5"><Label>Output $ / 1M</Label><Input className="w-28" type="number" step="0.01" value={manual.output} onChange={e => setManual({ ...manual, output: e.target.value })} /></div>
          <Button variant="outline" disabled={!manual.model || !manual.input || !manual.output} onClick={saveManual}>Save price</Button>
        </CardContent>
      </Card>
    </div>
  )
}
