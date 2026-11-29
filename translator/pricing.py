"""Read model prices published by an API gateway.

Supports New API / One API style gateways (GET <root>/api/pricing). Real per-token
prices come from `billing_expr` (e.g. tier("base", p * 0.5 + c * 2.5)), in USD per
1M prompt (p) and completion (c) tokens. Without an expression, the legacy ratio
formula is used: input = model_ratio * 2, output = input * completion_ratio."""
from __future__ import annotations

import re

import httpx

TIER = re.compile(r'tier\(\s*"([^"]*)"\s*,\s*([^)]*)\)')


def _coef(expr: str, var: str) -> float | None:
    m = re.search(r"(?<![\w.])" + var + r"\s*\*\s*([0-9.]+)", expr)
    return float(m.group(1)) if m else None


def parse_item(m: dict, group_ratio: dict) -> dict | None:
    groups = m.get("enable_groups") or []
    gr = min([group_ratio.get(g, 1) for g in groups] or [1])
    expr = m.get("billing_expr") or ""
    note = ""
    if expr:
        tiers = TIER.findall(expr)
        if not tiers:
            return None
        name, body = tiers[0]
        pin, pout, pcache = _coef(body, "p"), _coef(body, "c"), _coef(body, "cr")
        if pin is None or pout is None:
            return None
        if len(tiers) > 1:
            note = f"tiered; first tier '{name}' shown"
        source = "provider (billing_expr)"
    elif m.get("quota_type") == 1 or (m.get("model_price") or 0) > 0:
        return {"model": m["model_name"], "input": None, "output": None, "cache_read": None,
                "per_request": float(m.get("model_price") or 0) * gr, "groups": groups,
                "source": "provider (per request)", "note": "billed per request"}
    else:
        pin = float(m.get("model_ratio") or 0) * 2
        pout = pin * float(m.get("completion_ratio") or 1)
        pcache = None
        source = "provider (ratio)"
        note = "ratio-based; may be a default"
    if gr != 1:
        note = (note + "; " if note else "") + f"group ratio x{gr}"
    return {"model": m["model_name"], "input": round(pin * gr, 6), "output": round(pout * gr, 6),
            "cache_read": None if pcache is None else round(pcache * gr, 6), "groups": groups,
            "source": source, "note": note}


def fetch_prices(base_url: str, timeout: float = 30) -> dict[str, dict]:
    """Return {model: price info}. Raises on network errors or unsupported gateways."""
    root = re.sub(r"/v\d+/?$", "", base_url.rstrip("/"))
    r = httpx.get(root + "/api/pricing", timeout=timeout)
    r.raise_for_status()
    d = r.json()
    if not isinstance(d, dict) or not isinstance(d.get("data"), list):
        raise ValueError("this provider does not publish a /api/pricing table")
    gr = d.get("group_ratio") or {}
    out = {}
    for m in d["data"]:
        if isinstance(m, dict) and m.get("model_name"):
            p = parse_item(m, gr)
            if p:
                out[p["model"]] = p
    return out
