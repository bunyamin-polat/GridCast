"""Keeps the model in use in memory and notices when another one is promoted."""

import logging
import threading
import time
from collections.abc import Callable

from gridcast.adapters.registry import RegisteredModel

logger = logging.getLogger(__name__)


class NoModelError(Exception):
    """No model could be loaded so far."""


class CurrentModel:
    """Looks for a newer model from time to time, so a rollback needs no restart.

    One request does the loading. The others never wait for it, because all requests share the
    same threads: enough waiting ones would also stop the requests that need no model.
    """

    def __init__(
        self,
        load: Callable[[], RegisteredModel],
        refresh_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._load = load
        self._refresh_seconds = refresh_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._model: RegisteredModel | None = None
        self._checked_at: float | None = None

    def get(self, wait: bool = False) -> RegisteredModel:
        """Return the model in use. Raises NoModelError when there is none.

        With `wait`, it also waits for a load that is already running. Only use this when the
        program starts.
        """
        if self._lock.acquire(blocking=wait):
            try:
                self._refresh_if_old()
            finally:
                self._lock.release()
        if self._model is None:
            raise NoModelError("no model is available")
        return self._model

    @property
    def loaded(self) -> RegisteredModel | None:
        """The model in memory. This never loads one, so it never takes long."""
        return self._model

    def _refresh_if_old(self) -> None:
        """A failed load also counts, so it is not repeated for every request."""
        now = self._clock()
        if self._checked_at is not None and now - self._checked_at <= self._refresh_seconds:
            return
        try:
            model = self._load()
            if self._model is None or model.version != self._model.version:
                logger.info("using model version %s", model.version)
            self._model = model
        except Exception:  # an old model is better than none
            logger.exception("could not load the model in use")
        self._checked_at = self._clock()
