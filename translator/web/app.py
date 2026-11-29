"""Local web UI. Run: python -m translator  (serves http://127.0.0.1:8765)."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

from .. import pipeline
from ..config import load_config, path
from ..health import run_checks
from ..providers import reset_cache

app = FastAPI(title="Persian Book Translator")
HERE = Path(__file__).parent

from fastapi.staticfiles import StaticFiles  # noqa: E402

app.mount("/fonts", StaticFiles(directory=HERE.parent / "render" / "fonts"), name="fonts")


def _book(book_id: str) -> dict:
    for b in pipeline.list_books(load_config()):
        if b["id"] == book_id:
            return b
    raise HTTPException(404, "book not found")


def _db(book_id: str):
    return pipeline.open_db(load_config(), book_id)


@app.on_event("startup")
def _startup():
    resumed = pipeline.resume_interrupted(load_config())
    if resumed:
        print("Resumed interrupted jobs:", ", ".join(resumed))


DIST = HERE / "dist"
if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/", response_class=HTMLResponse)
def index():
    """The shadcn/ui app (built from ui/) when present, else the simple fallback page."""
    page = DIST / "index.html" if (DIST / "index.html").exists() else HERE / "index.html"
    return page.read_text(encoding="utf-8")


@app.get("/classic", response_class=HTMLResponse)
def classic():
    return (HERE / "index.html").read_text(encoding="utf-8")


@app.get("/api/books")
def books():
    cfg = load_config()
    out = []
    for b in pipeline.list_books(cfg):
        dbp = path(cfg, "work") / b["id"] / "state.db"
        info = {"id": b["id"], "name": b["name"], "state": "new", "progress": {}}
        if dbp.exists():
            db = _db(b["id"])
            job = db.get("job", {})
            info["state"] = job.get("state", "idle")
            if info["state"] == "running" and not pipeline.is_running(b["id"]):
                info["state"] = "interrupted"
            info["progress"] = {st: db.stage_counts(st) for st in ("glossary", "translate", "review", "qa")}
            c = pipeline.actual_cost(cfg, db)
            info["cost"] = {"usd": c["total_usd"], "complete": c["complete"]}
        out.append(info)
    return out


@app.get("/api/config")
def config():
    cfg = load_config()
    return {"providers": list(cfg["providers"]), "stages": cfg["stages"], "prices": cfg["prices"]}


# -- providers (add/edit in the UI) -------------------------------------------
import re as _re  # noqa: E402

from ..config import api_key as _api_key  # noqa: E402
from ..config import delete_provider, save_price, save_provider  # noqa: E402


@app.get("/api/providers")
def providers_list():
    cfg = load_config()
    return [{"name": n, "kind": p.get("kind", "openai_compat"), "base_url": p.get("base_url", ""),
             "batch_supported": bool(p.get("batch_supported")), "local": bool(p.get("local")), "api_mode": p.get("api_mode", "auto"),
             "has_key": (not p.get("key_env")) or bool(_api_key(cfg, n)),
             "key_env": p.get("key_env", ""), "user": bool(p.get("user"))}
            for n, p in cfg["providers"].items()]


@app.post("/api/providers")
def providers_save(data: dict = Body(...)):
    name = (data.get("name") or "").strip().lower()
    if not _re.fullmatch(r"[a-z][a-z0-9_]{1,29}", name):
        raise HTTPException(400, "Name: 2-30 chars, lowercase letters, digits, underscore; start with a letter.")
    kind = data.get("kind", "openai_compat")
    if kind not in ("openai_compat", "gemini"):
        raise HTTPException(400, "kind must be openai_compat or gemini")
    url = (data.get("base_url") or "").strip().rstrip("/")
    if kind == "openai_compat" and not _re.match(r"https?://", url):
        raise HTTPException(400, "Base URL must start with http:// or https://")
    save_provider(name, {"kind": kind, "base_url": url, "batch_supported": bool(data.get("batch_supported")),
                         "local": bool(data.get("local")), "api_mode": data.get("api_mode") if data.get("api_mode") in ("auto", "chat", "responses") else "auto"}, (data.get("api_key") or "").strip() or None)
    reset_cache()
    return {"ok": True}


@app.delete("/api/providers/{name}")
def providers_delete(name: str):
    cfg = load_config()
    if name not in cfg["providers"] or not cfg["providers"][name].get("user"):
        raise HTTPException(400, "Only providers added in the web UI can be deleted.")
    delete_provider(name)
    reset_cache()
    return {"ok": True}


@app.get("/api/providers/{name}/models")
def providers_models(name: str):
    from ..providers import get_provider
    try:
        return {"models": get_provider(load_config(), name).list_models()}
    except Exception as e:  # noqa: BLE001
        return {"models": [], "error": str(e)[:300]}


@app.post("/api/providers/{name}/test")
def providers_test(name: str, data: dict = Body(...)):
    from ..providers import get_provider
    reset_cache()
    try:
        return {"ok": True, "detail": get_provider(load_config(), name).ping(data["model"])}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": str(e)[:400]}


@app.post("/api/prices")
def prices_save(data: dict = Body(...)):
    save_price(data["model"].strip(), float(data["input"]), float(data["output"]), {"source": "manual"})
    return {"ok": True}


@app.post("/api/pricing/import")
def pricing_import(data: dict = Body(...)):
    """Fetch the provider's published price list and store prices for its models."""
    from ..config import save_prices_bulk
    from ..pricing import fetch_prices
    cfg = load_config()
    name = data["provider"]
    p = cfg["providers"].get(name)
    if not p or not p.get("base_url"):
        raise HTTPException(400, "unknown provider or no base URL")
    try:
        found = fetch_prices(p["base_url"])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Could not read prices from {name}: {e}")
    prices, meta, skipped = {}, {}, []
    for model, info in found.items():
        if info.get("input") is None:
            skipped.append(model)
            continue
        prices[model] = (info["input"], info["output"])
        meta[model] = {"source": info["source"], "provider": name, "note": info.get("note", ""),
                       "cache_read": info.get("cache_read")}
    save_prices_bulk(prices, meta)
    return {"imported": len(prices), "skipped": skipped}


@app.get("/api/pricing")
def pricing_table(book: str = ""):
    """Every priced model with what this book would cost per job, cheapest first."""
    from ..config import price_meta
    cfg = load_config()
    meta = price_meta()
    est = None
    if book:
        db = _db(book)
        if db.get("extracted"):
            est = pipeline.estimate(cfg, db, db.get("settings", {}))
    rows = []
    for model, (pin, pout) in cfg["prices"].items():
        row = {"model": model, "input": pin, "output": pout, **{k: v for k, v in (meta.get(model) or {}).items()}}
        if est:
            t, q = est["profile"]["translate_all"], est["profile"]["judge"]
            row["book_translate_usd"] = round((t[0] * pin + t[1] * pout) / 1e6, 3)
            row["book_judge_usd"] = round((q[0] * pin + q[1] * pout) / 1e6, 3)
        rows.append(row)
    rows.sort(key=lambda r: (r["input"] + 4 * r["output"]))
    return {"rows": rows, "estimate": est}


@app.get("/api/book/{book_id}")
def book(book_id: str):
    b = _book(book_id)
    db = _db(book_id)
    cfg = load_config()
    from ..config import stage_settings
    from ..render.build import book_meta
    chapters = db.q("SELECT chapter, MIN(src) AS t, COUNT(*) AS n FROM segments WHERE kind='h1' GROUP BY chapter ORDER BY chapter")
    return {
        "id": book_id, "name": b["name"],
        "job": db.get("job", {}), "running": pipeline.is_running(book_id),
        "extracted": bool(db.get("extracted")), "extract_stats": db.get("extract_stats"),
        "glossary_approved": bool(db.get("glossary_approved")),
        "counts": {st: db.stage_counts(st) for st in ("glossary", "translate", "review", "qa")},
        "settings": {st: stage_settings(cfg, db.get("settings", {}), st) for st in ("glossary", "translate", "review", "qa", "qa2")},
        "meta": book_meta(db, book_id),
        "usage": db.get("usage", {}),
        "health": db.get("health"),
        "outputs": [Path(p).name for p in (db.get("outputs") or []) if Path(p).exists()],
        "chapters": [{"no": c["chapter"], "title": c["t"][:90]} for c in chapters],
        "failed": [{"id": t["id"], "stage": t["stage"], "error": t["error"], "segs": json.loads(t["seg_ids"])}
                   for t in db.q("SELECT * FROM tasks WHERE status='failed' ORDER BY id")],
    }


@app.post("/api/book/{book_id}/settings")
def save_settings(book_id: str, data: dict = Body(...)):
    db = _db(book_id)
    if "stages" in data:
        db.set("settings", data["stages"])
    if "meta" in data:
        db.set("book_meta", data["meta"])
    reset_cache()
    return {"ok": True}


@app.post("/api/book/{book_id}/health")
def health(book_id: str):
    b = _book(book_id)
    db = _db(book_id)
    reset_cache()
    rep = run_checks(load_config(), b["pdf"], db, None, db.get("settings", {}))
    db.set("health", rep)
    return rep


@app.get("/api/book/{book_id}/cost")
def cost(book_id: str):
    return pipeline.actual_cost(load_config(), _db(book_id))


@app.get("/api/book/{book_id}/estimate")
def estimate(book_id: str, chapters: str = ""):
    db = _db(book_id)
    if not db.get("extracted"):
        raise HTTPException(400, "extract the book first")
    ch = [int(c) for c in chapters.split(",") if c.strip()] or None
    return pipeline.estimate(load_config(), db, db.get("settings", {}), ch)


@app.post("/api/book/{book_id}/start")
def start(book_id: str, data: dict = Body(...)):
    b = _book(book_id)
    until = data.get("until", "render")
    if until not in pipeline.STAGES and until not in ("render_only", "qa_only", "qa_queued", "auto"):
        raise HTTPException(400, "bad stage")
    ch = data.get("chapters") or None
    pipeline.start_job(book_id, b["pdf"], until, ch)
    return {"ok": True}


@app.post("/api/book/{book_id}/stop")
def stop(book_id: str):
    pipeline.stop_job(book_id)
    return {"ok": True}


@app.post("/api/book/{book_id}/retry_failed")
def retry_failed(book_id: str):
    db = _db(book_id)
    db.x("UPDATE tasks SET status='pending', attempts=0, error=NULL WHERE status='failed'")
    return {"ok": True}


@app.post("/api/book/{book_id}/reset_stage")
def reset_stage(book_id: str, data: dict = Body(...)):
    """Redo a stage from scratch (e.g. after changing model). Keeps manual edits."""
    st = data["stage"]
    db = _db(book_id)
    if pipeline.is_running(book_id):
        raise HTTPException(409, "pause the job first")
    db.x("DELETE FROM tasks WHERE stage=?", (st,))
    if st == "translate":
        # the reviewed text is based on the old draft, so it is redone too
        db.x("DELETE FROM tasks WHERE stage='review'")
        db.x("UPDATE segments SET draft=NULL, final=NULL")
    elif st == "review":
        db.x("UPDATE segments SET final=NULL")
    elif st == "qa":
        db.x("DELETE FROM qa")
        db.x("DELETE FROM tasks WHERE stage='qa2'")
    elif st == "extract":
        db.x("DELETE FROM tasks")
        db.set("extracted", False)
    return {"ok": True}


# -- glossary ------------------------------------------------------------------
@app.get("/api/book/{book_id}/glossary")
def glossary(book_id: str):
    return [dict(g) for g in _db(book_id).glossary()]


@app.post("/api/book/{book_id}/glossary")
def glossary_save(book_id: str, data: dict = Body(...)):
    db = _db(book_id)
    for row in data.get("rows", []):
        if row.get("delete"):
            db.x("DELETE FROM glossary WHERE term=?", (row["term"],))
        elif row.get("term") and row.get("fa"):
            db.glossary_upsert(row["term"].strip(), row["fa"].strip(), row.get("note", ""), 1)
    if data.get("approve"):
        db.x("UPDATE glossary SET approved=1")
        db.set("glossary_approved", True)
    return {"ok": True}


@app.post("/api/book/{book_id}/glossary/import")
def glossary_import(book_id: str, data: dict = Body(...)):
    """Copy approved terms from another book for consistency across books."""
    src, dst = _db(data["from"]), _db(book_id)
    n = 0
    for g in src.glossary():
        if g["approved"]:
            dst.glossary_upsert(g["term"], g["fa"], g["note"] or "", 1)
            n += 1
    return {"imported": n}


# -- segments ------------------------------------------------------------------
@app.get("/api/book/{book_id}/segments")
def segments(book_id: str, offset: int = 0, limit: int = 40, chapter: int | None = None):
    db = _db(book_id)
    if chapter is not None:
        rows = db.q("SELECT * FROM segments WHERE chapter=? ORDER BY ord LIMIT ? OFFSET ?", (chapter, limit, offset))
    else:
        rows = db.q("SELECT * FROM segments ORDER BY ord LIMIT ? OFFSET ?", (limit, offset))
    total = db.q("SELECT COUNT(*) FROM segments")[0][0]
    return {"total": total, "rows": [dict(r) for r in rows]}


@app.post("/api/book/{book_id}/segment/{seg_id}")
def segment_edit(book_id: str, seg_id: int, data: dict = Body(...)):
    _db(book_id).set_seg(seg_id, "manual", data.get("manual") or None)
    return {"ok": True}


# -- quality -------------------------------------------------------------------
@app.get("/api/book/{book_id}/qa")
def qa_report(book_id: str):
    from .. import qa
    return qa.report(_db(book_id), load_config())


@app.post("/api/book/{book_id}/qa/run")
def qa_run(book_id: str, data: dict = Body(...)):
    b = _book(book_id)
    if data.get("sample_rate"):
        _db(book_id).set("qa_sample_rate", max(0.05, min(1.0, float(data["sample_rate"]))))
    pipeline.start_job(book_id, b["pdf"], "qa_only", data.get("chapters") or None)
    return {"ok": True}


@app.post("/api/book/{book_id}/qa/apply_fix")
def qa_apply_fix(book_id: str, data: dict = Body(...)):
    """Use the judge's corrected Persian as the manual text. By default a correction is
    applied only if it passes the completeness/number/script checks."""
    from .. import qa
    db = _db(book_id)
    ids = [int(i) for i in data.get("ids") or []] or None
    if data.get("validate", True):
        applied, rejected = qa.apply_safe_fixes(db, load_config(), ids)
        return {"applied": len(applied), "rejected": rejected}
    n = 0
    for sid in ids or []:
        r = db.q("SELECT fixed FROM qa WHERE seg_id=?", (sid,))
        if r and r[0]["fixed"]:
            db.set_seg(sid, "manual", r[0]["fixed"])
            n += 1
    return {"applied": n, "rejected": []}


@app.post("/api/book/{book_id}/qa/rejudge")
def qa_rejudge(book_id: str, data: dict = Body(...)):
    """Score these paragraphs again (e.g. after edits or applied fixes)."""
    from .. import qa
    b = _book(book_id)
    if pipeline.is_running(book_id):
        raise HTTPException(409, "A job is running for this book. Pause it first.")
    n = qa.queue_rejudge(_db(book_id), load_config(), data.get("ids") or [])
    pipeline.start_job(book_id, b["pdf"], "qa_queued")
    return {"queued": n}


@app.post("/api/book/{book_id}/autopilot")
def autopilot(book_id: str, data: dict = Body(default={})):
    """One click: extract, glossary, translate, review, quality check, safe fixes, typeset.
    Resumes from wherever the book is; finished work is never redone."""
    b = _book(book_id)
    if data.get("sample_rate"):
        _db(book_id).set("qa_sample_rate", max(0.05, min(1.0, float(data["sample_rate"]))))
    pipeline.start_job(book_id, b["pdf"], "auto")
    return {"ok": True}


@app.post("/api/books/upload")
async def upload_book(file: UploadFile = File(...)):
    """Add a PDF to the originals folder."""
    name = Path(file.filename or "book.pdf").name
    if not name.lower().endswith(".pdf"):
        raise HTTPException(400, "Please upload a PDF file.")
    data = await file.read()
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "This file is not a valid PDF.")
    if len(data) > 300 * 1024 * 1024:
        raise HTTPException(400, "PDF is larger than 300 MB.")
    dest = path(load_config(), "originals") / name
    if dest.exists():
        raise HTTPException(409, f"A book named {name} already exists.")
    dest.write_bytes(data)
    return {"id": pipeline.book_id_for(dest), "name": dest.stem}

@app.post("/api/book/{book_id}/qa/retranslate")
def qa_retranslate(book_id: str, data: dict = Body(...)):
    """Translate + review these paragraphs again from scratch."""
    b = _book(book_id)
    db = _db(book_id)
    if pipeline.is_running(book_id):
        raise HTTPException(409, "pause the job first")
    ids = [int(i) for i in data["ids"]]
    segs = db.segments(ids)
    for s in segs:
        db.x("UPDATE segments SET draft=NULL, final=NULL, manual=NULL WHERE id=?", (s["id"],))
        db.x("DELETE FROM qa WHERE seg_id=?", (s["id"],))
    db.add_tasks("translate", [[s["id"]] for s in segs])
    db.add_tasks("review", [[s["id"]] for s in segs])
    chapters = sorted({s["chapter"] for s in segs})
    pipeline.start_job(book_id, b["pdf"], "review", chapters)
    return {"queued": len(segs)}


@app.get("/api/book/{book_id}/file/{name}")
def download(book_id: str, name: str):
    from ..config import book_output_dir
    d = book_output_dir(load_config(), book_id)
    f = (d / name).resolve()
    if f.parent != d.resolve() or not f.exists():
        raise HTTPException(404)
    return FileResponse(f, filename=name)


@app.get("/api/book/{book_id}/log")
def log(book_id: str, lines: int = 80):
    from ..config import book_work_dir
    f = book_work_dir(load_config(), book_id) / "logs" / "job.log"
    if not f.exists():
        return {"lines": []}
    return {"lines": f.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]}
