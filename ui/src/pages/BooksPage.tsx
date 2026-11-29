import { useRef, useState } from "react"
import { toast } from "sonner"
import { BookPlus, FileText, Library, Upload } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress, Skeleton } from "@/components/ui/misc"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/overlay"
import { api, usePoll, type BookSummary } from "@/lib/api"
import { usd } from "@/lib/utils"
import { Empty, Stat, StateBadge, overall } from "@/components/common"
import { go } from "@/App"

export default function BooksPage() {
  const { data: books, reload, loading } = usePoll<BookSummary[]>("/api/books", 4000)
  const spent = (books || []).reduce((a, b) => a + (b.cost?.usd || 0), 0)
  const done = (books || []).filter(b => b.state === "done").length
  const running = (books || []).filter(b => b.state === "running").length

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Books</h1>
          <p className="text-sm text-muted-foreground">Add an English PDF, then translate it into a typeset Persian book.</p>
        </div>
        <div className="ml-auto"><UploadDialog onDone={reload} /></div>
      </div>

      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <Stat label="Books" value={books ? books.length : "—"} />
        <Stat label="Finished" value={books ? done : "—"} />
        <Stat label="Running now" value={books ? running : "—"} />
        <Stat label="Total spent" value={usd(spent)} hint="actual token cost" />
      </div>

      {loading && !books ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{[0, 1, 2].map(i => <Skeleton key={i} className="h-44" />)}</div>
      ) : !books?.length ? (
        <Card><CardContent><Empty icon={Library} title="No books yet">Upload a PDF to get started. Scanned PDFs work too: pages without text are read with OCR.</Empty></CardContent></Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {books.map(b => {
            const p = overall(b.progress)
            return (
              <Card key={b.id} className="cursor-pointer hover:shadow-md hover:border-ring/40 transition" onClick={() => go("/book/" + encodeURIComponent(b.id))}>
                <CardHeader>
                  <div className="flex items-start gap-3">
                    <div className="size-10 shrink-0 rounded-md bg-[#16324a] text-gold grid place-items-center"><FileText className="size-5" /></div>
                    <div className="min-w-0">
                      <CardTitle className="text-sm leading-snug line-clamp-2">{b.name.replace(/_/g, " ")}</CardTitle>
                      <CardDescription className="mt-1.5"><StateBadge state={b.state} /></CardDescription>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="flex flex-col gap-2">
                  <div className="flex justify-between text-xs text-muted-foreground"><span>Translation progress</span><span className="tabular-nums">{p}%</span></div>
                  <Progress value={p} />
                </CardContent>
                <CardFooter className="justify-between text-xs text-muted-foreground">
                  <span>{b.progress?.translate?.total ? `${b.progress.translate.total} chunks` : "not extracted"}</span>
                  <span className="tabular-nums">{b.cost ? usd(b.cost.usd) + (b.cost.complete ? "" : "+") : "—"}</span>
                </CardFooter>
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}

function UploadDialog({ onDone }: { onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const ref = useRef<HTMLInputElement>(null)
  const upload = async () => {
    if (!file) return
    setBusy(true)
    try {
      const fd = new FormData(); fd.append("file", file)
      const r = await api<{ id: string }>("/api/books/upload", { form: fd })
      toast.success("Book added")
      setOpen(false); setFile(null); onDone()
      go("/book/" + encodeURIComponent(r.id))
    } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button><BookPlus /> Add book</Button></DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add a book</DialogTitle>
          <DialogDescription>Choose an English PDF. It is copied into the <code>original</code> folder.</DialogDescription>
        </DialogHeader>
        <button type="button" onClick={() => ref.current?.click()}
          onDragOver={e => e.preventDefault()}
          onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) setFile(f) }}
          className="border-2 border-dashed rounded-lg p-8 flex flex-col items-center gap-2 text-sm text-muted-foreground hover:bg-muted/50 cursor-pointer">
          <Upload className="size-6" />
          {file ? <span className="text-foreground font-medium">{file.name}</span> : <span>Drop a PDF here or click to choose</span>}
        </button>
        <input ref={ref} type="file" accept="application/pdf,.pdf" hidden onChange={e => setFile(e.target.files?.[0] || null)} />
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button onClick={upload} disabled={!file || busy}>{busy ? "Uploading…" : "Add book"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
