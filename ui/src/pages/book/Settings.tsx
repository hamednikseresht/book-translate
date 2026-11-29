import { useEffect, useState } from "react"
import { toast } from "sonner"
import { Save, TriangleAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Input, Label, Switch, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/misc"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Tip,
} from "@/components/ui/overlay"
import { api, usePoll, STAGE_LABEL, type Book, type Provider, type StageSettings } from "@/lib/api"

const STAGES = ["glossary", "translate", "review", "qa", "qa2"]
const HELP: Record<string, string> = {
  glossary: "Finds technical terms and proposes Persian equivalents.",
  translate: "First translation, paragraph by paragraph.",
  review: "A copy-editor pass that fixes omissions, terms and style.",
  qa: "Independent judge. Pick a different model family than the translator.",
  qa2: "Optional strong judge that re-checks only what the first judge flagged.",
}

export function SettingsTab({ book, base, reload }: { book: Book; base: string; reload: () => void }) {
  const { data: providers } = usePoll<Provider[]>("/api/providers")
  const [st, setSt] = useState<Record<string, StageSettings>>(book.settings)
  const [meta, setMeta] = useState(book.meta)
  const [models, setModels] = useState<Record<string, string[]>>({})
  useEffect(() => { setSt(book.settings); setMeta(book.meta) }, [book.id]) // eslint-disable-line

  const loadModels = async (prov: string) => {
    if (models[prov]) return
    const r = await api<{ models: string[] }>(`/api/providers/${prov}/models`, { quiet: true }).catch(() => ({ models: [] }))
    setModels(m => ({ ...m, [prov]: r.models }))
  }
  const upd = (stage: string, patch: Partial<StageSettings>) => setSt(s => ({ ...s, [stage]: { ...s[stage], ...patch } }))
  const save = async () => { await api(base + "/settings", { body: { stages: st, meta } }); toast.success("Settings saved"); reload() }
  const prov = (name: string) => providers?.find(p => p.name === name)

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle>Models</CardTitle>
          <CardDescription>Fallback models are used in order if the main model is suspended or unavailable, so a job never stops for that reason.</CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader><TableRow><TableHead>Stage</TableHead><TableHead>Provider</TableHead><TableHead>Model</TableHead><TableHead>Fallbacks</TableHead><TableHead>Options</TableHead></TableRow></TableHeader>
            <TableBody>{STAGES.map(stage => {
              const s = st[stage] || { provider: "", model: "", batch: false }
              const p = prov(s.provider)
              return (
                <TableRow key={stage}>
                  <TableCell className="align-top"><div className="font-medium">{STAGE_LABEL[stage]}</div><div className="text-xs text-muted-foreground max-w-48 whitespace-normal">{HELP[stage]}</div></TableCell>
                  <TableCell className="align-top">
                    <Select value={s.provider} onValueChange={v => upd(stage, { provider: v })}>
                      <SelectTrigger className="w-32"><SelectValue /></SelectTrigger>
                      <SelectContent>{(providers || []).map(p => <SelectItem key={p.name} value={p.name}>{p.name}</SelectItem>)}</SelectContent>
                    </Select>
                  </TableCell>
                  <TableCell className="align-top">
                    <Input list={"m-" + stage} className="w-44" value={s.model} placeholder={stage === "qa2" ? "off" : "model"} onFocus={() => loadModels(s.provider)} onChange={e => upd(stage, { model: e.target.value })} />
                    <datalist id={"m-" + stage}>{(models[s.provider] || []).map(m => <option key={m} value={m} />)}</datalist>
                  </TableCell>
                  <TableCell className="align-top">
                    <Input className="w-48" placeholder="model, model…" value={(s.fallbacks || []).join(", ")}
                      onChange={e => upd(stage, { fallbacks: e.target.value.split(",").map(x => x.trim()).filter(Boolean) })} />
                  </TableCell>
                  <TableCell className="align-top">
                    <div className="flex flex-col gap-2">
                      <Tip content={p?.batch_supported ? "Asynchronous Batch API: about 50% cheaper, results within 24 h" : "This provider has no Batch API"}>
                        <Label className="font-normal"><Switch checked={!!s.batch} disabled={!p?.batch_supported} onCheckedChange={v => upd(stage, { batch: v })} /> Batch</Label>
                      </Tip>
                      <Tip content="Turns off hidden reasoning on models that support it: much faster and cheaper">
                        <Label className="font-normal"><Switch checked={!!s.no_thinking} onCheckedChange={v => upd(stage, { no_thinking: v })} /> No thinking</Label>
                      </Tip>
                    </div>
                  </TableCell>
                </TableRow>
              )
            })}</TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>Title page</CardTitle><CardDescription>Printed on the cover, title page and colophon.</CardDescription></CardHeader>
        <CardContent className="grid gap-4 md:grid-cols-2">
          {([["title_fa", "Persian title", true], ["author_fa", "Persian author name", true], ["translator", "Translator", true], ["title_en", "Original title", false], ["author_en", "Original author", false]] as const).map(([k, label, fa]) => (
            <div key={k} className="flex flex-col gap-1.5">
              <Label htmlFor={k}>{label}</Label>
              <Input id={k} className={fa ? "fa" : ""} value={(meta as any)[k] || ""} onChange={e => setMeta({ ...meta, [k]: e.target.value })} />
            </div>
          ))}
        </CardContent>
        <CardFooter className="justify-end"><Button onClick={save}><Save /> Save settings</Button></CardFooter>
      </Card>

      <Card className="border-destructive/40">
        <CardHeader><CardTitle className="flex items-center gap-2"><TriangleAlert className="size-4 text-destructive" /> Redo a stage</CardTitle>
          <CardDescription>Deletes that stage's results so it runs again (for example after changing the model). Redo translate also redoes the review. Manual edits are kept, except by Redo extract, which deletes all translations and edits.</CardDescription></CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {["extract", "glossary", "translate", "review", "qa"].map(stage => <ResetButton key={stage} stage={stage} base={base} reload={reload} disabled={book.running} />)}
        </CardContent>
      </Card>
    </div>
  )
}

function ResetButton({ stage, base, reload, disabled }: { stage: string; base: string; reload: () => void; disabled: boolean }) {
  const [open, setOpen] = useState(false)
  const go = async () => { await api(base + "/reset_stage", { body: { stage } }); toast.success(`${STAGE_LABEL[stage]} reset`); setOpen(false); reload() }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline" size="sm" disabled={disabled}>Redo {STAGE_LABEL[stage].toLowerCase()}</Button></DialogTrigger>
      <DialogContent>
        <DialogHeader><DialogTitle>Redo {STAGE_LABEL[stage].toLowerCase()}?</DialogTitle>
          <DialogDescription>All {STAGE_LABEL[stage].toLowerCase()} results for this book are deleted and will be produced again on the next run, which costs tokens again. This cannot be undone.</DialogDescription></DialogHeader>
        <DialogFooter><Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button variant="destructive" onClick={go}>Delete and redo</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
