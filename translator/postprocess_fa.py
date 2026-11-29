"""Deterministic Persian typography fixes applied before typesetting."""
from __future__ import annotations

import re

ZWNJ = "‌"
FA_DIGITS = str.maketrans("0123456789٠١٢٣٤٥٦٧٨٩", "۰۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶۷۸۹")
AR_TO_FA = str.maketrans({"ي": "ی", "ك": "ک", "ى": "ی"})
LATIN_RUN = re.compile(r"[A-Za-z][A-Za-z0-9\-'.]*(?:\s+[A-Za-z0-9][A-Za-z0-9\-'.]*)*")


def _fix_zwnj(t: str) -> str:
    # می / نمی + verb
    t = re.sub(r"(?<![؀-ۿ])(ن?می)[ ](?=[؀-ۿ])", r"\1" + ZWNJ, t)
    # plural and suffixes written with space: ها، های، هایی، تر، ترین، ام، ای، اند (after word)
    t = re.sub(r"([؀-ۿ])[ ](ها|های|هایی|هایم|هایش|هایشان|ترین|تر)(?![؀-ۿ])", r"\1" + ZWNJ + r"\2", t)
    # Kasra-ezafe after ه: «ه ی» -> «هٔ»
    t = re.sub(r"ه[ ‌]ی(?![؀-ۿ])", "هٔ", t)
    t = re.sub(ZWNJ + "{2,}", ZWNJ, t)
    t = re.sub(r"\s+" + ZWNJ + r"|" + ZWNJ + r"\s+", " ", t)
    return t


def _digits_outside_latin(t: str) -> str:
    """Persian digits, except inside Latin runs, formulas (§ or symbols) and citations in Latin."""
    parts, last = [], 0
    for m in LATIN_RUN.finditer(t):
        parts.append(t[last:m.start()].translate(FA_DIGITS))
        parts.append(m.group(0))
        last = m.end()
    parts.append(t[last:].translate(FA_DIGITS))
    return "".join(parts)


def _punct(t: str) -> str:
    t = re.sub(r"(?<=[؀-ۿ\s»)]),(?=\s|$)", "،", t)
    t = re.sub(r"(?<=[؀-ۿ])\s*;", "؛", t)
    t = re.sub(r"(?<=[؀-ۿ])\s*\?", "؟", t)
    t = re.sub(r'"([^"\n]+)"', r"«\1»", t)
    t = re.sub(r"“([^”\n]+)”", r"«\1»", t)
    t = re.sub(r"\s+([،؛؟.:!»)])", r"\1", t)
    t = re.sub(r"([«(])\s+", r"\1", t)
    t = re.sub(r"([،؛؟:])(?=[^\s\d»)\]])", r"\1 ", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t.strip()


def normalize(t: str, persian_digits: bool = True) -> str:
    if not t:
        return t
    t = t.translate(AR_TO_FA)
    t = _fix_zwnj(t)
    t = _punct(t)
    if persian_digits:
        t = _digits_outside_latin(t)
    return t


def to_fa_digits(n) -> str:
    return str(n).translate(FA_DIGITS)
