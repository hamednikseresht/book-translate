"""Store extracted blocks as segments and group them into translation chunks."""
from __future__ import annotations

from .db import DB
from .extract import Block, mark_latin_sections


def est_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def store_segments(db: DB, blocks: list[Block]) -> int:
    keep = mark_latin_sections(blocks)
    rows, chapter = [], 0
    for i, (b, k) in enumerate(zip(blocks, keep)):
        if b.kind == "h1":
            chapter += 1
        rows.append((i + 1, i, b.kind, b.page, chapter, b.text, int(k)))
    db.x("DELETE FROM segments")
    db.x("DELETE FROM tasks")
    db.xmany("INSERT INTO segments(id, ord, kind, page, chapter, src, keep_latin) VALUES (?,?,?,?,?,?,?)", rows)
    return len(rows)


def chunk(segs, max_tokens: int) -> list[list[int]]:
    """Group consecutive segments up to max_tokens. Never splits a segment; a chapter
    heading always starts a new chunk so context stays within one chapter."""
    groups, cur, size = [], [], 0
    for s in segs:
        t = est_tokens(s["src"])
        if cur and (size + t > max_tokens or s["kind"] == "h1"):
            groups.append(cur)
            cur, size = [], 0
        cur.append(s["id"])
        size += t
    if cur:
        groups.append(cur)
    return groups


def translatable(db: DB):
    return [s for s in db.segments() if not s["keep_latin"]]
