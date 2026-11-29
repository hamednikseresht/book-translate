"""Google Gemini via google-genai: sync calls and Batch Mode (inline requests)."""
from __future__ import annotations

from .base import FatalError, Provider, Reply, Request, RetryableError


def _wrap(e: Exception) -> Exception:
    code = getattr(e, "code", None) or getattr(e, "status_code", None)
    msg = f"{type(e).__name__}: {e}"
    if code in (400, 401, 403, 404):
        return FatalError(msg)
    return RetryableError(msg)


def _finish(cand) -> str:
    fr = getattr(getattr(cand, "finish_reason", None), "name", "STOP")
    return {"STOP": "stop", "MAX_TOKENS": "length", "SAFETY": "filter", "RECITATION": "filter"}.get(fr, "other")


class Gemini(Provider):
    name = "gemini"

    def __init__(self, api_key: str, timeout: float, batch: bool):
        from google import genai
        from google.genai import types
        self.types = types
        self.supports_batch = batch
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout * 1000)))

    def _config(self, system, temperature, json_mode=True) -> dict:
        c = {"system_instruction": system, "temperature": temperature}
        if json_mode:
            c["response_mime_type"] = "application/json"
        return c

    def chat(self, model, system, user, temperature, json_mode=True, extra: dict | None = None) -> Reply:
        try:
            r = self.client.models.generate_content(model=model, contents=user,
                                                    config=self._config(system, temperature, json_mode))
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)
        cand = (r.candidates or [None])[0]
        u = r.usage_metadata
        return Reply(r.text or "", _finish(cand) if cand else "filter",
                     getattr(u, "prompt_token_count", 0) or 0, getattr(u, "candidates_token_count", 0) or 0)

    def list_models(self) -> list[str]:
        try:
            return sorted(m.name.removeprefix("models/") for m in self.client.models.list())
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)

    def ping(self, model) -> str:
        try:
            self.client.models.get(model=model)
        except Exception as e:  # noqa: BLE001
            raise FatalError(f"model check failed: {e}")
        r = self.chat(model, "Reply with the single word OK.", "OK?", 0, json_mode=False)
        return f"replied '{r.text.strip()[:20]}'"

    def batch_submit(self, model, reqs: list[Request], temperature) -> str:
        src = [{"contents": [{"role": "user", "parts": [{"text": q.user}]}],
                "config": self._config(q.system, temperature)} for q in reqs]
        try:
            job = self.client.batches.create(model=model, src=src, config={"display_name": "book-translation"})
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)
        return job.name

    def batch_status(self, batch_id) -> str:
        try:
            st = self.client.batches.get(name=batch_id).state.name
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)
        if st == "JOB_STATE_SUCCEEDED":
            return "done"
        if st in ("JOB_STATE_FAILED", "JOB_STATE_CANCELLED", "JOB_STATE_EXPIRED"):
            return "failed"
        return "running"

    def batch_results(self, batch_id, custom_ids) -> dict:
        job = self.client.batches.get(name=batch_id)
        responses = (job.dest.inlined_responses if job.dest else None) or []
        out: dict = {}
        for cid, item in zip(custom_ids, responses):  # inline responses keep request order
            if getattr(item, "error", None):
                out[cid] = RetryableError(str(item.error)[:300])
                continue
            r = item.response
            try:
                cand = (r.candidates or [None])[0]
                u = r.usage_metadata
                out[cid] = Reply(r.text or "", _finish(cand) if cand else "filter",
                                 getattr(u, "prompt_token_count", 0) or 0, getattr(u, "candidates_token_count", 0) or 0)
            except Exception as e:  # noqa: BLE001
                out[cid] = RetryableError(f"bad batch item: {e}")
        for cid in custom_ids:
            out.setdefault(cid, RetryableError("no result in batch"))
        return out
