"""Optional live progress for an analysis, isolated by request and async task."""

from contextlib import contextmanager
from contextvars import ContextVar

_listener = ContextVar("progress_listener", default=None)


@contextmanager
def observe(callback):
    token = _listener.set(callback)
    try:
        yield
    finally:
        _listener.reset(token)


def step(stage, model=None):
    callback = _listener.get()
    if callback:
        callback(stage, model)
