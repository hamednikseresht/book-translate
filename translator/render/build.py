"""Segments -> book HTML -> PDF (Paged.js in Chromium) and DOCX (pandoc)."""
from __future__ import annotations

import html
import re
import shutil
import time
from pathlib import Path

from ..postprocess_fa import normalize, to_fa_digits

HERE = Path(__file__).parent
PAGE_SIZES = {"roqee": ("148mm", "210mm"), "vaziri": ("170mm", "240mm"), "a5": ("148mm", "210mm")}
LATIN_RUN = re.compile(r"(\(?[A-Za-z][A-Za-z0-9 ,.;:'’\-()]*[A-Za-z0-9.)])")


def seg_text(s) -> tuple[str, bool]:
    """Best available Persian text; (text, is_persian)."""
    for f in ("manual", "final", "draft"):
        if s[f]:
            return s[f], True
    return s["src"], False


def book_meta(db, book_id: str) -> dict:
    m = db.get("book_meta", {}) or {}
    m.setdefault("title_fa", book_id.replace("_", " "))
    m.setdefault("author_fa", "")
    m.setdefault("title_en", book_id.replace("_", " "))
    m.setdefault("author_en", "")
    return m


SUPERS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "۰۱۲۳۴۵۶۷۸۹")


def _esc_fa(t: str) -> str:
    t = html.escape(t)
    t = LATIN_RUN.sub(r'<span class="ltr">\1</span>', t)
    # author's note markers (superscript digits, or ASCII digits glued after punctuation)
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: f'<span class="srcref">{m.group(0).translate(SUPERS)}</span>', t)
    # ASCII digits only (Persian section numbers like «۱.۱» are untouched), glued after a letter or its punctuation
    t = re.sub(r"(?:(?<=[ء-يپ-ی][.،؛:»])|(?<=[ء-يپ-ی]))([0-9]{1,3})(?=\s|$)",
               lambda m: f'<span class="srcref">{to_fa_digits(m.group(1))}</span>', t)
    return t


class TermNotes:
    """Adds the Latin original of glossary terms as a footnote at first occurrence."""

    def __init__(self, terms: list[tuple[str, str]], enabled: bool):
        items = [(fa, en) for en, fa in terms if len(fa) > 2]
        items.sort(key=lambda x: -len(x[0]))
        self.items = items if enabled else []
        self.used: set[str] = set()
        self.n = 0  # footnote number, restarts each chapter

    def apply_html(self, escaped: str) -> str:
        # Find first occurrences (longest terms win on overlap), then number by position.
        hits, taken = [], []
        for fa, en in self.items:
            if fa in self.used:
                continue
            e = html.escape(fa)
            i = escaped.find(e)
            if i < 0 or "<" in escaped[i:i + len(e)]:
                continue
            end = i + len(e)
            if any(i < b and end > a for a, b in taken):
                continue
            taken.append((i, end))
            hits.append((end, fa, en))
        hits.sort()
        numbered = []
        for end, fa, en in hits:
            self.used.add(fa)
            self.n += 1
            numbered.append((end, self.n, en))
        for end, n, en in reversed(numbered):
            note = f'<sup class="fnref">{to_fa_digits(n)}</sup><span class="fn">{n}. {html.escape(en)}</span>'
            escaped = escaped[:end] + note + escaped[end:]
        return escaped

    def apply_md(self, text: str) -> str:
        for fa, en in self.items:
            if fa in self.used or fa not in text:
                continue
            self.used.add(fa)
            i = text.find(fa) + len(fa)
            text = text[:i] + f"^[{en}]" + text[i:]
        return text


def _chapters(db):
    """Group segments: list of (chapter_no, [segments])."""
    out, cur, no = [], [], None
    for s in db.segments():
        if s["kind"] == "h1" and cur:
            out.append((no, cur))
            cur = []
        no = s["chapter"]
        cur.append(s)
    if cur:
        out.append((no, cur))
    return out


FA_ORDER = "آاءأإئؤبپتثجچحخدذرزژسشصضطظعغفقکگلمنوهی"


def fa_sort_key(t: str):
    t = re.sub(r"[ً-ٟٔ‌ ـ]", "", t).replace("ي", "ی").replace("ك", "ک")
    return [FA_ORDER.index(c) if c in FA_ORDER else 100 + ord(c) for c in t]


ORNAMENT = ('<svg class="orn" viewBox="0 0 120 12" xmlns="http://www.w3.org/2000/svg">'
            '<path d="M0 6 H48 M72 6 H120" stroke="currentColor" stroke-width="0.7"/>'
            '<path d="M60 0 L66 6 L60 12 L54 6 Z" fill="currentColor"/>'
            '<circle cx="50" cy="6" r="1.4" fill="currentColor"/><circle cx="70" cy="6" r="1.4" fill="currentColor"/></svg>')

# Eight-point star (khatam) tile for the cover pattern.
COVER_TILE = ("data:image/svg+xml;utf8," + re.sub(r"\s+", " ", """
<svg xmlns='http://www.w3.org/2000/svg' width='60' height='60' viewBox='0 0 60 60'>
<g fill='none' stroke='%23c9a75a' stroke-opacity='0.35' stroke-width='0.8'>
<rect x='18' y='18' width='24' height='24'/><rect x='18' y='18' width='24' height='24' transform='rotate(45 30 30)'/>
<circle cx='30' cy='30' r='6'/><path d='M0 0 L18 18 M60 0 L42 18 M0 60 L18 42 M60 60 L42 42'/></g></svg>""").strip())


def _translated_chapters(db):
    """Chapters with at least one translated body paragraph; untranslated text is omitted."""
    out = []
    for no, segs in _chapters(db):
        from ..extract import REF_HEADINGS
        segs = [s for s in segs if not s["keep_latin"]
                and not (s["kind"] in ("h1", "h2", "h3") and REF_HEADINGS.match(s["src"]))]
        if any(seg_text(s)[1] and s["kind"] in ("p", "quote") for s in segs):
            out.append((no, [s for s in segs if seg_text(s)[1]]))
    return out


def _used_glossary(db, chapters, min_count: int = 3, max_terms: int = 400) -> list[tuple[str, str]]:
    """Key terms only: those used at least `min_count` times in the translated text,
    most frequent first, capped at `max_terms` (keeps footnotes and appendix readable)."""
    src = " ".join(s["src"].lower() for _, segs in chapters for s in segs)
    counted = []
    for g in db.glossary():
        if not g["fa"]:
            continue
        n = len(re.findall(r"\b" + re.escape(g["term"].lower()) + r"s?\b", src))
        if n >= min_count:
            counted.append((n, g["term"], g["fa"].strip()))
    counted.sort(key=lambda x: -x[0])
    return [(t, fa) for _, t, fa in counted[:max_terms]]


def _glossary_html(terms: list[tuple[str, str]]) -> str:
    if not terms:
        return ""
    en_fa = sorted(terms, key=lambda x: x[0].lower())
    fa_en = sorted(terms, key=lambda x: fa_sort_key(x[1]))

    def rows(items, fa_first):
        out, letter = [], None
        for en, fa in items:
            first = fa.strip()[0].replace("آ", "ا") if fa_first else en.strip()[0].upper()
            if first != letter:
                letter = first
                out.append(f'<div class="gl-letter">{html.escape(letter)}</div>')
            cells = [f'<span class="gl-fa">{html.escape(fa)}</span>', f'<span class="gl-en">{html.escape(en)}</span>']
            out.append('<div class="gl-row">' + ''.join(cells if fa_first else cells[::-1]) + '</div>')
        return "".join(out)

    return (f'<section class="glossary" id="glossary-en"><h1 class="backmatter">واژه‌نامهٔ انگلیسی ـ فارسی</h1>'
            f'<div class="gl-cols">{rows(en_fa, False)}</div></section>'
            f'<section class="glossary" id="glossary-fa"><h1 class="backmatter">واژه‌نامهٔ فارسی ـ انگلیسی</h1>'
            f'<div class="gl-cols">{rows(fa_en, True)}</div></section>')


def build_html(cfg: dict, db, book_id: str) -> str:
    r = cfg["render"]
    meta = book_meta(db, book_id)
    digits = r.get("persian_digits", True)
    w, h = PAGE_SIZES.get(r.get("page_size", "roqee"), PAGE_SIZES["roqee"])
    chapters = _translated_chapters(db)
    terms = _used_glossary(db, chapters)
    notes = TermNotes(terms, r.get("term_footnotes", True))
    toc, body = [], []
    for no, segs in chapters:
        parts, endnotes = [], []
        notes.n = 0
        for s in segs:
            text = normalize(seg_text(s)[0], digits)
            kind = s["kind"]
            if kind == "h1":
                anchor = f"s{s['id']}"
                toc.append((kind, anchor, text))
                parts.append(f'<header class="chap-head"><div class="chap-orn">{ORNAMENT}</div>'
                             f'<h1 id="{anchor}">{_esc_fa(text)}</h1></header>')
            elif kind == "h2":
                anchor = f"s{s['id']}"
                toc.append((kind, anchor, text))
                parts.append(f'<h2 id="{anchor}">{_esc_fa(text)}</h2>')
            elif kind == "h3":
                parts.append(f"<h3>{_esc_fa(text)}</h3>")
            elif kind == "footnote":
                endnotes.append(f"<p>{_esc_fa(text)}</p>")
            elif kind == "quote":
                parts.append(f"<blockquote><p>{notes.apply_html(_esc_fa(text))}</p></blockquote>")
            else:
                parts.append(f"<p>{notes.apply_html(_esc_fa(text))}</p>")
        if endnotes:
            parts.append('<div class="notes"><h3>یادداشت‌های نویسنده</h3>' + "".join(endnotes) + "</div>")
        cls = "chapter" if segs and segs[0]["kind"] == "h1" else "front-text"
        body.append(f'<section class="{cls}">' + "\n".join(parts) + "</section>")

    if terms:
        toc.append(("h1", "glossary-en", "واژه‌نامهٔ انگلیسی ـ فارسی"))
        toc.append(("h1", "glossary-fa", "واژه‌نامهٔ فارسی ـ انگلیسی"))
    toc_html = "".join(
        f'<li class="{"l1" if k == "h1" else "l2"}"><a href="#{a}">{_esc_fa(t)}<span class="dots"></span></a></li>'
        for k, a, t in toc)
    translator = r.get("translator") or meta.get("translator", "")
    tr_line = f'ترجمهٔ {html.escape(translator)}' if translator else ""
    style = (f":root{{--page-w:{w};--page-h:{h};--body-size:{r.get('body_size_pt', 11.5)}pt;"
             f"--lh:{r.get('line_height', 1.85)};--cover-tile:url(\"{COVER_TILE}\");}}")
    css = (HERE / "book.css").read_text(encoding="utf-8").replace("var(--page-w) var(--page-h)", f"{w} {h}")
    E = html.escape
    return f"""<!doctype html>
<html lang="fa"><head><meta charset="utf-8">
<title>{E(meta['title_fa'])}</title>
<style>{style}
{css}</style>
<script>window.PagedConfig = {{ after: () => {{ window.__pagedDone = true; }} }};</script>
<script src="paged.polyfill.js"></script>
</head><body>
<div class="booktitle-string">{E(meta['title_fa'])}</div>
<div class="cover"><div class="cover-frame">
  <div class="cover-top">{ORNAMENT}</div>
  <div class="cover-title">{E(meta['title_fa'])}</div>
  <div class="cover-rule"></div>
  <div class="cover-author">{E(meta['author_fa'])}</div>
  <div class="cover-tr">{tr_line}</div>
  <div class="cover-orig">{E(meta['title_en'])}<br>{E(meta['author_en'])}</div>
  <div class="cover-bottom">{ORNAMENT}</div>
</div></div>
<div class="halftitle"><div class="ht">{E(meta['title_fa'])}</div></div>
<div class="titlepage">
  <div class="tp-title">{E(meta['title_fa'])}</div>
  <div class="tp-orn">{ORNAMENT}</div>
  <div class="tp-author">{E(meta['author_fa'])}</div>
  <div class="tp-tr">{tr_line}</div>
</div>
<div class="colophon"><table>
  <tr><td>سرشناسه:</td><td>{E(meta['author_fa'])}</td></tr>
  <tr><td>عنوان:</td><td>{E(meta['title_fa'])}</td></tr>
  <tr><td>مترجم:</td><td>{E(translator)}</td></tr>
  <tr><td>عنوان اصلی:</td><td class="ltr">{E(meta['title_en'])}</td></tr>
  <tr><td>نویسندهٔ اصلی:</td><td class="ltr">{E(meta['author_en'])}</td></tr>
  <tr><td>یادداشت:</td><td>این ترجمه برای مطالعهٔ شخصی تهیه شده است.</td></tr>
</table></div>
<nav class="toc"><h2>فهرست</h2><ol>{toc_html}</ol></nav>
{''.join(body)}
{_glossary_html(terms)}
</body></html>"""


def build_markdown(cfg: dict, db, book_id: str) -> str:
    r = cfg["render"]
    meta = book_meta(db, book_id)
    digits = r.get("persian_digits", True)
    chapters = _translated_chapters(db)
    terms = _used_glossary(db, chapters)
    notes = TermNotes(terms, r.get("term_footnotes", True))

    def esc(t: str) -> str:
        return re.sub(r"([\\`*_\[\]#<>|])", r"\\\1", t)

    out = [f"---\ntitle: \"{meta['title_fa']}\"\nauthor: \"{meta['author_fa']}\"\nlang: fa-IR\ndir: rtl\n---\n"]
    for _, segs in chapters:
        endnotes = []
        for s in segs:
            t = esc(normalize(seg_text(s)[0], digits))
            k = s["kind"]
            if k in ("h1", "h2", "h3"):
                out.append("#" * int(k[1]) + " " + t + "\n")
            elif k == "footnote":
                endnotes.append(t)
            elif k == "quote":
                out.append("> " + notes.apply_md(t) + "\n")
            else:
                out.append(notes.apply_md(t) + "\n")
        if endnotes:
            out.append("### یادداشت‌های نویسنده\n")
            out.extend(e + "\n" for e in endnotes)
    if terms:
        out.append("# واژه‌نامهٔ انگلیسی ـ فارسی\n")
        out.append("| English | فارسی |\n|---|---|")
        out.extend(f"| {esc(en)} | {esc(fa)} |" for en, fa in sorted(terms, key=lambda x: x[0].lower()))
        out.append("\n# واژه‌نامهٔ فارسی ـ انگلیسی\n")
        out.append("| فارسی | English |\n|---|---|")
        out.extend(f"| {esc(fa)} | {esc(en)} |" for en, fa in sorted(terms, key=lambda x: fa_sort_key(x[1])))
        out.append("")
    return "\n".join(out)


def _reference_docx(cfg: dict, work: Path) -> Path:
    """Pandoc reference document with Persian fonts and RTL paragraphs."""
    import pypandoc
    from docx import Document
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt

    ref = work / "reference.docx"
    pypandoc.convert_text("x", "docx", format="md", outputfile=str(ref))  # pandoc's default styles
    d = Document(str(ref))
    r = cfg["render"]
    for st in d.styles:
        if st.type != 1:  # paragraph styles only
            continue
        rpr = st.element.get_or_add_rPr()
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.insert(0, fonts)
        head = st.name.lower().startswith(("heading", "title"))
        fa_font = r.get("heading_font") if head else r.get("body_font")
        fonts.set(qn("w:cs"), fa_font)
        fonts.set(qn("w:ascii"), r.get("latin_font"))
        fonts.set(qn("w:hAnsi"), r.get("latin_font"))
        if rpr.find(qn("w:rtl")) is None:
            rpr.append(OxmlElement("w:rtl"))
        ppr = st.element.get_or_add_pPr()
        if ppr.find(qn("w:bidi")) is None:
            ppr.insert(0, OxmlElement("w:bidi"))
        if st.name in ("Normal", "Body Text", "First Paragraph"):
            szcs = OxmlElement("w:szCs")
            szcs.set(qn("w:val"), str(int(r.get("body_size_pt", 11.5) * 2 + 2)))
            rpr.append(szcs)
            st.font.size = Pt(r.get("body_size_pt", 11.5))
            jc = OxmlElement("w:jc")
            jc.set(qn("w:val"), "both")
            ppr.append(jc)
    d.save(str(ref))
    return ref


def _writable(p: Path) -> Path:
    """If the file is open in a viewer (locked on Windows), write a new copy beside it."""
    try:
        if p.exists():
            with open(p, "ab"):
                pass
        return p
    except PermissionError:
        return p.with_name(f"{p.stem}.{time.strftime('%Y%m%d-%H%M%S')}{p.suffix}")


def render_book(cfg: dict, db, book_id: str, out_dir: Path, progress=None) -> list[Path]:
    work = db.path.parent / "render"
    work.mkdir(exist_ok=True)
    shutil.copy(HERE / "book.css", work / "book.css")
    shutil.copy(HERE / "static" / "paged.polyfill.js", work / "paged.polyfill.js")
    shutil.copytree(HERE / "fonts", work / "fonts", dirs_exist_ok=True)
    html_path = work / "book.html"
    html_path.write_text(build_html(cfg, db, book_id), encoding="utf-8")
    files = []

    if progress:
        progress("Typesetting PDF (Paged.js)... large books take a few minutes")
    pdf_path = _writable(out_dir / f"{book_id}.fa.pdf")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--allow-file-access-from-files"])
        page = browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(html_path.as_uri(), wait_until="load", timeout=120_000)
        t0 = time.time()
        while not page.evaluate("window.__pagedDone === true"):
            if errors:
                browser.close()
                raise RuntimeError(f"Paged.js error: {errors[0][:300]}")
            if time.time() - t0 > 3600:
                browser.close()
                raise RuntimeError("Paged.js layout timed out after 60 min")
            n = page.evaluate("document.querySelectorAll('.pagedjs_page').length")
            if progress:
                progress(f"Typesetting PDF... {n} pages laid out")
            page.wait_for_timeout(3000)
        page.pdf(path=str(pdf_path), prefer_css_page_size=True, print_background=True)
        browser.close()
    files.append(pdf_path)

    if progress:
        progress("Building DOCX (pandoc)...")
    import pypandoc
    md = build_markdown(cfg, db, book_id)
    (work / "book.md").write_text(md, encoding="utf-8")
    docx_path = _writable(out_dir / f"{book_id}.fa.docx")
    pypandoc.convert_text(md, "docx", format="markdown", outputfile=str(docx_path),
                          extra_args=[f"--reference-doc={_reference_docx(cfg, work)}", "--toc",
                                      "-V", "toc-title=فهرست"])
    files.append(docx_path)
    return files


__all__ = ["render_book", "build_html", "build_markdown", "to_fa_digits"]
