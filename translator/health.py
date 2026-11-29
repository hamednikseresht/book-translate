"""Preflight checks run before every job (and from the UI)."""
from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

from .config import ROOT, stage_settings

FONT_DIR = Path(__file__).parent / "render" / "fonts"


def _c(name, ok, detail="", required=True):
    return {"name": name, "ok": bool(ok), "detail": detail, "required": required}


def run_checks(cfg: dict, pdf: Path | None, db=None, stages=None, book_settings=None, ping=True) -> list[dict]:
    stages = stages or ["extract", "glossary", "translate", "review", "render"]
    out = []
    for mod in ["fitz", "openai", "httpx", "yaml", "fastapi"]:
        out.append(_c(f"python package {mod}", importlib.util.find_spec(mod), "pip install -r requirements.txt"))
    from .ocr import _cfg, _ollama_ok
    oc = _cfg()
    out.append(_c(f"OCR model {oc.get('model', 'glm-ocr:bf16')} (Ollama)", _ollama_ok(oc),
                  "used only for scanned pages; RapidOCR is the fallback", required=False))
    out.append(_c("OCR fallback (rapidocr)", importlib.util.find_spec("rapidocr_onnxruntime"),
                  "pip install rapidocr-onnxruntime", required=False))

    free = shutil.disk_usage(ROOT).free / 1e9
    out.append(_c("disk space", free > 1, f"{free:.1f} GB free"))

    if pdf is not None:
        try:
            import pymupdf as fitz
            d = fitz.open(pdf)
            out.append(_c("PDF readable", not d.needs_pass, f"{len(d)} pages" + (" (encrypted)" if d.needs_pass else "")))
        except Exception as e:  # noqa: BLE001
            out.append(_c("PDF readable", False, str(e)))
    if db is not None:
        out.append(_c("state database", db.integrity_ok(), str(db.path)))

    if "render" in stages:
        fonts = list(FONT_DIR.glob("*.ttf")) + list(FONT_DIR.glob("*.otf"))
        out.append(_c("Persian fonts", len(fonts) >= 2, f"{len(fonts)} font files in {FONT_DIR}"))
        out.append(_c("Paged.js", (Path(__file__).parent / "render" / "static" / "paged.polyfill.js").exists(),
                      "render/static/paged.polyfill.js"))
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                exe = p.chromium.executable_path
            out.append(_c("Chromium (Playwright)", Path(exe).exists(), "python -m playwright install chromium"))
        except Exception as e:  # noqa: BLE001
            out.append(_c("Chromium (Playwright)", False, f"{e}. Run: python -m playwright install chromium"))
        try:
            import pypandoc
            out.append(_c("pandoc (DOCX)", True, pypandoc.get_pandoc_version()))
        except Exception as e:  # noqa: BLE001
            out.append(_c("pandoc (DOCX)", False, f"{e}. pip install pypandoc-binary"))

    from .providers import get_provider
    seen = set()
    for st in ("glossary", "translate", "review", "qa", "qa2"):
        if st not in stages and not (st == "qa2" and "qa" in stages):
            continue
        s = stage_settings(cfg, book_settings, st)
        if not s.get("model"):
            continue  # optional stage not configured
        from .config import stage_candidates
        cands = stage_candidates(cfg, s)
        key = tuple(cands)
        if key in seen:
            continue
        seen.add(key)
        label = f"LLM {st}: {s['provider']}/{s['model']}" + (f" (+{len(cands) - 1} fallback)" if len(cands) > 1 else "")
        notes, ok = [], False
        for prov_name, model in cands:
            try:
                prov = get_provider(cfg, prov_name)
                note = prov.ping(model) if ping else "configured"
                notes.append(f"{prov_name}/{model}: OK {note}")
                ok = True
                break
            except Exception as e:  # noqa: BLE001
                notes.append(f"{prov_name}/{model}: {str(e)[:150]}")
        if ok and len(notes) > 1:
            notes.insert(0, "primary unavailable, will use fallback")
        out.append(_c(label, ok, " | ".join(notes)[:600]))
    return out
