"""Request-local, content-free inclusive timings. Nested times are not additive."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from inspect import iscoroutinefunction
from time import perf_counter

stages: ContextVar[dict[str, float] | None] = ContextVar("stages", default=None)


@contextmanager
def measure(name: str):
    start = perf_counter()
    try:
        yield
    finally:
        data = stages.get()
        if data is not None:
            data[name] = data.get(name, 0) + (perf_counter() - start) * 1000


def timings():
    return {k: round(v, 2) for k, v in (stages.get() or {}).items()}


def timed(name: str):
    def wrap(fn):
        if iscoroutinefunction(fn):
            @wraps(fn)
            async def awaited(*args, **kwargs):
                with measure(name):
                    return await fn(*args, **kwargs)
            return awaited

        @wraps(fn)
        def sync(*args, **kwargs):
            with measure(name):
                return fn(*args, **kwargs)
        return sync
    return wrap
