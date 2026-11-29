from __future__ import annotations

from dataclasses import dataclass


class RetryableError(Exception):
    """Rate limit, timeout, 5xx, connection error: try again later."""

    def __init__(self, msg: str, retry_after: float | None = None):
        super().__init__(msg)
        self.retry_after = retry_after


class FatalError(Exception):
    """Bad key, unknown model, invalid request: retrying will not help."""


@dataclass
class Reply:
    text: str
    finish: str = "stop"          # stop | length | filter | other
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass
class Request:
    custom_id: str
    system: str
    user: str


class Provider:
    name: str = ""
    supports_batch: bool = False

    def chat(self, model: str, system: str, user: str, temperature: float, json_mode: bool = True,
             extra: dict | None = None) -> Reply:
        raise NotImplementedError

    def ping(self, model: str) -> str:
        """Raise on failure; return a short OK note."""
        raise NotImplementedError

    def list_models(self) -> list[str]:
        return []

    # Batch API (optional) -----------------------------------------------------
    def batch_submit(self, model: str, reqs: list[Request], temperature: float) -> str:
        raise NotImplementedError

    def batch_status(self, batch_id: str) -> str:
        """running | done | failed"""
        raise NotImplementedError

    def batch_results(self, batch_id: str, custom_ids: list[str]) -> dict[str, Reply | Exception]:
        raise NotImplementedError
