"""Job runner: extract -> glossary -> (approval) -> translate -> review -> render.

All state lives in the book's SQLite DB. Each stage only processes work that is not
yet done, so a job can be stopped (button, Ctrl+C, crash, reboot) and resumed at any
time. Submitted provider batches are re-attached on resume, never re-submitted."""
from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import prompts
from .config import book_output_dir, book_work_dir, load_config, path, stage_settings
from .db import DB
from .providers import FatalError, Request, RetryableError, get_provider, is_unavailable
from .segment import chunk, est_tokens, store_segments, translatable
from .validate import ValidationError, parse_json, validate

STAGES = ["extract", "glossary", "translate", "review", "render"]
BATCH_MAX_REQUESTS = 400


class Cancelled(Exception):
    pass


def book_id_for(pdf: Path) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", pdf.stem).strip("_")[:60]


def open_db(cfg: dict, book_id: str) -> DB:
    return DB(book_work_dir(cfg, book_id) / "state.db")


def get_logger(cfg: dict, book_id: str) -> logging.Logger:
    log = logging.getLogger(f"book.{book_id}")
    if not log.handlers:
        log.setLevel(logging.INFO)
        h = RotatingFileHandler(book_work_dir(cfg, book_id) / "logs" / "job.log",
                                maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
    return log


# --------------------------------------------------------------------------- jobs
class Job:
    """One background thread per book."""

    def __init__(self, book_id: str, pdf: Path, until: str = "render", chapters: list[int] | None = None):
        self.book_id, self.pdf, self.until, self.chapters = book_id, pdf, until, chapters
        self.cfg = load_config()
        self.db = open_db(self.cfg, book_id)
        self.log = get_logger(self.cfg, book_id)
        self.stop = threading.Event()
        self._active: dict[str, int] = {}      # index into candidates() per stage
        self._switch_lock = threading.Lock()
        self._run_usd: dict[str, float] = {}   # spend in this run, per stage
        self.thread = threading.Thread(target=self._run, daemon=True, name=f"job-{book_id}")

    # state helpers ------------------------------------------------------------
    def state(self, **kw):
        s = self.db.get("job", {})
        s.update(kw)
        s["ts"] = time.time()
        self.db.set("job", s)

    def msg(self, text: str, level=logging.INFO):
        self.log.log(level, text)
        self.state(message=text)

    def check_stop(self):
        if self.stop.is_set():
            raise Cancelled()

    def sleep(self, seconds: float):
        if self.stop.wait(seconds):
            raise Cancelled()

    def add_usage(self, stage: str, tin: int, tout: int, provider: str = "", model: str = "", batch: bool = False):
        """Record real tokens per stage and per provider/model, for exact cost reporting."""
        with self.db._lock:
            u = self.db.get("usage", {})
            s = u.setdefault(stage, {"in": 0, "out": 0})
            s["in"] += tin
            s["out"] += tout
            self.db.set("usage", u)
            u2 = self.db.get("usage_v2", {})
            k = f"{provider}|{model}|{int(bool(batch))}"
            m = u2.setdefault(stage, {}).setdefault(k, {"in": 0, "out": 0, "calls": 0})
            m["in"] += tin
            m["out"] += tout
            m["calls"] += 1
            self.db.set("usage_v2", u2)
        price = self.cfg["prices"].get(model)
        if price and not self.cfg["providers"].get(provider, {}).get("local"):
            usd = (tin * price[0] + tout * price[1]) / 1e6 * (0.5 if batch else 1.0)
            self._run_usd[stage] = self._run_usd.get(stage, 0.0) + usd

    def over_budget(self, stage: str) -> bool:
        """Spending cap per run for optional stages (quality judge)."""
        if stage not in ("qa", "qa2"):
            return False
        cap = float(self.cfg.get("qa", {}).get("max_usd_per_run", 0.5))
        return cap > 0 and self._run_usd.get(stage, 0.0) > cap

    def settings(self, stage: str) -> dict:
        return stage_settings(self.cfg, self.db.get("settings", {}), stage)

    # -- fallback models ---------------------------------------------------------
    def candidates(self, stage: str) -> list[tuple[str, str]]:
        """Primary model first, then fallbacks. A fallback is "model" (same provider)
        or "provider:model" when the prefix is a configured provider."""
        from .config import stage_candidates
        return stage_candidates(self.cfg, self.settings(stage))

    def current_model(self, stage: str) -> tuple[str, str]:
        cands = self.candidates(stage)
        return cands[min(self._active.get(stage, 0), len(cands) - 1)]

    def switch_model(self, stage: str, failed: tuple[str, str], reason: str) -> bool:
        """Move to the next fallback after `failed` became unavailable. Thread-safe."""
        with self._switch_lock:
            cands = self.candidates(stage)
            i = self._active.get(stage, 0)
            if cands[min(i, len(cands) - 1)] != failed:
                return True  # another worker already switched
            if i + 1 >= len(cands):
                return False
            self._active[stage] = i + 1
            nxt = cands[i + 1]
        self.msg(f"{stage}: {failed[0]}/{failed[1]} unavailable ({reason[:80]}). "
                 f"Switching to fallback {nxt[0]}/{nxt[1]}.", logging.WARNING)
        return True

    # main ---------------------------------------------------------------------
    def _run(self):
        self.state(state="running", error=None)
        try:
            from .health import run_checks
            if self.until == "render_only":
                stages_needed = ["render"]
            elif self.until == "qa_only":
                stages_needed = ["qa"]
            elif self.until == "qa_queued":
                stages_needed = ["qa_queued"]
            elif self.until == "auto":
                stages_needed = ["extract", "glossary", "translate", "review", "qa_auto", "render"]
            else:
                stages_needed = STAGES[: STAGES.index(self.until) + 1]
            check_stages = [{"qa_auto": "qa", "qa_queued": "qa"}.get(s, s) for s in stages_needed]
            report = run_checks(self.cfg, self.pdf, self.db, check_stages, self.db.get("settings", {}))
            self.db.set("health", report)
            bad = [c for c in report if not c["ok"] and c["required"]]
            if bad:
                raise FatalError("health check failed: " + "; ".join(f"{c['name']}: {c['detail']}" for c in bad))
            for st in stages_needed:
                self.check_stop()
                self.state(stage=st)
                getattr(self, f"stage_{st}")()
                if st == "glossary" and self.until == "auto" and not self.db.get("glossary_approved") \
                        and self.cfg["job"].get("auto_approve_glossary", True):
                    self.db.x("UPDATE glossary SET approved=1")
                    self.db.set("glossary_approved", True)
                    self.msg("Glossary approved automatically (autopilot). You can still edit it later.")
                if st == "glossary" and not self.db.get("glossary_approved") and self.until != "glossary":
                    self.state(state="awaiting_glossary", message="Glossary ready. Review and approve it to continue.")
                    return
            done_msg = {"qa_only": "Quality check finished. See the Quality tab.",
                        "qa_queued": "Re-check finished. See the Quality tab.",
                        "auto": "Book finished: translated, reviewed, checked and typeset.",
                        "render_only": "Rendered."}.get(self.until, f"Finished up to '{self.until}'.")
            c = actual_cost(self.cfg, self.db)
            cost_txt = f"${c['total_usd']:.2f}" + ("" if c["complete"] else
                                                   f" + unpriced: {', '.join(c['missing_prices'])}")
            self.db.set("cost", c)
            self.log.info("cost so far: %s (%d in / %d out tokens)", cost_txt, c["tokens_in"], c["tokens_out"])
            self.state(state="done", message=f"{done_msg} Total cost so far: {cost_txt}")
        except Cancelled:
            if getattr(self, "budget_hit", False):
                cap = self.cfg.get("qa", {}).get("max_usd_per_run", 0.5)
                self.state(state="paused", message=f"Quality check paused: spending cap ${cap} reached "
                           f"(judge {self.current_model('qa')[1]}). Scores so far are kept. Raise qa.max_usd_per_run "
                           "in config.yaml or choose a cheaper judge, then run it again.")
                self.log.warning("qa paused: budget cap reached")
                return
            self.state(state="paused", message="Paused. Press Resume to continue where it stopped.")
            self.log.info("job paused")
        except Exception as e:  # noqa: BLE001
            self.log.exception("job error")
            self.state(state="error", error=f"{type(e).__name__}: {e}", message=f"Error: {e}")

    # ------------------------------------------------------------------ stages
    def stage_extract(self):
        if self.db.get("extracted"):
            return
        from . import ocr
        from .extract import extract
        self.msg("Extracting text from PDF...")
        ocr_fn = ocr.ocr_page if ocr.available() else None
        blocks, stats = extract(str(self.pdf), ocr_fn,
                                progress=lambda i, n: self.state(progress={"extract": [i, n]}))
        n = store_segments(self.db, blocks)
        self.db.set("extract_stats", stats)
        self.db.set("extracted", True)
        self.msg(f"Extracted {n} segments from {stats['pages']} pages (OCR pages: {len(stats['ocr_pages'])}).")

    def _segments_in_scope(self):
        segs = translatable(self.db)
        if self.chapters:
            segs = [s for s in segs if s["chapter"] in self.chapters]
        return segs

    def _ensure_tasks(self, stage: str, max_tokens: int):
        """Create tasks for segments in scope that have no task for this stage yet."""
        covered = set()
        for t in self.db.tasks(stage):
            covered.update(json.loads(t["seg_ids"]))
        todo = [s for s in self._segments_in_scope() if s["id"] not in covered]
        if stage == "review":
            todo = [s for s in todo if s["draft"]]
        if todo:
            self.db.add_tasks(stage, chunk(todo, max_tokens))

    def stage_glossary(self):
        self._ensure_tasks("glossary", 4000)
        self.run_stage("glossary")

    def stage_translate(self):
        self._ensure_tasks("translate", self.cfg["job"]["chunk_tokens"])
        self.run_stage("translate")

    def stage_review(self):
        self._ensure_tasks("review", self.cfg["job"]["chunk_tokens"])
        self.run_stage("review")

    def stage_qa(self):
        from . import qa
        n = qa.glossary_check(self.db)
        self.msg(f"Glossary check: {n} paragraph(s) with a missing glossary rendering.")
        k = qa.make_tasks(self.db, self.cfg, self.chapters)
        s = self.settings("qa")
        self.msg(f"Quality judge {s['provider']}/{s['model']}: {k} new chunk(s) to score.")
        self.run_stage("qa")
        # Optional strong second judge: re-checks only what the cheap judge flagged.
        s2 = self.settings("qa2")
        if s2.get("model") and s2["model"] != s["model"]:
            n2 = qa.make_confirm_tasks(self.db, self.cfg, s2["model"])
            if n2:
                self.msg(f"Confirming {n2} flagged chunk(s) with {s2['provider']}/{s2['model']}.")
                self.run_stage("qa2")

    def stage_qa_queued(self):
        """Judge only tasks already queued (e.g. re-check of edited paragraphs)."""
        self.run_stage("qa")

    def stage_qa_auto(self):
        """Autopilot: sampled quality check (capped), then apply only fixes that pass the
        checks. A judge problem never stops the book from being typeset."""
        from . import qa
        try:
            self.stage_qa()
        except Cancelled:
            if not getattr(self, "budget_hit", False):
                raise
            self.stop.clear()
            self.budget_hit = False
            self.msg("Quality check reached its spending cap; continuing with the scores so far.", logging.WARNING)
        except Exception as e:  # noqa: BLE001
            self.log.exception("quality check failed")
            self.msg(f"Quality check skipped: {e}", logging.WARNING)
            return
        applied, rejected = qa.apply_safe_fixes(self.db, self.cfg)
        self.msg(f"Applied {len(applied)} judge fix(es); rejected {len(rejected)} that failed the checks.")

    def stage_render(self):
        from .render.build import render_book
        self.msg("Typesetting PDF and DOCX...")
        files = render_book(self.cfg, self.db, self.book_id, book_output_dir(self.cfg, self.book_id),
                            progress=lambda m: self.state(message=m))
        self.db.set("outputs", [str(f) for f in files])
        self.msg("Rendered: " + ", ".join(Path(f).name for f in files))

    # ------------------------------------------------------- request building
    def _glossary_for(self, text: str) -> list[tuple[str, str]]:
        low = text.lower()
        out = []
        for g in self.db.glossary():
            if g["fa"] and re.search(r"\b" + re.escape(g["term"].lower()) + r"\b", low):
                out.append((g["term"], g["fa"]))
        return out[:80]

    def build(self, stage: str, seg_ids: list[int]) -> tuple[str, str, list]:
        segs = self.db.segments(seg_ids)
        text = "\n\n".join(s["src"] for s in segs)
        if stage == "glossary":
            known = [g["term"] for g in self.db.glossary()]
            return prompts.GLOSSARY_SYSTEM, prompts.glossary_user(text, known), segs
        gl = self._glossary_for(text)
        if stage in ("qa", "qa2"):
            from .qa import best_fa
            gl = gl[:25]
            items = [{"id": s["id"], "kind": s["kind"], "src": s["src"], "fa": best_fa(s)} for s in segs]
            return prompts.QA_SYSTEM, prompts.qa_user(gl, items), segs
        if stage == "translate":
            first = segs[0]["ord"]
            prev = self.db.q("SELECT src, draft FROM segments WHERE ord<? AND ord>=? AND keep_latin=0 ORDER BY ord",
                             (first, first - 2))
            return (prompts.STYLE,
                    prompts.translate_user(gl, [p["src"] for p in prev], [p["draft"] for p in prev if p["draft"]],
                                           [dict(s) for s in segs]),
                    segs)
        return prompts.REVIEW_SYSTEM, prompts.review_user(gl, [dict(s) for s in segs]), segs

    def apply(self, stage: str, text: str, finish: str, segs: list) -> None:
        """Validate a reply and store it. Raises ValidationError."""
        if stage == "glossary":
            if finish == "length":
                raise ValidationError("output truncated")
            data = parse_json(text)
            terms = data.get("terms")
            if not isinstance(terms, list):
                raise ValidationError("missing 'terms' list")
            for t in terms:
                if isinstance(t, dict) and t.get("en") and t.get("fa"):
                    self.db.glossary_upsert(str(t["en"]).strip()[:120], str(t["fa"]).strip(), str(t.get("note") or ""))
            return
        if stage in ("qa", "qa2"):
            from . import qa
            scores = qa.parse_scores(text, finish, segs)
            qa.store_scores(self.db, scores, segs, self.current_model(stage)[1])
            return
        key = "translations" if stage == "translate" else "revised"
        field = "draft" if stage == "translate" else "final"
        result = validate(text, finish, key, segs)
        with self.db._lock:
            for sid, fa in result.items():
                self.db.conn.execute(f"UPDATE segments SET {field}=? WHERE id=?", (fa, sid))
            self.db.conn.commit()

    # ------------------------------------------------------------- execution
    def run_stage(self, stage: str):
        s = self.settings(stage)
        prov = get_provider(self.cfg, s["provider"])
        maxa = self.cfg["job"]["max_attempts"]
        # Requeue tasks stuck as 'submitted' without a live batch (sync crash).
        for t in self.db.tasks(stage, "submitted"):
            if not t["batch_id"]:
                self.db.task_update(t["id"], status="pending")
        if s["batch"] and prov.supports_batch:
            self.run_batch(stage, s, prov)
        self.run_sync(stage, s, prov)
        c = self.db.stage_counts(stage)
        if c["failed"]:
            self.msg(f"{stage}: {c['failed']} chunk(s) failed after {maxa} attempts. "
                     "Retry them from the Failed list or edit manually.", logging.WARNING)

    def _progress(self, stage):
        c = self.db.stage_counts(stage)
        self.state(progress={stage: [c["done"], c["total"]]})
        return c

    def run_sync(self, stage: str, s: dict, prov):
        maxa = self.cfg["job"]["max_attempts"]
        temp = self.cfg["job"]["temperature"]
        pending = [t for t in self.db.tasks(stage, "pending")]
        if not pending:
            return
        cur = self.current_model(stage)
        fb = len(self.candidates(stage)) - 1
        self.msg(f"{stage}: {len(pending)} chunk(s) via {cur[0]}/{cur[1]} (direct calls"
                 + (f", {fb} fallback model(s) ready)" if fb else ")"))
        fatal_streak = [0]

        def work(task):
            tid, ids = task["id"], json.loads(task["seg_ids"])
            attempts = task["attempts"]
            while True:
                self.check_stop()
                attempts += 1
                self.db.task_update(tid, status="submitted", attempts=attempts)
                cand = self.current_model(stage)
                try:
                    system, user, segs = self.build(stage, ids)
                    cprov = get_provider(self.cfg, cand[0])
                    r = cprov.chat(cand[1], system, user, temp,
                                   extra={"enable_thinking": False} if s.get("no_thinking") else None)
                    self.add_usage(stage, r.tokens_in, r.tokens_out, cand[0], cand[1], False)
                    if self.over_budget(stage):
                        self.budget_hit = True
                        self.stop.set()
                    self.apply(stage, r.text, r.finish, segs)
                    self.db.task_update(tid, status="done", error=None)
                    fatal_streak[0] = 0
                    return
                except Cancelled:
                    self.db.task_update(tid, status="pending")
                    raise
                except (RetryableError, FatalError) as e:
                    if is_unavailable(str(e)) and self.switch_model(stage, cand, str(e)):
                        attempts -= 1  # not this chunk's fault: retry at once on the next model
                        self.db.task_update(tid, attempts=attempts)
                        continue
                    if isinstance(e, FatalError):
                        fatal_streak[0] += 1
                        self.db.task_update(tid, status="failed", error=str(e)[:500])
                        if fatal_streak[0] >= 3:
                            raise
                        return
                    err, wait = str(e), e.retry_after
                except ValidationError as e:
                    err, wait = f"validation: {e}", None
                    # Long or repeatedly bad chunks: split in half and retry the halves.
                    if len(ids) > 1 and (attempts >= 2 or "truncated" in err):
                        self.log.warning("%s task %s: %s -> splitting", stage, tid, err)
                        half = len(ids) // 2
                        with self.db._lock:
                            self.db.conn.execute("DELETE FROM tasks WHERE id=?", (tid,))
                            self.db.conn.commit()
                        self.db.add_tasks(stage, [ids[:half], ids[half:]])
                        return "split"
                self.log.warning("%s task %s attempt %d: %s", stage, tid, attempts, err[:300])
                if attempts >= maxa:
                    self.db.task_update(tid, status="failed", error=err[:500])
                    return
                self.db.task_update(tid, status="pending", error=err[:500])
                self.sleep(wait or min(120, 2 ** attempts + random.random() * 2))

        while True:
            pending = self.db.tasks(stage, "pending")
            if not pending:
                break
            workers = 1 if self.cfg["providers"][s["provider"]].get("local") else self.cfg["job"]["concurrency"]
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(work, t) for t in pending]
                try:
                    for f in as_completed(futs):
                        f.result()
                        self._progress(stage)
                except (Cancelled, FatalError):
                    self.stop.set()
                    for f in futs:
                        f.cancel()
                    raise
            # loop again to pick up halves of split tasks

    def run_batch(self, stage: str, s: dict, prov):
        poll = self.cfg["job"]["batch_poll_seconds"]
        temp = self.cfg["job"]["temperature"]
        while True:
            self.check_stop()
            # 1. collect any batches already in flight (including from before a restart)
            live = self.db.q("SELECT * FROM batches WHERE stage=? AND status='submitted'", (stage,))
            for b in live:
                st = prov.batch_status(b["batch_id"])
                if st == "running":
                    continue
                ids = self.db.get(f"batch:{b['batch_id']}", [])
                self.collect_batch(stage, prov, b["batch_id"], ids, st)
            live = self.db.q("SELECT * FROM batches WHERE stage=? AND status='submitted'", (stage,))
            # 2. submit pending tasks that have not failed repeatedly in batch
            pending = [t for t in self.db.tasks(stage, "pending") if t["attempts"] < 2]
            if pending:
                for i in range(0, len(pending), BATCH_MAX_REQUESTS):
                    part = pending[i:i + BATCH_MAX_REQUESTS]
                    reqs = []
                    for t in part:
                        system, user, _ = self.build(stage, json.loads(t["seg_ids"]))
                        reqs.append(Request(f"t{t['id']}", system, user))
                    bid = prov.batch_submit(s["model"], reqs, temp)
                    self.db.set(f"batch:{bid}", [r.custom_id for r in reqs])
                    self.db.x("INSERT INTO batches VALUES (?,?,?,?,?,?)",
                              (bid, stage, s["provider"], s["model"], "submitted", time.time()))
                    for t in part:
                        self.db.task_update(t["id"], status="submitted", batch_id=bid, attempts=t["attempts"] + 1)
                    self.msg(f"{stage}: submitted batch {bid} with {len(reqs)} requests")
                continue
            if not live:
                return  # leftovers (failed twice in batch) go to direct calls
            c = self._progress(stage)
            self.msg(f"{stage}: waiting for {len(live)} batch(es) — {c['done']}/{c['total']} chunks done. "
                     "Safe to close the app; it will re-attach on restart.")
            self.sleep(poll)

    def collect_batch(self, stage, prov, bid, custom_ids, status):
        brow = (self.db.q("SELECT provider, model FROM batches WHERE batch_id=?", (bid,)) or [None])[0]
        results = prov.batch_results(bid, custom_ids) if status == "done" else {
            c: RetryableError("batch failed") for c in custom_ids}
        ok = bad = 0
        for cid, res in results.items():
            tid = int(cid[1:])
            row = self.db.q("SELECT * FROM tasks WHERE id=?", (tid,))
            if not row or row[0]["status"] == "done":
                continue
            ids = json.loads(row[0]["seg_ids"])
            try:
                if isinstance(res, Exception):
                    raise res
                self.add_usage(stage, res.tokens_in, res.tokens_out, brow["provider"] if brow else "", brow["model"] if brow else "", True)
                self.apply(stage, res.text, res.finish, self.db.segments(ids))
                self.db.task_update(tid, status="done", error=None, batch_id=None)
                ok += 1
            except (ValidationError, RetryableError, FatalError) as e:
                self.db.task_update(tid, status="pending", error=str(e)[:500], batch_id=None)
                bad += 1
        self.db.x("UPDATE batches SET status='collected' WHERE batch_id=?", (bid,))
        self.msg(f"{stage}: collected batch {bid}: {ok} ok, {bad} to retry")
        self._progress(stage)


# --------------------------------------------------------------- registry
_jobs: dict[str, Job] = {}
_lock = threading.Lock()


def start_job(book_id: str, pdf: Path, until: str = "render", chapters=None) -> Job:
    with _lock:
        j = _jobs.get(book_id)
        if j and j.thread.is_alive():
            return j
        j = Job(book_id, pdf, until, chapters)
        j.db.set("job_args", {"until": until, "chapters": chapters})
        _jobs[book_id] = j
        j.thread.start()
        return j


def stop_job(book_id: str) -> None:
    j = _jobs.get(book_id)
    if j:
        j.stop.set()


def is_running(book_id: str) -> bool:
    j = _jobs.get(book_id)
    return bool(j and j.thread.is_alive())


def list_books(cfg: dict) -> list[dict]:
    out = []
    for pdf in sorted(path(cfg, "originals").glob("*.pdf")):
        bid = book_id_for(pdf)
        out.append({"id": bid, "pdf": pdf, "name": pdf.stem})
    return out


def resume_interrupted(cfg: dict) -> list[str]:
    """Called at app start: restart jobs that were running when the app died."""
    resumed = []
    for b in list_books(cfg):
        dbp = path(cfg, "work") / b["id"] / "state.db"
        if not dbp.exists():
            continue
        db = DB(dbp)
        st = db.get("job", {})
        if st.get("state") == "running":
            args = db.get("job_args", {}) or {}
            start_job(b["id"], b["pdf"], args.get("until", "render"), args.get("chapters"))
            resumed.append(b["id"])
        db.conn.close()
    return resumed


def actual_cost(cfg: dict, db: DB) -> dict:
    """Real spend from recorded token usage x price table (config.yaml + Providers page).
    Batch requests are priced at 50%. Local models are free."""
    u2 = db.get("usage_v2", {}) or {}
    legacy = db.get("usage", {}) or {}
    settings = db.get("settings", {}) or {}
    stages, total, missing = {}, 0.0, set()
    for st in ("glossary", "translate", "review", "qa", "qa2"):
        rows = []
        if st in u2:
            for k, v in u2[st].items():
                prov, model, batch = k.split("|")
                rows.append((prov, model, batch == "1", v["in"], v["out"], v["calls"], False))
        elif st in legacy and (legacy[st]["in"] or legacy[st]["out"]):
            s = stage_settings(cfg, settings, st)  # older runs: model from current settings
            rows.append((s["provider"], s["model"], False, legacy[st]["in"], legacy[st]["out"], None, True))
        out_rows, st_usd = [], 0.0
        for prov, model, batch, tin, tout, calls, assumed in rows:
            local = cfg["providers"].get(prov, {}).get("local")
            price = cfg["prices"].get(model)
            usd = None
            if local:
                usd = 0.0
            elif price:
                usd = (tin * price[0] + tout * price[1]) / 1e6 * (0.5 if batch else 1.0)
            else:
                missing.add(model)
            if usd is not None:
                st_usd += usd
            out_rows.append({"provider": prov, "model": model, "batch": batch, "tokens_in": tin, "tokens_out": tout,
                             "calls": calls, "usd": None if usd is None else round(usd, 4), "model_assumed": assumed})
        if out_rows:
            stages[st] = {"rows": out_rows, "usd": round(st_usd, 4)}
            total += st_usd
    tin = sum(r["tokens_in"] for s in stages.values() for r in s["rows"])
    tout = sum(r["tokens_out"] for s in stages.values() for r in s["rows"])
    return {"stages": stages, "total_usd": round(total, 4), "tokens_in": tin, "tokens_out": tout,
            "missing_prices": sorted(missing), "complete": not missing}


def estimate(cfg: dict, db: DB, settings: dict, chapters=None) -> dict:
    segs = translatable(db)
    if chapters:
        segs = [s for s in segs if s["chapter"] in chapters]
    T = sum(est_tokens(s["src"]) for s in segs)
    n_chunks = max(1, T // cfg["job"]["chunk_tokens"])
    sys_tok = 900
    q = cfg.get("qa", {})
    rate = float(db.get("qa_sample_rate") or q.get("sample_rate", 0.15))
    q_chunks = max(1, int(T * rate) // int(q.get("chunk_tokens", 1500)))
    # Persian output is ~1.7x the English token count with these models.
    plan = {
        "glossary": (T + (T // 4000 + 1) * (sys_tok + 1500), T * 0.06),
        "translate": (T + n_chunks * (sys_tok + 600 + 250), T * 1.7),
        "review": (T * 2.7 + n_chunks * (sys_tok + 300), T * 1.7),
        "qa": (T * rate * 2.7 + q_chunks * 900, T * rate * 0.35),
    }
    profile = {
        "translate_all": tuple(int(sum(plan[s][i] for s in ("glossary", "translate", "review"))) for i in (0, 1)),
        "judge": (int(plan["qa"][0]), int(plan["qa"][1])),
        "qa_sample_rate": rate,
    }
    out, total = {}, 0.0
    for st, (tin, tout) in plan.items():
        s = stage_settings(cfg, settings, st)
        local = cfg["providers"][s["provider"]].get("local")
        price = cfg["prices"].get(s["model"])
        cost = None
        if local:
            cost = 0.0
        elif price:
            cost = (tin * price[0] + tout * price[1]) / 1e6 * (0.5 if s["batch"] else 1.0)
        if cost is not None:
            total += cost
        out[st] = {"provider": s["provider"], "model": s["model"], "batch": s["batch"],
                   "tokens_in": int(tin), "tokens_out": int(tout),
                   "usd": None if cost is None else round(cost, 2)}
    return {"source_tokens": T, "segments": len(segs), "stages": out, "total_usd": round(total, 2),
            "profile": profile}
