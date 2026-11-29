from __future__ import annotations

from ..config import api_key
from .base import FatalError, Provider, Reply, Request, RetryableError  # noqa: F401

_cache: dict[str, Provider] = {}

_UNAVAILABLE = ("suspended", "no available channel", "model_not_found", "model not found", "does not exist",
                "temporarily unavailable", "unsupported model", "invalid model", "http 503", "error code: 503",
                "http 404", "error code: 404", "api key missing")


def is_unavailable(msg: str) -> bool:
    """The model (not the request) cannot be used right now: try a fallback model."""
    m = msg.lower()
    return any(k in m for k in _UNAVAILABLE)


def get_provider(cfg: dict, name: str) -> Provider:
    if name in _cache:
        return _cache[name]
    p = cfg["providers"][name]
    timeout = cfg["job"]["request_timeout"]
    key = api_key(cfg, name)
    if p.get("key_env") and not key and not p.get("local"):
        raise FatalError(f"API key missing: set {p['key_env']} in .env")
    if p["kind"] == "gemini":
        from .gemini import Gemini
        prov = Gemini(key, timeout, p.get("batch_supported", False))
    else:
        from .openai_compat import OpenAICompat
        prov = OpenAICompat(name, p["base_url"], key, timeout, p.get("batch_supported", False), p.get("local", False),
                            p.get("api_mode", "auto"))
    _cache[name] = prov
    return prov


def reset_cache() -> None:
    _cache.clear()
