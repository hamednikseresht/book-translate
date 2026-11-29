import { useMemo, useState } from "react"
import { toast } from "sonner"
import { BadgeCheck, Download, Plus, Search, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge, Input, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/misc"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/overlay"
import { api, usePoll, type Book, type BookSummary, type GlossaryRow } from "@/lib/api"
import { Empty } from "@/components/common"

const PAGE = 100

export function GlossaryTab({ book, base, reload }: { book: Book; base: string; reload: () => void }) {
  const { data: rows, reload: reloadRows, setData } = usePoll<GlossaryRow[]>(base + "/glossary")
  const { data: books } = usePoll<BookSummary[]>("/api/books")
  const [q, setQ] = useState("")
  const [onlyNew, setOnlyNew] = useState(false)
  const [page, setPage] = useState(0)
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [newTerm, setNewTerm] = useState({ term: "", fa: "" })
  const [from, setFrom] = useState("")

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase()
    return (rows || []).filter(r => (!onlyNew || !r.approved) && (!s || r.term.toLowerCase().includes(s) || r.fa.includes(q.trim())))
  }, [rows, q, onlyNew])
  const shown = filtered.slice(page * PAGE, page * PAGE + PAGE)
  const newCount = (rows || []).filter(r => !r.approved).length
  const awaiting = book.job.state === "awaiting_glossary"

  const save = async (approve: boolean) => {
    const changed = Object.entries(edits).map(([term, fa]) => ({ term, fa }))
    await api(base + "/glossary", { body: { rows: changed, approve } })
    setEdits({})
    reloadRows(); reload()
    if (approve) {
      toast.success("Glossary approved")
      if (awaiting) { await api(base + "/autopilot", { body: {} }); toast.success("Translation continues") }
    } else toast.success(`Saved ${changed.length} change(s)`)
  }
  const add = async () => {
    if (!newTerm.term || !newTerm.fa) return
    await api(base + "/glossary", { body: { rows: [newTerm] } })
    setNewTerm({ term: "", fa: "" }); reloadRows()
  }
  const del = async (term: string) => {
    await api(base + "/glossary", { body: { rows: [{ term, delete: true }] } })
    setData((rows || []).filter(r => r.term !== term))
  }
  const importFrom = async () => {
    const r = await api<{ imported: number }>(base + "/glossary/import", { body: { from } })
    toast.success(`Imported ${r.imported} approved terms`); reloadRows()
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Glossary <span className="text-muted-foreground font-normal text-sm">({rows?.length ?? 0} terms{newCount ? `, ${newCount} not yet approved` : ""})</span></CardTitle>
        <CardDescription>Every term here is translated the same way throughout the book. Key terms also get the English original as a footnote and appear in the glossary at the end.</CardDescription>
        <CardAction className="flex gap-2">
          <Button variant="outline" disabled={!Object.keys(edits).length} onClick={() => save(false)}>Save</Button>
          <Button onClick={() => save(true)}><BadgeCheck /> {awaiting ? "Approve & continue" : "Approve all"}</Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {awaiting && <div className="rounded-md border border-warning/50 bg-warning/10 p-3 text-sm">Translation is waiting for you. Check the new terms, correct any you disagree with, then press <b>Approve &amp; continue</b>.</div>}
        <div className="flex flex-wrap gap-2 items-center">
          <div className="relative w-64"><Search className="size-4 absolute left-2.5 top-2.5 text-muted-foreground" /><Input className="pl-8" placeholder="Search English or Persian" value={q} onChange={e => { setQ(e.target.value); setPage(0) }} /></div>
          <Button variant={onlyNew ? "secondary" : "ghost"} size="sm" onClick={() => { setOnlyNew(!onlyNew); setPage(0) }}>Only not approved</Button>
          <div className="ml-auto flex gap-2 items-center">
            <Select value={from} onValueChange={setFrom}>
              <SelectTrigger className="w-56"><SelectValue placeholder="Import terms from another book" /></SelectTrigger>
              <SelectContent>{(books || []).filter(b => b.id !== book.id).map(b => <SelectItem key={b.id} value={b.id}>{b.name.replace(/_/g, " ").slice(0, 60)}</SelectItem>)}</SelectContent>
            </Select>
            <Button variant="outline" disabled={!from} onClick={importFrom}><Download /> Import</Button>
          </div>
        </div>
        <div className="flex gap-2">
          <Input placeholder="English term" value={newTerm.term} onChange={e => setNewTerm({ ...newTerm, term: e.target.value })} className="max-w-60" />
          <Input placeholder="Persian rendering" value={newTerm.fa} onChange={e => setNewTerm({ ...newTerm, fa: e.target.value })} className="fa max-w-60" />
          <Button variant="outline" onClick={add}><Plus /> Add term</Button>
        </div>
        {!rows?.length ? <Empty icon={Search} title="No terms yet">Run "Build glossary" from the Steps menu.</Empty> : (
          <>
            <Table>
              <TableHeader><TableRow><TableHead>English</TableHead><TableHead className="text-right">Persian</TableHead><TableHead>Note</TableHead><TableHead className="w-10" /></TableRow></TableHeader>
              <TableBody>{shown.map(r => (
                <TableRow key={r.term}>
                  <TableCell className="font-medium">{r.term} {!r.approved && <Badge variant="warning" className="ml-1">new</Badge>}</TableCell>
                  <TableCell><Input className="fa h-8" value={edits[r.term] ?? r.fa} onChange={e => setEdits({ ...edits, [r.term]: e.target.value })} /></TableCell>
                  <TableCell className="text-xs text-muted-foreground max-w-64 truncate">{r.note}</TableCell>
                  <TableCell><Button variant="ghost" size="icon" aria-label="Delete term" onClick={() => del(r.term)}><Trash2 /></Button></TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
            <div className="flex items-center justify-between text-sm text-muted-foreground">
              <span>{filtered.length} matching</span>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
                <Button size="sm" variant="outline" disabled={(page + 1) * PAGE >= filtered.length} onClick={() => setPage(page + 1)}>Next</Button>
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
