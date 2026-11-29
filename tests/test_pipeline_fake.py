"""End-to-end pipeline run with a fake LLM that rate-limits, returns broken JSON and
drops ids, plus an interrupted run that must resume without redoing finished work."""
import json
import sys
import threading
from pathlib import Path

import pymupdf as fitz

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from translator import pipeline  # noqa: E402
from translator.providers.base import Provider, Reply, RetryableError  # noqa: E402

FA = "این جمله‌ای فارسی و نسبتاً بلند است که برای آزمودن روند ترجمهٔ کتاب نوشته شده است و معنا دارد. "


class Fake(Provider):
    name = "fake"

    def __init__(self):
        self.calls = 0
        self.lock = threading.Lock()
        self.seen = []

    def ping(self, model):
        return "ok"

    def chat(self, model, system, user, temperature, json_mode=True, extra=None):
        with self.lock:
            self.calls += 1
            n = self.calls
        data = json.loads(user)
        if n == 1:
            raise RetryableError("429", retry_after=0.01)
        if n == 2:
            return Reply("{broken", "stop")
        if "passage" in data:
            return Reply(json.dumps({"terms": [{"en": "mind", "fa": "ذهن"}]}), "stop")
        segs = data["segments"]
        if n == 3 and len(segs) > 1:
            segs = segs[:-1]  # drop an id
        key = "translations" if "fa_draft" not in segs[0] else "revised"
        self.seen.extend(s["id"] for s in segs if key == "translations")
        items = [{"id": s["id"], "fa": FA * max(1, len(s.get("text", s.get("en", ""))) // 90)} for s in segs]
        return Reply(json.dumps({key: items}, ensure_ascii=False), "stop")


def make_pdf(p: Path):
    doc = fitz.open()
    for i in range(4):
        page = doc.new_page()
        page.insert_text((72, 60), "Running Head of the Book", fontsize=8)
        page.insert_text((72, 100), f"Chapter {i + 1}", fontsize=20)
        y = 140
        for k in range(6):
            page.insert_textbox(fitz.Rect(72, y, 520, y + 80),
                                "The mind is not a machine, Wittgenstein says, and the question of meaning "
                                f"remains open in paragraph {k} of this chapter for further discussion.", fontsize=10)
            y += 90
        page.insert_text((300, 800), str(i + 1), fontsize=8)
    doc.save(p)


def test_full_run_and_resume(tmp_path, monkeypatch):
    pdf = tmp_path / "Test_Book.pdf"
    make_pdf(pdf)
    cfg = pipeline.load_config()
    cfg["paths"]["work"] = str(tmp_path / "work")
    cfg["paths"]["output"] = str(tmp_path / "out")
    cfg["job"]["chunk_tokens"] = 120
    fake = Fake()
    monkeypatch.setattr(pipeline, "load_config", lambda: cfg)
    monkeypatch.setattr(pipeline, "get_provider", lambda c, n: fake)
    monkeypatch.setattr("translator.health.run_checks", lambda *a, **k: [])

    job = pipeline.Job("tb", pdf, "glossary")
    job._run()
    assert job.db.get("job")["state"] == "done", job.db.get("job")
    assert any(g["term"] == "mind" for g in job.db.glossary())
    job.db.set("glossary_approved", True)

    # translate, but interrupt after a few chunks
    job2 = pipeline.Job("tb", pdf, "review")
    orig = job2.apply

    def apply_and_maybe_stop(*a, **k):
        orig(*a, **k)
        if job2.db.stage_counts("translate")["done"] >= 3:
            job2.stop.set()
    job2.apply = apply_and_maybe_stop
    job2._run()
    assert job2.db.get("job")["state"] == "paused"
    done_before = job2.db.stage_counts("translate")["done"]
    assert 0 < done_before

    seen_before = len(fake.seen)
    done_tasks = {t["id"] for t in job2.db.tasks("translate", "done")}
    done_segs = {i for t in job2.db.tasks("translate", "done") for i in json.loads(t["seg_ids"])}
    job3 = pipeline.Job("tb", pdf, "review")
    job3._run()
    st = job3.db.get("job")
    assert st["state"] == "done", st
    segs = [s for s in job3.db.segments() if not s["keep_latin"]]
    assert all(s["draft"] and s["final"] for s in segs)
    # finished chunks were not translated again after resume
    redo = set(fake.seen[seen_before:])
    assert not (redo & done_segs)
    assert done_tasks <= {t["id"] for t in job3.db.tasks("translate", "done")}
    # running heads and page numbers removed
    assert not any("Running Head" in s["src"] for s in segs)
