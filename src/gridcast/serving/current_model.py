"""Keeps the model in use in memory and notices when another one is promoted."""

import logging
import threading
import time
from collections.abc import Callable

from gridcast.adapters.registry import RegisteredModel

logger = logging.getLogger(__name__)


class CurrentModel:
    """Looks for a newer model from time to time, so a rollback needs no restart."""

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
        self._checked_at = 0.0

    def get(self) -> RegisteredModel:
        """Return the model in use. Raises when no model was ever loaded."""
        if self._model is None:
            with self._lock:
                if self._model is None:
                    self._refresh()
            return self._model

        # One request does the check. The others go on with the model they have.
        is_old = self._clock() - self._checked_at > self._refresh_seconds
        if is_old and self._lock.acquire(blocking=False):
            try:
                self._refresh()
            except Exception:  # an old model is better than none
                logger.exception("could not check for a newer model")
            finally:
                self._checked_at = self._clock()
                self._lock.release()
        return self._model

    def _refresh(self) -> None:
        model = self._load()
        if self._model is None or model.version != self._model.version:
            logger.info("using model version %s", model.version)
        self._model = model
        self._checked_at = self._clock()
