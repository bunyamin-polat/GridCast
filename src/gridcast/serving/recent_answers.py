"""Keeps finished answers in memory for a short time."""

import time
from collections.abc import Callable, Hashable


class RecentAnswers:
    """A forecast changes a few times a day, so asking the database every time is wasted work."""

    def __init__(
        self,
        keep_seconds: float,
        max_answers: int = 100,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._keep_seconds = keep_seconds
        self._max_answers = max_answers
        self._clock = clock
        self._answers: dict[Hashable, tuple[float, bytes]] = {}

    def get(self, key: Hashable) -> bytes | None:
        """Return a stored answer, unless it is too old."""
        saved_at, answer = self._answers.get(key, (0.0, None))
        return answer if self._clock() - saved_at < self._keep_seconds else None

    def save(self, key: Hashable, answer: bytes) -> None:
        """Keep an answer for a short time."""
        if len(self._answers) >= self._max_answers:
            self._answers.clear()  # simple, and enough for a handful of days
        self._answers[key] = (self._clock(), answer)
