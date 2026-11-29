"""PDF -> ordered list of logical blocks (headings, paragraphs, quotes, footnotes).

Uses the PDF text layer through PyMuPDF; pages without usable text go to OCR.
Removes running heads/page numbers, rejoins hyphenation, merges paragraphs that
continue across page breaks and classifies blocks by font size and position."""
from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field

import pymupdf as fitz

log = logging.getLogger(__name__)

END_PUNCT = tuple('.?!:;"”’)]…')
REF_HEADINGS = re.compile(r"^\s*(references|bibliography|works cited|select bibliography|index|name index|subject index)\s*\d*\s*$", re.I)


@dataclass
class Line:
    text: str
    size: float
    bold: bool
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class Block:
    kind: str                # h1 h2 h3 p quote footnote
    text: str
    page: int                # 1-based source page
    size: float = 0.0
    x0: float = 0.0
    lines: list = field(default_factory=list)


def _norm_running(t: str) -> str:
    return re.sub(r"\d+|[ivxlc]+\b", "#", t.strip().lower())


def _page_lines(page: fitz.Page) -> list[list[Line]]:
    """Return blocks as lists of Line, in reading order."""
    d = page.get_text("dict", flags=fitz.TEXT_PRESERVE_LIGATURES | fitz.TEXT_MEDIABOX_CLIP)
    out = []
    for b in d["blocks"]:
        if b.get("type") != 0:
            continue
        lines = []
        for ln in b["lines"]:
            spans = [s for s in ln["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = "".join(s["text"] for s in ln["spans"]).strip()
            n = sum(len(s["text"]) for s in spans)
            size = sum(s["size"] * len(s["text"]) for s in spans) / max(n, 1)
            bold = sum(len(s["text"]) for s in spans if s["flags"] & 16 or "Bold" in s["font"]) > n / 2
            x0, y0, x1, y1 = ln["bbox"]
            lines.append(Line(text, round(size, 1), bold, x0, y0, x1, y1))
        if not lines:
            continue
        # Split where the type style changes (e.g. a bold heading line glued to its paragraph).
        cur = [lines[0]]
        for l in lines[1:]:
            p = cur[-1]
            if (l.bold != p.bold or abs(l.size - p.size) > 0.6) and (p.bold or l.bold or max(p.size, l.size) > min(p.size, l.size) * 1.08):
                out.append(cur)
                cur = []
            cur.append(l)
        out.append(cur)
    return out


def join_lines(lines: list[str]) -> str:
    """Join PDF lines, undoing end-of-line hyphenation."""
    out = ""
    for t in lines:
        t = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", t).strip()
        if not t:
            continue
        if not out:
            out = t
        elif out.endswith("-") and not out.endswith("--") and t[:1].islower():
            out = out[:-1] + t
        elif out.endswith(("­",)):
            out = out[:-1] + t
        else:
            out += " " + t
    return re.sub(r"\s+", " ", out).strip()


def extract(pdf_path: str, ocr_fn=None, progress=None) -> tuple[list[Block], dict]:
    doc = fitz.open(pdf_path)
    if doc.needs_pass:
        raise RuntimeError("PDF is encrypted")
    n = len(doc)
    pages_raw: list[list[list[Line]]] = []
    ocr_pages = []
    for i, page in enumerate(doc):
        blocks = _page_lines(page)
        chars = sum(len(l.text) for b in blocks for l in b)
        if chars < 40 and (page.get_images() or page.get_drawings()) and ocr_fn:
            log.info("page %d: no text layer, running OCR", i + 1)
            blocks = ocr_fn(page)
            ocr_pages.append(i + 1)
        pages_raw.append(blocks)
        if progress:
            progress(i + 1, n)

    # Body font size: most common size weighted by characters.
    sizes = Counter()
    for blocks in pages_raw:
        for b in blocks:
            for l in b:
                if l.size > 0:
                    sizes[l.size] += len(l.text)
    body = sizes.most_common(1)[0][0] if sizes else 10.0

    # Running heads/feet: short lines near page edges repeating on many pages.
    edge = Counter()
    for pi, blocks in enumerate(pages_raw):
        h = doc[pi].rect.height
        for b in blocks:
            for l in b:
                if l.size > 0 and (l.y1 < h * 0.09 or l.y0 > h * 0.91) and len(l.text) < 90:
                    edge[_norm_running(l.text)] += 1
    running = {k for k, c in edge.items() if c >= max(3, n * 0.04)}

    # Left text margin (most common line start) for indentation detection.
    starts = Counter(round(l.x0) for blocks in pages_raw for b in blocks for l in b if l.size == body)
    margin = starts.most_common(1)[0][0] if starts else 0
    ends = Counter(round(l.x1) for blocks in pages_raw for b in blocks for l in b if l.size == body)
    right = ends.most_common(1)[0][0] if ends else 10_000

    # Heading size ranks.
    big = sorted({s for s, c in sizes.items() if s >= body * 1.12 and c > 20}, reverse=True)
    def heading_kind(size: float) -> str:
        if not big:
            return "h3"
        idx = big.index(min(big, key=lambda s: abs(s - size)))
        return "h1" if idx == 0 or size >= body * 1.6 else ("h2" if idx == 1 else "h3")

    out: list[Block] = []
    for pi, blocks in enumerate(pages_raw):
        page = doc[pi]
        h = page.rect.height
        for b in blocks:
            if b and b[0].size < 0:  # OCR output: classify by Markdown markup
                t = join_lines([l.text for l in b])
                m = re.match(r"(#{1,3})\s+(.*)", t)
                if m:
                    out.append(Block("h" + str(len(m.group(1))), m.group(2).strip(), pi + 1, body, margin))
                elif t and not re.fullmatch(r"[\d\W]+", t):
                    out.append(Block("p", t, pi + 1, body, margin))
                continue
            lines = [l for l in b if not ((l.y1 < h * 0.09 or l.y0 > h * 0.91)
                                         and (_norm_running(l.text) in running or re.fullmatch(r"[\divxlc]+", l.text.strip(), re.I)))]
            if not lines:
                continue
            avg = sum(l.size for l in lines) / len(lines)
            text = join_lines([l.text for l in lines])
            if not text or re.fullmatch(r"[\d\W]+", text):
                continue
            if avg >= body * 1.12 and len(text) < 220:
                kind = heading_kind(avg)
            elif (all(l.bold for l in lines) and avg >= body * 0.98 and len(text) < 200
                  and not text.endswith((".", ",", ";"))):
                if re.match(r"(chapter|part)\b|\d+\.?\s+[A-Z]", text, re.I) and avg > body * 1.04:
                    kind = "h1"
                else:
                    kind = "h2" if avg > body * 1.04 else "h3"
            elif avg <= body * 0.9 and lines[0].y0 > h * 0.6:
                kind = "footnote"
            elif (avg <= body * 0.95 and min(l.x0 for l in lines) > margin + 15
                  and max(l.x1 for l in lines) < right - 10):
                kind = "quote"  # indented on both sides, smaller type
            else:
                kind = "p"
            # A text block may hold several paragraphs: split at indented lines.
            if kind == "p" and len(lines) > 1:
                cur = [lines[0]]
                for l in lines[1:]:
                    prev = cur[-1]
                    indented = l.x0 > margin + 8 and abs(prev.x0 - margin) < 4
                    short_prev = prev.x1 < max(x.x1 for x in lines) - 40 and prev.text.endswith(END_PUNCT)
                    if indented or short_prev:
                        out.append(Block("p", join_lines([c.text for c in cur]), pi + 1, avg, cur[0].x0, cur))
                        cur = [l]
                    else:
                        cur.append(l)
                out.append(Block("p", join_lines([c.text for c in cur]), pi + 1, avg, cur[0].x0, cur))
            else:
                out.append(Block(kind, text, pi + 1, avg, lines[0].x0, lines))

    out = _merge_across_pages(out, margin)
    if sum(len(PAGE_MARK.findall(b.text)) for b in out) > 20:  # e-book with page markers
        out = _clean_markers(out)
    out = _merge_headings(out)
    toc = [t for t in doc.get_toc() if t[2] > 0]
    used_toc = len(toc) >= 5 and _apply_toc(out, toc)
    out = _drop_sections(out)
    stats = {"pages": n, "body_size": body, "ocr_pages": ocr_pages, "running_heads": len(running),
             "used_pdf_outline": bool(used_toc)}
    return out, stats


PAGE_MARK = re.compile(r"\bPage(?:\s+Break)?\s+\d+\b", re.I)
PART_HEAD = re.compile(r"^(part|appendix|book|chapter|lecture)\s+([ivxlcdm]+|\d+)\b|^(editors?'?s?'? preface|preface|introduction|footnotes)\b", re.I)
STARTS_REMARK = re.compile(r"^(\d+\.\s|\(\d+\)|\(?[a-z]\)\s|[•\-–])")


def _clean_markers(blocks: list[Block]) -> list[Block]:
    """Electronic editions often carry page markers ("Page 20", "Page Break 20") and
    stray reference numbers between lines; they split paragraphs into fragments.
    Remove them, re-join the fragments, and promote PART/APPENDIX headings to chapters."""
    out: list[Block] = []
    for b in blocks:
        t = re.sub(r"\s{2,}", " ", PAGE_MARK.sub(" ", b.text)).strip()
        if not t or re.fullmatch(r"[\d\s.,;:()\-–]+", t):
            continue
        b.text = t
        if b.kind in ("h2", "h3", "p") and len(t) < 80 and PART_HEAD.match(t) and not t.endswith("."):
            b.kind = "h1"
        if b.kind == "footnote" and out and out[-1].kind in ("p", "quote") and not out[-1].text.endswith(END_PUNCT):
            b.kind = "p"  # small-type continuation misread as a footnote
        last = out[-1] if out else None
        if (last and b.kind == "p" and last.kind == "p" and b.page - last.page <= 1
                and not last.text.endswith(END_PUNCT) and not STARTS_REMARK.match(t)):
            last.text = (last.text[:-1] + t) if (last.text.endswith("-") and t[:1].islower()) else f"{last.text} {t}"
            continue
        out.append(b)
    return out


def _merge_headings(blocks: list[Block]) -> list[Block]:
    """A multi-line title often arrives as several heading blocks: join them."""
    out: list[Block] = []
    for b in blocks:
        last = out[-1] if out else None
        if (last and b.kind in ("h1", "h2", "h3") and last.kind == b.kind and last.page == b.page
                and len(last.text) + len(b.text) < 220
                and not re.match(r"\d+(\.\d+)+\s", b.text)  # "2.1 Introduction" is a new heading
                and not DROP_HEADINGS.match(last.text) and not REF_HEADINGS.match(last.text)):
            sep = ": " if re.fullmatch(r"(chapter|part)\s+\w+", last.text, re.I) else " "
            last.text = last.text + sep + b.text
            continue
        out.append(b)
    return out


def _key(t: str) -> str:
    t = re.sub(r"^\s*(chapter\s+)?(\d+(\.\d+)*|[IVXivx]+)(?:[.:)]\s*|\s+)", "",
               t.replace("\t", " ").replace("\xa0", " "))
    return re.sub(r"[^a-z]", "", t.lower())


def _apply_toc(blocks: list[Block], toc) -> bool:
    """Use the PDF's bookmarks (outline) as the authoritative heading structure."""
    by_page: dict[int, list[Block]] = {}
    for b in blocks:
        by_page.setdefault(b.page, []).append(b)
    matched = set()
    for level, title, page in toc:
        k = _key(title)
        if len(k) < 3:
            continue
        for b in by_page.get(page, []) + by_page.get(page + 1, []):
            bk = _key(b.text)
            if bk and len(b.text) < 250 and (bk.startswith(k[:40]) or k.startswith(bk[:40]) and len(bk) >= 6):
                b.kind = "h1" if level == 1 else ("h2" if level == 2 else "h3")
                matched.add(id(b))
                break
    if len(matched) < len(toc) * 0.5:
        return False
    for b in blocks:  # font-guessed top-level headings not in the outline are demoted
        if b.kind == "h1" and id(b) not in matched:
            b.kind = "h3"
    return True


DROP_HEADINGS = re.compile(r"^\s*(table of )?contents\s*\d*\s*$|^\s*(name |subject )?index\s*\d*\s*$|^\s*book cover\s*$|^\s*title\s?page\s*$|^\s*copyright( page)?\s*$", re.I)


def _drop_sections(blocks: list[Block]) -> list[Block]:
    """Original table of contents and index are dropped: page numbers would be wrong.
    (The Persian book gets its own generated table of contents.)"""
    out, dropping, level = [], False, None
    heads = [(i, re.sub(r"[^a-z]", "", b.text.lower())[:30]) for i, b in enumerate(blocks) if b.kind in ("h1", "h2", "h3")]
    later = {}
    for i, k in heads:
        later.setdefault(k, []).append(i)
    for idx, b in enumerate(blocks):
        if b.kind in ("h1", "h2", "h3"):
            key = re.sub(r"[^a-z]", "", b.text.lower())[:30]
            repeated_later = bool(key) and any(j > idx and (k.startswith(key) or key.startswith(k))
                                               for j, k in heads)
            if dropping and repeated_later:
                continue  # an entry of the original table of contents
            if dropping and (b.kind == "h1" or level != "h1"):
                dropping = False
            if DROP_HEADINGS.match(b.text):
                dropping, level = True, b.kind
                continue
        if not dropping:
            out.append(b)
    return out


def _merge_across_pages(blocks: list[Block], margin: float) -> list[Block]:
    """Join a paragraph cut by a page break (or by footnotes sitting between)."""
    out: list[Block] = []
    pending_notes: list[Block] = []
    for b in blocks:
        if b.kind == "footnote":
            pending_notes.append(b)
            continue
        last = out[-1] if out else None
        if (last and b.kind == "p" and last.kind == "p" and b.page == last.page + 1
                and not last.text.endswith(END_PUNCT)
                and (b.text[:1].islower() or b.x0 <= margin + 3)):
            if last.text.endswith("-") and b.text[:1].islower():
                last.text = last.text[:-1] + b.text
            else:
                last.text += " " + b.text
            continue
        if pending_notes and (b.page != pending_notes[-1].page):
            out.extend(pending_notes)
            pending_notes = []
        out.append(b)
    out.extend(pending_notes)
    return out


def mark_latin_sections(blocks: list[Block]) -> list[bool]:
    """Bibliography and index sections stay in the original (not translated)."""
    keep, on = [], False
    for b in blocks:
        if b.kind in ("h1", "h2"):
            on = bool(REF_HEADINGS.match(b.text))
        keep.append(on and b.kind not in ("h1", "h2"))
    return keep
