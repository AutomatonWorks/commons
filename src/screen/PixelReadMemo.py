import threading
from contextlib import contextmanager


# Inside one scope (a ScreenKeys refresh) each pixel is read once: many key sets start with the same pixel
# (a back button), and the screen does not change between their checks. Per thread, so a key press on its
# own worker always reads live.
class PixelReadMemo:
    _local = threading.local()

    @classmethod
    @contextmanager
    def Scope(cls):
        cls._local.results = {}
        try:
            yield
        finally:
            cls._local.results = None

    @classmethod
    def Lookup(cls, key) -> bool | None:
        results = getattr(cls._local, "results", None)
        return None if (results is None) else results.get(key)

    @classmethod
    def Store(cls, key, found: bool) -> None:
        results = getattr(cls._local, "results", None)
        if results is not None:
            results[key] = found
