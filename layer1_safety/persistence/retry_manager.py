"""Bounded persistence retry behaviour (§11.4).

``MAX_PERSISTENCE_ATTEMPTS = 5`` within a 60-second window with bounded
backoff. Retries never continue forever; exhaustion raises
:class:`PersistenceExhaustedError` so the engine can set ``MONITORING_FAILED``.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Any, Callable, Iterable

MAX_PERSISTENCE_ATTEMPTS = 5
MAX_PERSISTENCE_RETRY_WINDOW_SECONDS = 60


class PersistenceExhaustedError(RuntimeError):
    """All bounded retries failed; monitoring must not claim success."""

    def __init__(self, attempts: int, last_error: Exception) -> None:
        self.attempts = attempts
        self.last_error = last_error
        super().__init__(
            f"persistence failed after {attempts} bounded attempts: {last_error}"
        )


class RetryManager:
    def __init__(
        self,
        *,
        max_attempts: int = MAX_PERSISTENCE_ATTEMPTS,
        window_seconds: float = MAX_PERSISTENCE_RETRY_WINDOW_SECONDS,
        base_delay: float = 0.02,
        max_delay: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_attempts = max(1, int(max_attempts))
        self.window_seconds = float(window_seconds)
        self.base_delay = float(base_delay)
        self.max_delay = float(max_delay)
        self._sleep = sleep
        self._clock = clock

    def execute(
        self,
        operation: Callable[[], Any],
        *,
        retry_on: Iterable[type[BaseException]] = (sqlite3.Error,),
        on_attempt: Callable[[int, BaseException | None], None] | None = None,
    ) -> Any:
        """Run ``operation`` with bounded backoff; raise on exhaustion."""

        started = self._clock()
        attempts = 0
        last_error: BaseException | None = None
        while True:
            attempts += 1
            try:
                result = operation()
                if on_attempt is not None and attempts > 1:
                    on_attempt(attempts, None)
                return result
            except tuple(retry_on) as exc:  # type: ignore[arg-type]
                last_error = exc
                if on_attempt is not None:
                    on_attempt(attempts, exc)
                elapsed = self._clock() - started
                if attempts >= self.max_attempts or elapsed >= self.window_seconds:
                    raise PersistenceExhaustedError(attempts, exc) from exc
                delay = min(self.max_delay, self.base_delay * (2 ** (attempts - 1)))
                self._sleep(delay)
