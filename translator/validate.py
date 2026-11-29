"""Checks applied to every model response before it is accepted."""
from __future__ import annotations

import json
import re

PERSIAN = re.compile(r"[؀-ۿﭐ-﷿ﹰ-﻿]")
LATIN = re.compile(r"[A-Za-z]")
FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
REFUSAL = re.compile(r"I can(?:no|')t (?:help|assist|translate)|as an AI|متأسفم.{0,20}نمی‌توانم", re.I)


class ValidationError(Exception):
    pass


def parse_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            try:
                return json.loads(t[a:b + 1])
            except json.JSONDecodeError as e:
                raise ValidationError(f"invalid JSON: {e}") from None
        raise ValidationError("no JSON object in response") from None


def extract_items(data: dict, key: str) -> dict[int, str]:
    items = data.get(key)
    if items is None:  # tolerate a different top-level key
        lists = [v for v in data.values() if isinstance(v, list)]
        items = lists[0] if lists else None
    if not isinstance(items, list):
        raise ValidationError(f"missing '{key}' list")
    out: dict[int, str] = {}
    for it in items:
        if not isinstance(it, dict) or "id" not in it:
            raise ValidationError("item without id")
        try:
            sid = int(it["id"])
        except (TypeError, ValueError):
            raise ValidationError(f"bad id {it.get('id')!r}") from None
        fa = it.get("fa") or it.get("text") or ""
        if sid in out:
            raise ValidationError(f"duplicate id {sid}")
        out[sid] = str(fa).strip()
    return out


URL = re.compile(r"(https?://\S*|www[​.]\S+|\S+@\S+\.\w+|\S+\.(?:com|org|net|edu|uk|de|html?)\S*)", re.I)


def check_segment(src: str, fa: str) -> None:
    # Web addresses and e-mails stay in Latin script: leave them out of the language checks.
    src = URL.sub(" ", src.replace("​", ""))
    fa = URL.sub(" ", fa.replace("​", "")) if fa else fa
    letters_src = len(LATIN.findall(src))
    if not fa:
        if letters_src > 3:
            raise ValidationError("empty translation")
        return
    if REFUSAL.search(fa):
        raise ValidationError("model refused or commented")
    if letters_src < 15:  # formulas, numbers, symbols: no language checks
        return
    fa_letters = len(PERSIAN.findall(fa))
    lat = len(LATIN.findall(fa))
    if fa_letters < 0.55 * (fa_letters + lat):
        raise ValidationError("translation is not mainly Persian")
    if len(src) > 80:
        ratio = len(fa) / len(src)
        if ratio < 0.45:
            raise ValidationError(f"translation too short (ratio {ratio:.2f}), likely omission")
        if ratio > 2.3:
            raise ValidationError(f"translation too long (ratio {ratio:.2f}), likely additions")
    nums = re.findall(r"\d{2,}", src)
    if len(nums) >= 3:  # a few numbers may legitimately be spelled out («خیابان پنجاه‌وسوم»)
        fa_n = fa.translate(FA_DIGITS)
        missing = [n for n in nums if n not in fa_n]
        if len(missing) > len(nums) / 2:
            raise ValidationError(f"numbers lost: {missing[:5]}")


def validate(reply_text: str, finish: str, key: str, segs: list) -> dict[int, str]:
    """segs: rows with id, src. Returns id -> Persian text or raises ValidationError."""
    if finish == "length":
        raise ValidationError("output truncated (max tokens)")
    if finish == "filter":
        raise ValidationError("blocked by provider content filter")
    items = extract_items(parse_json(reply_text), key)
    want = {s["id"] for s in segs}
    got = set(items)
    if want - got:
        raise ValidationError(f"missing ids {sorted(want - got)[:10]}")
    for s in segs:
        try:
            check_segment(s["src"], items[s["id"]])
        except ValidationError as e:
            raise ValidationError(f"segment {s['id']}: {e}") from None
    return {k: v for k, v in items.items() if k in want}
