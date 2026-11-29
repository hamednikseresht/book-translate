"""Translation quality assurance.

1. Glossary consistency check (code, every paragraph, free).
2. LLM judge (an independent model) scores a sample of paragraphs 1-5 on accuracy,
   completeness, terminology and fluency; for weak paragraphs it gives a corrected
   translation and a back-translation showing what the Persian actually says."""
from __future__ import annotations

import json
import random
import re
import time

from .db import DB
from .segment import chunk
from .validate import ValidationError, extract_items, parse_json  # noqa: F401

DIAC = re.compile(r"[ً-ٰٟٔ‌‏‎]")
CRITERIA = ("accuracy", "completeness", "terminology", "fluency", "overall")


def best_fa(s) -> str:
    return s["manual"] or s["final"] or s["draft"] or ""


def _norm(t: str) -> str:
    t = DIAC.sub("", t).replace("ي", "ی").replace("ك", "ک").replace("ـ", "")
    return re.sub(r"\s+", "", t)


def glossary_check(db: DB) -> int:
    """Flag paragraphs where a glossary term occurs in the English but its approved
    Persian rendering does not occur in the translation. Returns number flagged."""
    terms = [(g["term"], g["fa"]) for g in db.glossary() if g["fa"] and len(g["term"]) > 2]
    pats = [(re.compile(r"\b" + re.escape(e) + r"s?\b", re.I), e, fa, _norm(fa)) for e, fa in terms]
    rows, flagged = [], 0
    for s in db.segments():
        fa_text = best_fa(s)
        if s["keep_latin"] or not fa_text:
            continue
        hay = _norm(fa_text)
        issues = []
        for pat, e, fa, nfa in pats:
            if pat.search(s["src"]):
                # accept the full rendering, or its head word (Persian adds suffixes/ezafe)
                head = _norm(fa.split()[0]) if fa.split() else nfa
                if nfa not in hay and (len(head) < 3 or head not in hay):
                    issues.append(f"«{e}» → expected «{fa}»")
        rows.append((s["id"], json.dumps(issues, ensure_ascii=False)))
        flagged += bool(issues)
    db.x("DELETE FROM term_check")
    db.xmany("INSERT INTO term_check VALUES (?,?)", rows)
    return flagged


def make_tasks(db: DB, cfg: dict, chapters=None) -> int:
    """Create judge tasks for a sample of translated chunks not judged yet."""
    q = cfg.get("qa", {})
    rate = float(db.get("qa_sample_rate") or q.get("sample_rate", 0.3))
    segs = [s for s in db.segments() if not s["keep_latin"] and best_fa(s) and s["kind"] != "footnote"
            and (not chapters or s["chapter"] in chapters)]
    # Skip paragraphs already judged (on their current text) or queued for judging.
    covered = {r["seg_id"] for r in db.q("SELECT seg_id FROM qa")}
    for t in db.tasks("qa", ("pending", "submitted")):
        covered.update(json.loads(t["seg_ids"]))
    segs = [s for s in segs if s["id"] not in covered]
    groups = chunk(segs, int(q.get("chunk_tokens", 900)))
    if rate < 1:
        rnd = random.Random(1234)
        k = max(1, round(len(groups) * rate)) if groups else 0
        groups = sorted(rnd.sample(groups, k), key=lambda g: g[0])
    if groups:
        db.add_tasks("qa", groups)
    return len(groups)


def apply_safe_fixes(db: DB, cfg: dict, ids: list[int] | None = None) -> tuple[list[int], list[dict]]:
    """Use the judge's corrected Persian as the manual text, but only when the correction
    passes the same checks as any translation (complete, numbers kept, mainly Persian) and
    is not much shorter than the current text. Returns (applied ids, rejected)."""
    from .validate import ValidationError, check_segment
    rep = report(db, cfg)
    applied, rejected = [], []
    for f in rep["flagged"]:
        if ids is not None and f["id"] not in ids:
            continue
        if not f["fixed"]:
            continue
        try:
            check_segment(f["en"], f["fixed"])
            if len(f["fixed"]) < 0.75 * len(f["fa"]):
                raise ValidationError("correction is much shorter than the current text")
        except ValidationError as e:
            rejected.append({"id": f["id"], "reason": str(e)})
            continue
        db.set_seg(f["id"], "manual", f["fixed"])
        applied.append(f["id"])
    return applied, rejected


def queue_rejudge(db: DB, cfg: dict, ids: list[int]) -> int:
    """Drop old scores for these paragraphs and queue them for the judge again."""
    ids = [int(i) for i in ids]
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    db.x(f"DELETE FROM qa WHERE seg_id IN ({marks})", ids)
    segs = db.segments(ids)
    groups = chunk(segs, int(cfg.get("qa", {}).get("chunk_tokens", 1500)))
    db.add_tasks("qa", groups)
    return len(groups)


def make_confirm_tasks(db: DB, cfg: dict, confirm_model: str) -> int:
    """Queue paragraphs the first (cheap) judge found suspicious for the strong judge.
    Cheap judges are lenient, so anything below `confirm_below` (default 5) is re-checked."""
    flag_below = int(cfg.get("qa", {}).get("confirm_below", 5))
    segs = {s["id"]: s for s in db.segments()}
    ids = [r["seg_id"] for r in db.q("SELECT seg_id, overall, model, judged_text FROM qa WHERE overall < ?",
                                     (flag_below,))
           if r["model"] != confirm_model and r["seg_id"] in segs and best_fa(segs[r["seg_id"]]) == r["judged_text"]]
    queued = set()
    for t in db.tasks("qa2", ("pending", "submitted")):
        queued.update(json.loads(t["seg_ids"]))
    todo = [segs[i] for i in sorted(ids, key=lambda i: segs[i]["ord"]) if i not in queued]
    groups = chunk(todo, int(cfg.get("qa", {}).get("chunk_tokens", 1500)))
    if groups:
        db.add_tasks("qa2", groups)
    return len(groups)


def parse_scores(text: str, finish: str, segs) -> dict[int, dict]:
    if finish == "length":
        raise ValidationError("output truncated")
    data = parse_json(text)
    items = data.get("scores")
    if not isinstance(items, list):
        raise ValidationError("missing 'scores' list")
    out = {}
    for it in items:
        try:
            sid = int(it["id"])
            sc = {c: int(it[c]) for c in CRITERIA}
        except (KeyError, TypeError, ValueError):
            raise ValidationError(f"bad score item {str(it)[:120]}") from None
        if not all(1 <= v <= 5 for v in sc.values()):
            raise ValidationError("score out of range 1-5")
        sc["overall"] = min(sc["overall"], sc["accuracy"], sc["completeness"])
        sc["issues"] = [str(x) for x in (it.get("issues") or [])][:10]
        sc["fixed"] = (it.get("fixed") or "").strip()
        sc["back_translation"] = (it.get("back_translation") or "").strip()
        out[sid] = sc
    missing = {s["id"] for s in segs} - set(out)
    if missing:
        raise ValidationError(f"missing ids {sorted(missing)[:10]}")
    return out


def store_scores(db: DB, scores: dict[int, dict], segs, model: str) -> None:
    by_id = {s["id"]: s for s in segs}
    rows = []
    for sid, sc in scores.items():
        if sid not in by_id:
            continue
        rows.append((sid, sc["accuracy"], sc["completeness"], sc["terminology"], sc["fluency"], sc["overall"],
                     json.dumps(sc["issues"], ensure_ascii=False), sc["fixed"], sc["back_translation"],
                     best_fa(by_id[sid]), model, time.time()))
    db.xmany("INSERT OR REPLACE INTO qa VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)


def report(db: DB, cfg: dict) -> dict:
    flag_below = int(cfg.get("qa", {}).get("flag_below", 4))
    segs = {s["id"]: s for s in db.segments()}
    qa_rows = db.q("SELECT * FROM qa")
    terms = {r["seg_id"]: json.loads(r["issues"]) for r in db.q("SELECT * FROM term_check")}
    translated = [s for s in segs.values() if not s["keep_latin"] and best_fa(s)]

    def avg(rows, c):
        return round(sum(r[c] for r in rows) / len(rows), 2) if rows else None

    chapters: dict = {}
    titles = {s["chapter"]: s["src"][:70] for s in segs.values() if s["kind"] == "h1"}
    for r in qa_rows:
        ch = segs[r["seg_id"]]["chapter"] if r["seg_id"] in segs else None
        chapters.setdefault(ch, []).append(r)
    flagged = []
    for r in sorted(qa_rows, key=lambda r: (r["overall"], r["accuracy"])):
        s = segs.get(r["seg_id"])
        if not s:
            continue
        stale = best_fa(s) != r["judged_text"]
        if r["overall"] < flag_below:
            flagged.append({"id": s["id"], "page": s["page"], "chapter": s["chapter"],
                            "scores": {c: r[c] for c in CRITERIA}, "issues": json.loads(r["issues"] or "[]"),
                            "en": s["src"], "fa": best_fa(s), "fixed": r["fixed"],
                            "back_translation": r["back_translation"], "edited_since": stale,
                            "terms": terms.get(s["id"], [])})
    dist = {i: sum(1 for r in qa_rows if r["overall"] == i) for i in range(1, 6)}
    term_flags = [{"id": sid, "page": segs[sid]["page"], "issues": iss, "en": segs[sid]["src"][:200]}
                  for sid, iss in terms.items() if iss and sid in segs]
    return {
        "translated": len(translated), "judged": len(qa_rows),
        "coverage": round(len(qa_rows) / len(translated), 2) if translated else 0,
        "averages": {c: avg(qa_rows, c) for c in CRITERIA},
        "distribution": dist,
        "print_ready_share": round((dist[5] + dist[4]) / len(qa_rows), 2) if qa_rows else None,
        "chapters": [{"no": ch, "title": titles.get(ch, ""), "judged": len(rs), "overall": avg(rs, "overall"),
                      "accuracy": avg(rs, "accuracy"), "fluency": avg(rs, "fluency")}
                     for ch, rs in sorted(chapters.items(), key=lambda x: (x[0] is None, x[0]))],
        "flagged": flagged,
        "term_flags": term_flags[:300], "term_flag_count": len(term_flags),
        "flag_below": flag_below,
    }
