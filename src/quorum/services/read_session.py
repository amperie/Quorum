"""Keep composed explorer reads on one backend snapshot, scoped to the call."""
from functools import wraps
from typing import Any, Callable, TypeVar, cast

F = TypeVar("F", bound=Callable[..., Any])


def read_snapshot(method: F) -> F:
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        storage = getattr(self, "store", None) or getattr(self, "storage", None)
        if storage is None:
            storage = self.inspector.store if hasattr(self, "inspector") else self.explorer.storage
        with storage.read_session():
            return method(self, *args, **kwargs)
    return cast(F, wrapped)
