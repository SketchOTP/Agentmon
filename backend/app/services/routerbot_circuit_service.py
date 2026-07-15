"""Bounded RouterBot health circuit (D-097R)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Literal

CircuitState = Literal[
    "healthy",
    "degraded",
    "unavailable",
    "authentication_failed",
    "rate_limited",
]


@dataclass
class RouterBotCircuit:
    failure_threshold: int = 3
    cooldown_seconds: float = 30.0
    state: CircuitState = "healthy"
    consecutive_failures: int = 0
    opened_at: float | None = None
    last_failure_reason: str = ""
    _history: list[tuple[float, str]] = field(default_factory=list)

    def record_success(self) -> CircuitState:
        self.consecutive_failures = 0
        self.opened_at = None
        self.state = "healthy"
        self.last_failure_reason = ""
        return self.state

    def record_failure(self, reason: str, *, http_status: int | None = None) -> CircuitState:
        now = time.monotonic()
        self._history.append((now, reason))
        self.last_failure_reason = reason
        if http_status == 401:
            self.state = "authentication_failed"
            self.consecutive_failures += 1
            return self.state
        if http_status == 429:
            self.state = "rate_limited"
            self.consecutive_failures += 1
            self.opened_at = now
            return self.state
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.state = "unavailable"
            self.opened_at = now
        else:
            self.state = "degraded"
        return self.state

    def allow_request(self) -> bool:
        if self.state == "healthy":
            return True
        if self.state in {"degraded", "rate_limited"}:
            return True
        if self.state == "unavailable" and self.opened_at is not None:
            if time.monotonic() - self.opened_at >= self.cooldown_seconds:
                self.state = "degraded"
                return True
            return False
        if self.state == "authentication_failed":
            return False
        return self.state != "unavailable"

    def to_public_dict(self) -> dict[str, str | int]:
        return {
            "state": self.state,
            "consecutive_failures": self.consecutive_failures,
            "last_failure_reason": self.last_failure_reason,
        }
