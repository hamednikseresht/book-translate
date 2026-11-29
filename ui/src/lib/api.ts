import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

export type Counts = { pending: number; submitted: number; done: number; failed: number; total: number }
export type StageSettings = {
  provider: string; model: string; batch: boolean; no_thinking?: boolean; fallbacks?: string[]
}
export type BookSummary = {
  id: string; name: string; state: string
  progress: Record<string, Counts>; cost?: { usd: number; complete: boolean }
}
export type Job = {
  state?: string; stage?: string; message?: string; error?: string | null
  progress?: Record<string, [number, number]>; ts?: number
}
export type HealthItem = { name: string; ok: boolean; detail: string; required: boolean }
export type Book = {
  id: string; name: string; job: Job; running: boolean; extracted: boolean
  extract_stats?: { pages: number; ocr_pages: number[] }
  glossary_approved: boolean; counts: Record<string, Counts>
  settings: Record<string, StageSettings>
  meta: { title_fa: string; author_fa: string; translator?: string; title_en: string; author_en: string }
  health?: HealthItem[] | null; outputs: string[]
  chapters: { no: number; title: string }[]
  failed: { id: number; stage: string; error: string; segs: number[] }[]
}
export type CostRow = { provider: string; model: string; batch: boolean; tokens_in: number; tokens_out: number; usd: number | null }
export type Cost = {
  stages: Record<string, { rows: CostRow[]; usd: number }>; total_usd: number
  tokens_in: number; tokens_out: number; missing_prices: string[]; complete: boolean
}
export type GlossaryRow = { term: string; fa: string; note: string; approved: number }
export type Segment = { id: number; ord: number; kind: string; page: number; chapter: number; src: string; draft?: string; final?: string; manual?: string; keep_latin: number }
export type Flagged = {
  id: number; page: number; chapter: number; en: string; fa: string; fixed: string; back_translation: string
  scores: Record<string, number>; issues: string[]; terms: string[]; edited_since: boolean
}
export type QaReport = {
  translated: number; judged: number; coverage: number; averages: Record<string, number | null>
  distribution: Record<string, number>; print_ready_share: number | null
  chapters: { no: number; title: string; judged: number; overall: number | null; accuracy: number | null; fluency: number | null }[]
  flagged: Flagged[]; term_flag_count: number; flag_below: number
}
export type Provider = {
  name: string; kind: string; base_url: string; batch_supported: boolean; local: boolean
  api_mode: string; has_key: boolean; key_env: string; user: boolean
}
export type PriceRow = {
  model: string; input: number; output: number; source?: string; provider?: string; note?: string
  book_translate_usd?: number; book_judge_usd?: number
}

export class ApiError extends Error {}

export async function api<T = any>(url: string, opts: { method?: string; body?: unknown; form?: FormData; quiet?: boolean } = {}): Promise<T> {
  const init: RequestInit = { method: opts.method || (opts.body || opts.form ? "POST" : "GET") }
  if (opts.form) init.body = opts.form
  else if (opts.body !== undefined) {
    init.body = JSON.stringify(opts.body)
    init.headers = { "Content-Type": "application/json" }
  }
  const r = await fetch(url, init)
  if (!r.ok) {
    let msg = r.statusText
    try { const j = await r.json(); msg = j.detail || JSON.stringify(j) } catch { /* not json */ }
    if (!opts.quiet) toast.error(msg)
    throw new ApiError(msg)
  }
  return r.json()
}

/** Fetch `url` now and every `ms` while mounted. Returns data, reload, loading. */
export function usePoll<T>(url: string | null, ms = 0) {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const alive = useRef(true)
  const load = useCallback(async () => {
    if (!url) return
    try { const d = await api<T>(url, { quiet: true }); if (alive.current) setData(d) }
    catch { /* keep last data */ }
    finally { if (alive.current) setLoading(false) }
  }, [url])
  useEffect(() => {
    alive.current = true
    setLoading(true)
    load()
    const t = ms ? setInterval(load, ms) : undefined
    return () => { alive.current = false; if (t) clearInterval(t) }
  }, [load, ms])
  return { data, reload: load, loading, setData }
}

export const STAGES = ["extract", "glossary", "translate", "review", "qa", "render"] as const
export const STAGE_LABEL: Record<string, string> = {
  extract: "Extract", glossary: "Glossary", translate: "Translate", review: "Review",
  qa: "Quality check", qa2: "Confirm judge", render: "Typeset",
}
