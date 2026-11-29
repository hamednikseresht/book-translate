"""OCR fallback for pages without a text layer.

Primary engine: an Ollama vision OCR model (default glm-ocr:bf16, set in config.yaml).
Fallback: RapidOCR (ONNX, pip only) when Ollama is not reachable."""
from __future__ import annotations

import base64
import logging
import re

import httpx
import pymupdf as fitz

from .config import load_config
from .extract import Line

log = logging.getLogger(__name__)
_engine = None
OCR_SIZE = -1.0  # marker: extract.py classifies OCR lines by markup, not font size

PROMPT = ("Transcribe all text on this book page exactly, in reading order. Use Markdown: "
          "'# ' for chapter titles, '## ' for section headings, blank line between paragraphs. "
          "Omit running headers and page numbers. Output only the text.")


def _cfg() -> dict:
    return load_config().get("ocr", {}) or {}


def _ollama_ok(c: dict) -> bool:
    try:
        tags = httpx.get(c.get("base_url", "http://127.0.0.1:11434") + "/api/tags", timeout=3).json()
        names = [m["name"] for m in tags.get("models", [])]
        return c.get("model", "glm-ocr:bf16") in names
    except Exception:
        return False


def available() -> bool:
    if _ollama_ok(_cfg()):
        return True
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _ollama_page(page: fitz.Page, c: dict) -> list[list[Line]]:
    png = page.get_pixmap(dpi=c.get("dpi", 200)).tobytes("png")
    r = httpx.post(c.get("base_url", "http://127.0.0.1:11434") + "/api/generate", timeout=600, json={
        "model": c.get("model", "glm-ocr:bf16"), "prompt": PROMPT, "stream": False,
        "images": [base64.b64encode(png).decode()], "options": {"temperature": 0}})
    r.raise_for_status()
    text = r.json().get("response", "")
    text = re.sub(r"^```\w*\s*|\s*```$", "", text.strip())
    blocks = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if para:
            blocks.append([Line(" ".join(para.split("\n")), OCR_SIZE, para.startswith("#"), 0, 0, 0, 0)])
    return blocks


def _rapid_page(page: fitz.Page, dpi: int = 300) -> list[list[Line]]:
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    pix = page.get_pixmap(dpi=dpi)
    result, _ = _engine(pix.tobytes("png"))
    lines = []
    for box, text, conf in result or []:
        if conf >= 0.5 and text.strip():
            ys = [p[1] for p in box]
            lines.append(Line(text.strip(), OCR_SIZE, False, min(p[0] for p in box), min(ys), max(p[0] for p in box), max(ys)))
    lines.sort(key=lambda l: (round(l.y0 / 12), l.x0))
    blocks, cur = [], []
    for l in lines:
        if cur and l.y0 - cur[-1].y1 > (cur[-1].y1 - cur[-1].y0) * 0.9:
            blocks.append(cur)
            cur = []
        cur.append(l)
    if cur:
        blocks.append(cur)
    # drop running head / page number lines at top and bottom
    edge = lambda b: len(b) == 1 and len(b[0].text) < 80 and re.search(r"^\d+\s|\s\d+$|^\d+$", b[0].text)
    while blocks and edge(blocks[0]):
        blocks.pop(0)
    while blocks and edge(blocks[-1]):
        blocks.pop()
    return blocks


def ocr_page(page: fitz.Page) -> list[list[Line]]:
    c = _cfg()
    if c.get("engine", "ollama") == "ollama" and _ollama_ok(c):
        try:
            return _ollama_page(page, c)
        except Exception as e:  # noqa: BLE001
            log.warning("Ollama OCR failed on page %d (%s); using RapidOCR", page.number + 1, e)
    return _rapid_page(page)
