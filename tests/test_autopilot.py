"""Autopilot runs every stage with a fake model, auto-approves the glossary, runs the
quality check, applies only safe fixes, and calls the renderer."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from translator import pipeline, qa  # noqa: E402
from translator.providers.base import Provider, Reply  # noqa: E402
from tests.test_pipeline_fake import FA, make_pdf  # noqa: E402


class Judge(Provider):
    """Translates with plausible Persian; as judge scores everything 3 and offers one good
    and one bad (too short) correction."""
    name = "fake"

    def ping(self, model):
        return "ok"

    def chat(self, model, system, user, temperature, json_mode=True, extra=None):
        d = json.loads(user)
        if "passage" in d:
            return Reply(json.dumps({"terms": [{"en": "mind", "fa": "ذهن"}]}), "stop")
        segs = d["segments"]
        if "fa" in segs[0] and "en" in segs[0]:  # quality judge
            out = []
            for i, s in enumerate(segs):
                fixed = s["fa"] + " اصلاح‌شده" if i % 2 == 0 else "کوتاه"
                out.append({"id": s["id"], "accuracy": 3, "completeness": 3, "terminology": 4, "fluency": 4,
                            "overall": 3, "issues": ["x"], "fixed": fixed, "back_translation": "b"})
            return Reply(json.dumps({"scores": out}, ensure_ascii=False), "stop")
        key = "revised" if "fa_draft" in segs[0] else "translations"
        items = [{"id": s["id"], "fa": FA * max(1, len(s.get("text", s.get("en", ""))) // 90)} for s in segs]
        return Reply(json.dumps({key: items}, ensure_ascii=False), "stop")


def test_autopilot(tmp_path, monkeypatch):
    pdf = tmp_path / "Auto_Book.pdf"
    make_pdf(pdf)
    cfg = pipeline.load_config()
    cfg["paths"]["work"] = str(tmp_path / "work")
    cfg["paths"]["output"] = str(tmp_path / "out")
    cfg["job"]["chunk_tokens"] = 150
    cfg["qa"]["sample_rate"] = 1.0
    judge = Judge()
    rendered = []
    monkeypatch.setattr(pipeline, "load_config", lambda: cfg)
    monkeypatch.setattr(pipeline, "get_provider", lambda c, n: judge)
    monkeypatch.setattr("translator.health.run_checks", lambda *a, **k: [])
    monkeypatch.setattr("translator.render.build.render_book", lambda *a, **k: rendered.append(1) or [])

    job = pipeline.Job("ab", pdf, "auto")
    job._run()
    st = job.db.get("job")
    assert st["state"] == "done", st
    assert job.db.get("glossary_approved")
    assert rendered, "renderer was not called"
    judged = job.db.q("SELECT COUNT(*) FROM qa")[0][0]
    assert judged > 0
    manual = [s for s in job.db.segments() if s["manual"]]
    # only the good corrections were applied; the too-short ones were refused
    assert manual and all(s["manual"].endswith("اصلاح‌شده") for s in manual)

    # re-judge queues exactly the requested paragraphs
    ids = [s["id"] for s in manual][:2]
    n = qa.queue_rejudge(job.db, cfg, ids)
    assert n >= 1
    assert not job.db.q(f"SELECT 1 FROM qa WHERE seg_id IN ({','.join('?' * len(ids))})", ids)
