import random
import time

from taskforge import task


@task()
def add(a: int, b: int) -> int:
    return a + b


@task()
def slow(seconds: float = 2) -> str:
    time.sleep(seconds)
    return "finished"


@task()
def flaky() -> str:
    """Fails about half the time, to show retries."""
    if random.random() < 0.5:
        raise RuntimeError("bad luck, try again")
    return "ok"
