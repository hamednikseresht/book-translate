import { useState } from "react"
import { toast } from "sonner"
import { CheckCircle2, KeyRound, ListTree, Pencil, Plus, Server, Trash2, XCircle, Zap } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge, Input, Label, Switch, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/misc"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/overlay"
import { api, usePoll, type Provider } from "@/lib/api"

const EMPTY = { name: "", kind: "openai_compat", base_url: "", api_key: "", api_mode: "auto", batch_supported: false, local: false }

export default function ProvidersPage() {
  const { data: ps, reload } = usePoll<Provider[]>("/api/providers")
  const [form, setForm] = useState<typeof EMPTY | null>(null)
  const [editing, setEditing] = useState(false)
  const [test, setTest] = useState<{ name: string; model: string; models: string[]; out?: { ok: boolean; detail: string } } | null>(null)

  const save = async () => {
    await api("/api/providers", { body: form })
    toast.success("Provider saved"); setForm(null); reload()
  }
  const del = async (name: string) => { await api("/api/providers/" + name, { method: "DELETE" }); toast.success("Deleted"); reload() }
  const openTest = async (name: string) => {
    setTest({ name, model: "", models: [] })
    const r = await api<{ models: string[]; error?: string }>(`/api/providers/${name}/models`, { quiet: true }).catch(() => ({ models: [] as string[] }))
    setTest(t => t && { ...t, models: r.models })
  }
  const runTest = async () => {
    if (!test) return
    const out = await api<{ ok: boolean; detail: string }>(`/api/providers/${test.name}/test`, { body: { model: test.model } })
    setTest({ ...test, out })
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Providers</h1>
          <p className="text-sm text-muted-foreground">Any service that works with the OpenAI SDK (chat completions or Responses API), Google Gemini, or a local Ollama.</p>
        </div>
        <Button className="ml-auto" onClick={() => { setForm({ ...EMPTY }); setEditing(false) }}><Plus /> Add provider</Button>
      </div>
      <Card>
        <CardContent>
          <Table>
            <TableHeader><TableRow><TableHead>Name</TableHead><TableHead>Type</TableHead><TableHead>Base URL</TableHead><TableHead>API key</TableHead><TableHead>Batch</TableHead><TableHead className="text-right">Actions</TableHead></TableRow></TableHeader>
            <TableBody>{(ps || []).map(p => (
              <TableRow key={p.name}>
                <TableCell className="font-medium"><div className="flex items-center gap-2"><Server className="size-4 text-muted-foreground" />{p.name}{!p.user && <Badge variant="outline">built-in</Badge>}</div></TableCell>
                <TableCell className="text-muted-foreground">{p.kind === "gemini" ? "Gemini" : `OpenAI-compatible · ${p.api_mode}`}{p.local ? " · local" : ""}</TableCell>
                <TableCell className="text-muted-foreground text-xs max-w-64 truncate">{p.base_url}</TableCell>
                <TableCell>{p.has_key ? <Badge variant="success"><KeyRound /> set</Badge> : <Badge variant="destructive">missing</Badge>}</TableCell>
                <TableCell>{p.batch_supported ? "yes" : "—"}</TableCell>
                <TableCell className="text-right whitespace-nowrap">
                  <Button size="sm" variant="ghost" onClick={() => openTest(p.name)}><Zap /> Test</Button>
                  <Button size="sm" variant="ghost" onClick={() => { setForm({ ...EMPTY, ...p, api_key: "" }); setEditing(true) }}><Pencil /> Edit</Button>
                  {p.user && <Button size="sm" variant="ghost" onClick={() => del(p.name)} aria-label="Delete"><Trash2 /></Button>}
                </TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        </CardContent>
      </Card>

      <Dialog open={!!form} onOpenChange={o => !o && setForm(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editing ? `Edit ${form?.name}` : "Add provider"}</DialogTitle>
            <DialogDescription>The API key is stored in <code>.env</code> on this computer and is never shown again.</DialogDescription>
          </DialogHeader>
          {form && (
            <div className="grid gap-4">
              <div className="grid gap-1.5"><Label>Name</Label><Input value={form.name} disabled={editing} placeholder="myapi" onChange={e => setForm({ ...form, name: e.target.value })} /></div>
              <div className="grid gap-1.5"><Label>Type</Label>
                <Select value={form.kind} onValueChange={v => setForm({ ...form, kind: v })}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="openai_compat">OpenAI-compatible</SelectItem><SelectItem value="gemini">Google Gemini SDK</SelectItem></SelectContent>
                </Select>
              </div>
              {form.kind === "openai_compat" && <>
                <div className="grid gap-1.5"><Label>Base URL</Label><Input value={form.base_url} placeholder="https://api.example.com/v1" onChange={e => setForm({ ...form, base_url: e.target.value })} /></div>
                <div className="grid gap-1.5"><Label>API</Label>
                  <Select value={form.api_mode} onValueChange={v => setForm({ ...form, api_mode: v })}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="auto">Auto (chat; Responses API per model if needed)</SelectItem>
                      <SelectItem value="chat">Chat Completions only</SelectItem>
                      <SelectItem value="responses">Responses API only</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </>}
              <div className="grid gap-1.5"><Label>API key</Label><Input type="password" autoComplete="off" value={form.api_key} placeholder={editing ? "leave empty to keep the current key" : "sk-…"} onChange={e => setForm({ ...form, api_key: e.target.value })} /></div>
              <Label className="font-normal"><Switch checked={form.batch_supported} onCheckedChange={v => setForm({ ...form, batch_supported: v })} /> Supports the OpenAI Batch API (/v1/batches)</Label>
              <Label className="font-normal"><Switch checked={form.local} onCheckedChange={v => setForm({ ...form, local: v })} /> Local server (no key, one request at a time)</Label>
            </div>
          )}
          <DialogFooter><Button variant="outline" onClick={() => setForm(null)}>Cancel</Button><Button onClick={save}>Save provider</Button></DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!test} onOpenChange={o => !o && setTest(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Test {test?.name}</DialogTitle><DialogDescription>Sends one tiny request to the chosen model.</DialogDescription></DialogHeader>
          {test && <>
            <Input list="test-models" placeholder={test.models.length ? `Choose one of ${test.models.length} models` : "model name"} value={test.model} onChange={e => setTest({ ...test, model: e.target.value, out: undefined })} />
            <datalist id="test-models">{test.models.map(m => <option key={m} value={m} />)}</datalist>
            {test.models.length > 0 && <div className="text-xs text-muted-foreground flex items-start gap-1.5"><ListTree className="size-3.5 mt-0.5" /><span className="line-clamp-3">{test.models.join(", ")}</span></div>}
            {test.out && <div className={"flex items-start gap-2 text-sm " + (test.out.ok ? "text-success" : "text-destructive")}>{test.out.ok ? <CheckCircle2 className="size-4 mt-0.5" /> : <XCircle className="size-4 mt-0.5" />}<span className="break-words">{test.out.detail}</span></div>}
          </>}
          <DialogFooter><Button disabled={!test?.model} onClick={runTest}><Zap /> Run test</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
