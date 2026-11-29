import { useState } from "react"
import { toast } from "sonner"
import {
  ArrowLeft, BookCheck, ChevronDown, Download, FileType2, FlaskConical, HeartPulse, Languages,
  ListChecks, Pause, Play, Printer, ScrollText, Settings2, Sparkles, Wand2,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Progress, Skeleton } from "@/components/ui/misc"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Tabs, TabsContent, TabsList, TabsTrigger,
} from "@/components/ui/overlay"
import { api, usePoll, type Book } from "@/lib/api"
import { StateBadge } from "@/components/common"
import { OverviewTab } from "@/pages/book/Overview"
import { GlossaryTab } from "@/pages/book/Glossary"
import { ViewerTab } from "@/pages/book/Viewer"
import { QualityTab } from "@/pages/book/Quality"
import { SettingsTab } from "@/pages/book/Settings"
import { LogTab } from "@/pages/book/Log"

export default function BookPage({ id }: { id: string }) {
  const base = "/api/book/" + encodeURIComponent(id)
  const { data: book, reload } = usePoll<Book>(base, 2500)
  const [tab, setTab] = useState("overview")
  const [sampleOpen, setSampleOpen] = useState(false)

  if (!book) return <div className="flex flex-col gap-4"><Skeleton className="h-10 w-96" /><Skeleton className="h-64" /></div>

  const j = book.job || {}
  const running = book.running
  const start = async (until: string, chapters?: number[]) => {
    await api(base + "/start", { body: { until, chapters } })
    toast.success("Started"); reload()
  }
  const autopilot = async () => { await api(base + "/autopilot", { body: {} }); toast.success("Autopilot started"); reload() }
  const pause = async () => { await api(base + "/stop", { body: {} }); toast("Pausing after the current requests…"); reload() }
  const health = async () => { toast.promise(api(base + "/health", { body: {} }).then(reload), { loading: "Checking…", success: "Health check finished", error: "Health check failed" }) }

  const resumable = ["paused", "error", "interrupted"].includes(j.state || "")
  const done = j.state === "done" && book.outputs.length > 0
  const primary = running
    ? <Button variant="secondary" onClick={pause}><Pause /> Pause</Button>
    : j.state === "awaiting_glossary"
      ? <Button onClick={() => setTab("glossary")}><ListChecks /> Review glossary</Button>
      : <Button onClick={autopilot}>{resumable ? <><Play /> Resume</> : done ? <><Sparkles /> Update book</> : <><Wand2 /> Translate whole book</>}</Button>

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-3">
        <a href="#/" className="text-sm text-muted-foreground hover:text-foreground inline-flex items-center gap-1 w-fit"><ArrowLeft className="size-4" /> Books</a>
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0">
            <h1 className="text-xl md:text-2xl font-semibold tracking-tight">{book.meta.title_en || book.name}</h1>
            <div className="fa text-muted-foreground mt-0.5" style={{ textAlign: "left" }}>{book.meta.title_fa}</div>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <StateBadge state={running ? "running" : j.state} />
            {primary}
            <DropdownMenu>
              <DropdownMenuTrigger asChild><Button variant="outline" disabled={running}>Steps <ChevronDown /></Button></DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={health}><HeartPulse /> Health check</DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={() => start("extract")}><ScrollText /> 1. Extract text</DropdownMenuItem>
                <DropdownMenuItem onClick={() => start("glossary")}><Languages /> 2. Build glossary</DropdownMenuItem>
                <DropdownMenuItem disabled={!book.chapters.length} onClick={() => setSampleOpen(true)}><FlaskConical /> Translate one chapter (sample)</DropdownMenuItem>
                <DropdownMenuItem onClick={() => start("review")}><BookCheck /> 3. Translate + review all</DropdownMenuItem>
                <DropdownMenuItem onClick={() => start("qa_only")}><Sparkles /> 4. Quality check</DropdownMenuItem>
                <DropdownMenuItem onClick={() => start("render_only")}><Printer /> 5. Typeset PDF + DOCX</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            {book.outputs.length > 0 && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild><Button variant="outline"><Download /> Download</Button></DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  {book.outputs.map(o => (
                    <DropdownMenuItem key={o} asChild>
                      <a href={`${base}/file/${encodeURIComponent(o)}`}><FileType2 /> {o.endsWith(".pdf") ? "PDF" : "Word (DOCX)"} <span className="text-muted-foreground text-xs truncate max-w-48">{o}</span></a>
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
        </div>
        {(running || j.message) && (
          <Card className="py-3">
            <CardContent className="flex flex-col gap-2">
              <div className="flex items-center gap-2 text-sm">
                <span className="text-muted-foreground">{running ? "Now:" : "Last:"}</span>
                <span className={j.error ? "text-destructive" : ""}>{j.error || j.message}</span>
              </div>
              {running && j.progress && Object.entries(j.progress).map(([k, [d, t]]) => (
                <div key={k} className="flex items-center gap-3 text-xs text-muted-foreground">
                  <span className="w-20 capitalize">{k === "qa" ? "quality" : k}</span>
                  <Progress value={t ? (100 * d) / t : 0} className="flex-1" />
                  <span className="tabular-nums w-20 text-right">{d} / {t}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        )}
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="glossary">Glossary</TabsTrigger>
          <TabsTrigger value="viewer">Translation</TabsTrigger>
          <TabsTrigger value="quality">Quality</TabsTrigger>
          <TabsTrigger value="settings"><Settings2 /> Settings</TabsTrigger>
          <TabsTrigger value="log">Log</TabsTrigger>
        </TabsList>
        <TabsContent value="overview"><OverviewTab book={book} base={base} reload={reload} /></TabsContent>
        <TabsContent value="glossary"><GlossaryTab book={book} base={base} reload={reload} /></TabsContent>
        <TabsContent value="viewer"><ViewerTab book={book} base={base} /></TabsContent>
        <TabsContent value="quality"><QualityTab book={book} base={base} reload={reload} /></TabsContent>
        <TabsContent value="settings"><SettingsTab book={book} base={base} reload={reload} /></TabsContent>
        <TabsContent value="log"><LogTab base={base} /></TabsContent>
      </Tabs>

      <SampleDialog open={sampleOpen} setOpen={setSampleOpen} chapters={book.chapters} onRun={ch => start("render", [ch])} />
    </div>
  )
}

function SampleDialog({ open, setOpen, chapters, onRun }: { open: boolean; setOpen: (b: boolean) => void; chapters: Book["chapters"]; onRun: (ch: number) => void }) {
  const [ch, setCh] = useState<string>("")
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Translate one chapter first</DialogTitle>
          <DialogDescription>Check style and terminology on a single chapter before paying for the whole book.</DialogDescription>
        </DialogHeader>
        <Select value={ch} onValueChange={setCh}>
          <SelectTrigger><SelectValue placeholder="Choose a chapter" /></SelectTrigger>
          <SelectContent>{chapters.map(c => <SelectItem key={c.no} value={String(c.no)}>{c.no}. {c.title}</SelectItem>)}</SelectContent>
        </Select>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button disabled={!ch} onClick={() => { onRun(Number(ch)); setOpen(false) }}><Play /> Translate chapter</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
