import { useState } from "react"
import { toast } from "sonner"
import { ChevronLeft, ChevronRight, Pencil } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge, Skeleton, Textarea } from "@/components/ui/misc"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/overlay"
import { api, usePoll, type Book, type Segment } from "@/lib/api"

const LIMIT = 25

export function ViewerTab({ book, base }: { book: Book; base: string }) {
  const [chapter, setChapter] = useState<string>(book.chapters[0] ? String(book.chapters[0].no) : "")
  const [offset, setOffset] = useState(0)
  const url = `${base}/segments?limit=${LIMIT}&offset=${offset}${chapter ? `&chapter=${chapter}` : ""}`
  const { data, reload } = usePoll<{ total: number; rows: Segment[] }>(url)
  const [edit, setEdit] = useState<Segment | null>(null)
  const [text, setText] = useState("")

  const saveEdit = async () => {
    if (!edit) return
    await api(`${base}/segment/${edit.id}`, { body: { manual: text } })
    toast.success("Saved. It will be used in the next PDF.")
    setEdit(null); reload()
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Translation</CardTitle>
        <CardDescription>English and Persian side by side. Your edits always win over the model's text.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap gap-2 items-center">
          <Select value={chapter} onValueChange={v => { setChapter(v); setOffset(0) }}>
            <SelectTrigger className="w-80"><SelectValue placeholder="Chapter" /></SelectTrigger>
            <SelectContent>{book.chapters.map(c => <SelectItem key={c.no} value={String(c.no)}>{c.no}. {c.title}</SelectItem>)}</SelectContent>
          </Select>
          <div className="ml-auto flex items-center gap-2 text-sm text-muted-foreground">
            <Button size="icon" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - LIMIT))} aria-label="Previous"><ChevronLeft /></Button>
            <span className="tabular-nums">{offset + 1}–{offset + (data?.rows.length || 0)}</span>
            <Button size="icon" variant="outline" disabled={!data || data.rows.length < LIMIT} onClick={() => setOffset(offset + LIMIT)} aria-label="Next"><ChevronRight /></Button>
          </div>
        </div>
        {!data ? <Skeleton className="h-96" /> : (
          <div className="flex flex-col divide-y rounded-lg border">
            {data.rows.map(s => {
              const fa = s.manual || s.final || s.draft
              return (
                <div key={s.id} className="grid md:grid-cols-2 gap-4 p-4 group">
                  <div className="text-sm leading-relaxed">
                    <div className="flex gap-1.5 mb-1.5"><Badge variant="outline">p. {s.page}</Badge><Badge variant="secondary">{s.kind}</Badge>{s.keep_latin ? <Badge variant="outline">not translated</Badge> : null}</div>
                    <div className={s.kind.startsWith("h") ? "font-semibold" : ""}>{s.src}</div>
                  </div>
                  <div className="relative">
                    <div className="flex gap-1.5 mb-1.5 justify-end">
                      {s.manual ? <Badge variant="warning">edited</Badge> : s.final ? <Badge variant="success">reviewed</Badge> : s.draft ? <Badge variant="secondary">draft</Badge> : <Badge variant="outline">not translated yet</Badge>}
                      <Button size="sm" variant="ghost" className="h-6 opacity-0 group-hover:opacity-100 focus:opacity-100" onClick={() => { setEdit(s); setText(fa || "") }}><Pencil className="size-3.5" /> Edit</Button>
                    </div>
                    <div className={"fa-book text-[15px] " + (s.kind.startsWith("h") ? "font-bold" : "")}>{fa || <span className="text-muted-foreground">—</span>}</div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </CardContent>
      <Dialog open={!!edit} onOpenChange={o => !o && setEdit(null)}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader><DialogTitle>Edit translation</DialogTitle><DialogDescription className="line-clamp-4">{edit?.src}</DialogDescription></DialogHeader>
          <Textarea className="fa-book min-h-56 text-[15px]" value={text} onChange={e => setText(e.target.value)} />
          <DialogFooter>
            <Button variant="outline" onClick={() => setEdit(null)}>Cancel</Button>
            <Button onClick={saveEdit}>Save edit</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}
