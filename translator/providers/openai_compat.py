"""OpenAI-compatible chat API: OpenAI, DeepSeek, Ollama, any custom endpoint.
Also implements the OpenAI Batch API (used when the provider supports it)."""
from __future__ import annotations

import io
import json

import httpx
import openai

from .base import FatalError, Provider, Reply, Request, RetryableError

FINISH = {"stop": "stop", "length": "length", "content_filter": "filter"}


def _wrap(e: Exception) -> Exception:
    if isinstance(e, openai.RateLimitError):
        ra = None
        try:
            ra = float(e.response.headers.get("retry-after", "")) or None
        except Exception:
            pass
        return RetryableError(f"rate limited: {e}", ra)
    if isinstance(e, (openai.APITimeoutError, openai.APIConnectionError, openai.InternalServerError)):
        return RetryableError(f"{type(e).__name__}: {e}")
    if isinstance(e, openai.APIStatusError):
        if e.status_code in (408, 409, 425, 429) or e.status_code >= 500:
            return RetryableError(f"HTTP {e.status_code}: {e}")
        return FatalError(f"HTTP {e.status_code}: {e.message}")
    return RetryableError(f"{type(e).__name__}: {e}")


def _wrong_api(msg: str) -> bool:
    """Error text suggesting the model only works on the other endpoint."""
    m = msg.lower()
    return any(k in m for k in ("responses api", "/v1/responses", "not supported in v1/chat", "chat/completions",
                                "only supported", "not a chat model", "use the responses", "unsupported endpoint",
                                "http 404", "http 405"))


class OpenAICompat(Provider):
    def __init__(self, name: str, base_url: str, api_key: str, timeout: float, batch: bool, local: bool = False,
                 api_mode: str = "auto"):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.local = local
        self.supports_batch = batch
        self.client = openai.OpenAI(base_url=self.base_url, api_key=api_key or "none",
                                    timeout=timeout, max_retries=0)
        self._json_ok = True
        self.api_mode = api_mode          # auto | chat | responses
        self._mode: dict[str, str] = {}   # per-model API learned in auto mode
        self._no_temp: set[str] = set()

    def _body(self, model, system, user, temperature, json_mode):
        body = {"model": model, "temperature": temperature,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode and self._json_ok:
            body["response_format"] = {"type": "json_object"}
        if self.local:
            body["extra_body"] = {"options": {"num_ctx": 16384}}
        return body

    def chat(self, model, system, user, temperature, json_mode=True, extra: dict | None = None) -> Reply:
        """Dispatch to Chat Completions or the Responses API.
        api_mode 'auto': use chat; if a model rejects chat, switch that model to responses."""
        mode = self._mode.get(model) or (self.api_mode if self.api_mode != "auto" else "chat")
        try:
            if mode == "responses":
                return self._responses(model, system, user, temperature, json_mode, extra)
            return self._chat(model, system, user, temperature, json_mode, extra)
        except FatalError as e:
            if self.api_mode == "auto" and model not in self._mode and _wrong_api(str(e)):
                self._mode[model] = "responses" if mode == "chat" else "chat"
                return self.chat(model, system, user, temperature, json_mode, extra)
            raise

    def _retry_bad_request(self, e, model, args) -> Reply | None:
        """Drop unsupported optional parameters (JSON mode, temperature) and retry once."""
        msg = str(e).lower()
        if ("response_format" in msg or "text.format" in msg or "json" in msg) and self._json_ok:
            self._json_ok = False  # prompt still asks for JSON
            return self.chat(*args)
        if "temperature" in msg and model not in self._no_temp:
            self._no_temp.add(model)  # reasoning models accept only the default
            return self.chat(*args)
        return None

    def _chat(self, model, system, user, temperature, json_mode, extra=None) -> Reply:
        body = self._body(model, system, user, temperature, json_mode)
        if extra:
            body["extra_body"] = {**body.get("extra_body", {}), **extra}
        if model in self._no_temp:
            body.pop("temperature", None)
        try:
            r = self.client.chat.completions.create(**body)
        except openai.BadRequestError as e:
            again = self._retry_bad_request(e, model, (model, system, user, temperature, json_mode, extra))
            if again is not None:
                return again
            raise _wrap(e)
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)
        c = r.choices[0]
        u = r.usage
        return Reply(c.message.content or "", FINISH.get(c.finish_reason, "other"),
                     getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0)

    def _responses(self, model, system, user, temperature, json_mode, extra=None) -> Reply:
        body = {"model": model, "instructions": system, "input": user}
        if extra:
            body["extra_body"] = dict(extra)
        if model not in self._no_temp:
            body["temperature"] = temperature
        if json_mode and self._json_ok:
            body["text"] = {"format": {"type": "json_object"}}
        try:
            r = self.client.responses.create(**body)
        except openai.BadRequestError as e:
            again = self._retry_bad_request(e, model, (model, system, user, temperature, json_mode, extra))
            if again is not None:
                return again
            raise _wrap(e)
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)
        finish = "stop"
        if getattr(r, "status", "completed") == "incomplete":
            reason = getattr(getattr(r, "incomplete_details", None), "reason", "")
            finish = "length" if reason == "max_output_tokens" else ("filter" if reason == "content_filter" else "other")
        u = getattr(r, "usage", None)
        return Reply(r.output_text or "", finish,
                     getattr(u, "input_tokens", 0) or 0, getattr(u, "output_tokens", 0) or 0)

    def list_models(self) -> list[str]:
        try:
            return sorted(m.id for m in self.client.models.list())
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)

    def ping(self, model: str) -> str:
        if self.local:
            root = self.base_url.removesuffix("/v1")
            try:
                tags = httpx.get(root + "/api/tags", timeout=5).json()
            except Exception as e:
                raise FatalError(f"Ollama server not reachable at {root} ({e}). Start Ollama.")
            names = [m["name"] for m in tags.get("models", [])]
            if model not in names and f"{model}:latest" not in names:
                raise FatalError(f"model '{model}' not pulled. Run: ollama pull {model}. Installed: {', '.join(names) or 'none'}")
        r = self.chat(model, "Reply with the single word OK.", "OK?", 0, json_mode=False)
        return f"replied '{r.text.strip()[:20]}'"

    # -- OpenAI Batch API ---------------------------------------------------------
    def batch_submit(self, model, reqs: list[Request], temperature) -> str:
        buf = io.BytesIO()
        for q in reqs:
            body = self._body(model, q.system, q.user, temperature, True)
            line = {"custom_id": q.custom_id, "method": "POST", "url": "/v1/chat/completions", "body": body}
            buf.write((json.dumps(line, ensure_ascii=False) + "\n").encode("utf-8"))
        buf.seek(0)
        try:
            f = self.client.files.create(file=("batch.jsonl", buf), purpose="batch")
            b = self.client.batches.create(input_file_id=f.id, endpoint="/v1/chat/completions",
                                           completion_window="24h")
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)
        return b.id

    def batch_status(self, batch_id) -> str:
        try:
            b = self.client.batches.retrieve(batch_id)
        except Exception as e:  # noqa: BLE001
            raise _wrap(e)
        if b.status in ("completed", "expired", "cancelled"):
            return "done"     # expired/cancelled still return partial output; missing ids are retried
        if b.status == "failed":
            return "failed"
        return "running"

    def batch_results(self, batch_id, custom_ids) -> dict:
        b = self.client.batches.retrieve(batch_id)
        out: dict = {}
        for fid in (b.output_file_id, b.error_file_id):
            if not fid:
                continue
            for line in self.client.files.content(fid).text.splitlines():
                if not line.strip():
                    continue
                d = json.loads(line)
                cid = d["custom_id"]
                resp = d.get("response") or {}
                if resp.get("status_code") == 200:
                    body = resp["body"]
                    c = body["choices"][0]
                    u = body.get("usage", {})
                    out[cid] = Reply(c["message"].get("content") or "", FINISH.get(c.get("finish_reason"), "other"),
                                     u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                else:
                    out[cid] = RetryableError(str(d.get("error") or resp.get("body"))[:300])
        for cid in custom_ids:
            out.setdefault(cid, RetryableError(f"no result in batch (status {b.status})"))
        return out
