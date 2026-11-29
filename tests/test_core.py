import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from translator.db import DB  # noqa: E402
from translator.extract import Block, _merge_across_pages, join_lines, mark_latin_sections  # noqa: E402
from translator.postprocess_fa import normalize  # noqa: E402
from translator.segment import chunk  # noqa: E402
from translator.validate import ValidationError, validate  # noqa: E402


def test_hyphen_rejoin():
    assert join_lines(["the philo-", "sophical problem"]) == "the philosophical problem"
    assert join_lines(["self-", "Knowledge"]) == "self- Knowledge"


def test_cross_page_merge():
    blocks = [Block("p", "This sentence continues", 1, x0=72), Block("footnote", "1 A note.", 1),
              Block("p", "on the next page.", 2, x0=72), Block("p", "New paragraph.", 2, x0=90)]
    out = _merge_across_pages(blocks, 72)
    assert out[0].text == "This sentence continues on the next page."
    assert [b.kind for b in out] == ["p", "footnote", "p"]


def test_latin_sections():
    blocks = [Block("h1", "Chapter 1", 1), Block("p", "x", 1), Block("h1", "References", 9), Block("p", "Turing, A.", 9)]
    assert mark_latin_sections(blocks) == [False, False, False, True]


def test_chunk_never_splits_and_breaks_at_chapter():
    segs = [{"id": i, "src": "w" * 400, "kind": "p"} for i in range(1, 11)]
    segs[5]["kind"] = "h1"
    groups = chunk(segs, 300)
    assert sum(groups, []) == list(range(1, 11))
    assert any(g[0] == 6 for g in groups)


SRC = [{"id": 1, "src": "Wittgenstein argued that meaning is use, and this changed the philosophy of language in 1953."}]


def test_validate_ok():
    fa = "ویتگنشتاین استدلال کرد که معنا همان کاربرد است و این دیدگاه فلسفهٔ زبان را در ۱۹۵۳ دگرگون کرد."
    r = validate(json.dumps({"translations": [{"id": 1, "fa": fa}]}), "stop", "translations", SRC)
    assert r[1] == fa


@pytest.mark.parametrize("payload,finish", [
    ('{"translations": []}', "stop"),                                       # missing id
    ('not json', "stop"),
    ('{"translations": [{"id": 1, "fa": "Meaning is use and so on and so forth."}]}', "stop"),  # not Persian
    ('{"translations": [{"id": 1, "fa": "معنا"}]}', "stop"),                 # too short
    ('{"translations": [{"id": 1, "fa": "x"}]}', "length"),                  # truncated
])
def test_validate_rejects(payload, finish):
    with pytest.raises(ValidationError):
        validate(payload, finish, "translations", SRC)


def test_persian_normalize():
    t = normalize('آن ها می شوند "خوب" , در سال 1950 ; Turing 1950')
    assert "آن‌ها" in t and "می‌شوند" in t
    assert "«خوب»" in t and "۱۹۵۰" in t and "Turing 1950" in t
    assert "ي" not in normalize("علي")


def test_db_resume_state(tmp_path):
    db = DB(tmp_path / "s.db")
    db.add_tasks("translate", [[1, 2], [3]])
    t = db.tasks("translate")
    db.task_update(t[0]["id"], status="done")
    db2 = DB(tmp_path / "s.db")  # reopen like after a crash
    assert [x["status"] for x in db2.tasks("translate")] == ["done", "pending"]
    db2.glossary_upsert("meaning", "معنا", approved=1)
    db2.glossary_upsert("meaning", "مفهوم")  # model suggestion must not overwrite approved
    assert db2.glossary()[0]["fa"] == "معنا"
