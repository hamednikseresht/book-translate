from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


USER_PROVIDERS = ROOT / "providers.local.yaml"  # providers added/edited in the web UI


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if USER_PROVIDERS.exists():
        with open(USER_PROVIDERS, encoding="utf-8") as f:
            user = yaml.safe_load(f) or {}
        for name, p in (user.get("providers") or {}).items():
            base = cfg["providers"].get(name)
            cfg["providers"][name] = {**(base or {}), **p, "user": base is None}
        cfg["prices"].update(user.get("prices") or {})
    return cfg


def _read_user() -> dict:
    if USER_PROVIDERS.exists():
        with open(USER_PROVIDERS, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


def _write_user(data: dict) -> None:
    with open(USER_PROVIDERS, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def save_provider(name: str, p: dict, key: str | None) -> None:
    """Add or update a provider. The key goes to .env, never to YAML."""
    from dotenv import set_key
    data = _read_user()
    provs = data.setdefault("providers", {})
    entry = provs.get(name, {})
    entry.update({k: v for k, v in p.items() if k in ("kind", "base_url", "batch_supported", "local", "api_mode")})
    if not entry.get("key_env"):
        existing = load_config()["providers"].get(name, {}).get("key_env")
        entry["key_env"] = existing or f"{name.upper()}_API_KEY"
    provs[name] = entry
    _write_user(data)
    if key:
        env = load_config()["providers"][name].get("key_env") or f"{name.upper()}_API_KEY"
        envfile = ROOT / ".env"
        envfile.touch(exist_ok=True)
        set_key(str(envfile), env, key, quote_mode="never")
        os.environ[env] = key


def delete_provider(name: str) -> None:
    data = _read_user()
    (data.get("providers") or {}).pop(name, None)
    _write_user(data)


def save_price(model: str, pin: float, pout: float, meta: dict | None = None) -> None:
    data = _read_user()
    data.setdefault("prices", {})[model] = [pin, pout]
    data.setdefault("price_meta", {})[model] = meta or {"source": "manual"}
    _write_user(data)


def save_prices_bulk(prices: dict[str, tuple[float, float]], meta: dict[str, dict]) -> None:
    data = _read_user()
    data.setdefault("prices", {}).update({k: [v[0], v[1]] for k, v in prices.items()})
    data.setdefault("price_meta", {}).update(meta)
    _write_user(data)


def price_meta() -> dict:
    return _read_user().get("price_meta") or {}


def path(cfg: dict, key: str) -> Path:
    p = ROOT / cfg["paths"][key]
    p.mkdir(parents=True, exist_ok=True)
    return p


def book_work_dir(cfg: dict, book_id: str) -> Path:
    d = path(cfg, "work") / book_id
    (d / "logs").mkdir(parents=True, exist_ok=True)
    return d


def book_output_dir(cfg: dict, book_id: str) -> Path:
    d = path(cfg, "output") / book_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def api_key(cfg: dict, provider: str) -> str:
    env = cfg["providers"][provider].get("key_env") or ""
    return os.environ.get(env, "") if env else "ollama"


def stage_candidates(cfg: dict, s: dict) -> list[tuple[str, str]]:
    """Primary (provider, model) then fallbacks. A fallback is "model" (same provider)
    or "provider:model" when the prefix is a configured provider."""
    out = [(s["provider"], s.get("model") or "")]
    for fb in s.get("fallbacks") or []:
        fb = str(fb).strip()
        if not fb:
            continue
        head, sep, tail = fb.partition(":")
        out.append((head, tail) if sep and head in cfg["providers"] else (s["provider"], fb))
    return [c for i, c in enumerate(out) if c[1] and c not in out[:i]]


def stage_settings(cfg: dict, book_settings: dict | None, stage: str) -> dict:
    """Per-book override (stored in DB) merged over config.yaml defaults."""
    s = copy.deepcopy(cfg["stages"][stage])
    if book_settings and stage in book_settings:
        s.update({k: v for k, v in book_settings[stage].items() if v not in (None, "")})
    if not cfg["providers"][s["provider"]].get("batch_supported"):
        s["batch"] = False
    return s
