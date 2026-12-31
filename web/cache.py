"""A small time-to-live cache, standing in for Streamlit's ``st.cache_data`` / ``st.cache_resource``.

Keyed by the call's arguments. A call that raises is not cached, so a failed broker login is
retried on the next request. ``.clear()`` empties one function's cache (the "Refresh" buttons).
"""

import functools
import threading
import time
from collections.abc import Callable


def ttl_cache(seconds: float | None = None, max_entries: int = 64) -> Callable:
    """Cache a function's results for ``seconds`` (None = until cleared)."""

    def decorate(function: Callable) -> Callable:
        lock = threading.Lock()
        store: dict = {}

        @functools.wraps(function)
        def cached(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            now = time.monotonic()
            with lock:
                hit = store.get(key)
                if hit is not None and (seconds is None or now - hit[0] < seconds):
                    return hit[1]
            value = function(*args, **kwargs)
            with lock:
                if len(store) >= max_entries:
                    oldest = min(store, key=lambda k: store[k][0])
                    del store[oldest]
                store[key] = (time.monotonic(), value)
            return value

        def clear() -> None:
            with lock:
                store.clear()

        cached.clear = clear
        return cached

    return decorate
