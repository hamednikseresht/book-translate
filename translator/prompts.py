"""Prompts for the three LLM stages. Instructions are in English (models follow them
most reliably); all output is Persian."""
from __future__ import annotations

import json

STYLE = """You are a senior literary and academic translator who has translated major works of
philosophy, logic and philosophy of mind from English into Persian for leading Iranian
publishers (in the tradition of نشر نی، هرمس، مرکز، سمت). You write the formal, polished
Persian of a printed scholarly book.

Rules:
1. Fidelity: translate everything — every sentence, qualification, example and footnote.
   Never summarise, omit, add commentary or explain. Preserve the author's argument
   structure, hedges, emphasis and tone.
2. Persian quality: write natural, fluent written Persian (نثر معیار و فاخر کتابِ علمی), not a
   word-for-word calque. Restructure sentences into proper Persian syntax (verb at the end,
   avoid chains of «که», avoid passive constructions copied from English, avoid «توسط» for
   agents, avoid unnecessary «می‌باشد»). Prefer established Persian philosophical vocabulary
   over transliteration; use Arabic-origin technical terms where they are the accepted
   standard (e.g. «معرفت‌شناسی», «حیث التفاتی», «پیشینی»).
3. Terminology: use the glossary renderings exactly and consistently. If a term is not in
   the glossary, choose the standard rendering used in Persian translations of
   Wittgenstein, Frege, Russell, Searle, Dennett, etc.
4. Orthography: standard Persian orthography (Academy of Persian Language and Literature):
   half-space (U+200C) in «می‌شود»، «نمی‌توان»، «آن‌ها»، «کتاب‌ها»، «پیش‌فرض»; Persian «ی» and «ک»;
   Persian punctuation «،» «؛» «؟»; quotation marks « ».
5. Keep unchanged: logical and mathematical notation, formulas, symbols, variables,
   numbered propositions (e.g. §43, PI 202, 6.54), citation keys like (Turing 1950, p. 442).
   Write the Persian transliteration of personal names (ویتگنشتاین، تورینگ، فرگه) without
   adding the Latin form.
6. Titles of books and papers: translate the title into Persian.
7. Output only the requested JSON. No markdown fences, no remarks."""


def translate_user(glossary: list[tuple[str, str]], context_src: list[str], context_fa: list[str],
                   segs: list[dict]) -> str:
    payload = {
        "task": "Translate each segment into Persian. Headings: concise Persian headings. "
                "'footnote' segments are the book's footnotes. 'quote' segments are block quotations.",
        "glossary": [{"en": e, "fa": f} for e, f in glossary],
        "previous_context_english": context_src,
        "previous_context_persian": context_fa,
        "segments": [{"id": s["id"], "kind": s["kind"], "text": s["src"]} for s in segs],
        "output_format": {"translations": [{"id": "<same id>", "fa": "<Persian translation>"}]},
        "requirement": "Return exactly one translation per segment id, same ids, same order.",
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


REVIEW_SYSTEM = STYLE + """

You are now acting as the publisher's senior Persian copy editor (ویراستار ارشد) reviewing a
draft translation against the English source before print."""


def review_user(glossary: list[tuple[str, str]], segs: list[dict]) -> str:
    payload = {
        "task": "For each segment compare the Persian draft with the English source. Correct: "
                "omissions and additions, mistranslations, misread logic or negation, "
                "inconsistent or non-glossary terminology, calques and unnatural syntax, "
                "register lapses, orthography, half-spaces and punctuation. Keep the draft's "
                "wording where it is already correct and elegant. Return the full corrected "
                "Persian text for every segment.",
        "glossary": [{"en": e, "fa": f} for e, f in glossary],
        "segments": [{"id": s["id"], "kind": s["kind"], "en": s["src"], "fa_draft": s["draft"]} for s in segs],
        "output_format": {"revised": [{"id": "<same id>", "fa": "<final Persian text>"}]},
        "requirement": "Return exactly one item per segment id, same ids, same order.",
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


QA_SYSTEM = """You are an independent senior reviewer for a Persian publisher, bilingual in English
and Persian, expert in philosophy, logic and cognitive science. You assess translations
you did not make. Be strict and specific; do not praise. Judge only what is on the page.
Reply with a single JSON object only."""


def qa_user(glossary: list[tuple[str, str]], segs: list[dict]) -> str:
    payload = {
        "task": "Score each Persian translation against its English source, 1-5 per criterion: "
                "accuracy (meaning, logic, negation, modality, who-does-what), completeness "
                "(nothing omitted or added), terminology (glossary and standard Persian "
                "philosophical terms used consistently), fluency (natural, formal written Persian, "
                "correct orthography). 5 = publishable as is; 4 = minor polish; 3 = noticeable "
                "problem a reader would stumble on; 2 = meaning error; 1 = wrong or missing. "
                "overall = your judgement of print readiness, never above the lowest of accuracy "
                "and completeness. List at most 3 concrete issues, each under 25 words (quote the "
                "Persian words); none if the score is 5. If overall <= 3, "
                "also give 'fixed' (a corrected full Persian translation) and 'back_translation' "
                "(a literal English rendering of the CURRENT Persian, to show the drift). "
                "Otherwise leave those two empty.",
        "glossary": [{"en": e, "fa": f} for e, f in glossary],
        "segments": [{"id": s["id"], "kind": s["kind"], "en": s["src"], "fa": s["fa"]} for s in segs],
        "output_format": {"scores": [{"id": "<same id>", "accuracy": 5, "completeness": 5, "terminology": 5,
                                      "fluency": 5, "overall": 5, "issues": ["..."], "fixed": "",
                                      "back_translation": ""}]},
        "requirement": "Return exactly one item per segment id.",
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


GLOSSARY_SYSTEM = STYLE + """

You are now preparing the terminology sheet (واژه‌نامه) for this translation."""


def glossary_user(text: str, known: list[str]) -> str:
    payload = {
        "task": "From the English passage, list the technical terms of philosophy, logic, "
                "mathematics, linguistics, cognitive science and computing, plus key "
                "recurring concepts, that need a fixed Persian rendering. Give the standard "
                "Persian equivalent used in Persian scholarly translations. Do not list "
                "everyday words or personal names. At most 40 terms.",
        "already_in_glossary": known[:300],
        "passage": text,
        "output_format": {"terms": [{"en": "<term, lowercase unless proper>", "fa": "<Persian>",
                                     "note": "<optional short note, e.g. alternative rendering>"}]},
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
