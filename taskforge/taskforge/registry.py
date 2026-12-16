"""Maps task names to the Python functions that run them."""
from __future__ import annotations

from collections.abc import Callable


class Registry:
    def __init__(self) -> None:
        self._tasks: dict[str, Callable] = {}

    def task(self, name: str | None = None) -> Callable:
        def decorator(func: Callable) -> Callable:
            key = name or func.__name__
            if key in self._tasks:
                raise ValueError(f"task {key!r} is already registered")
            self._tasks[key] = func
            return func
        return decorator

    def get(self, name: str) -> Callable | None:
        return self._tasks.get(name)

    def names(self) -> list[str]:
        return sorted(self._tasks)


default_registry = Registry()
task = default_registry.task
