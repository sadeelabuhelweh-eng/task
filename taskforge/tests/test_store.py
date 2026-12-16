import pytest

from taskforge import JobStore


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return JobStore(str(tmp_path / "test.db"), clock=clock)


def test_priority_then_fifo(store):
    low = store.enqueue("a")
    high = store.enqueue("a", priority=5)
    low2 = store.enqueue("a")
    assert [store.claim().id for _ in range(3)] == [high, low, low2]
    assert store.claim() is None


def test_delayed_job_waits(store, clock):
    store.enqueue("a", delay=60)
    assert store.claim() is None
    clock.now += 61
    assert store.claim() is not None


def test_retry_backoff_then_dead(store, clock):
    job_id = store.enqueue("a", max_attempts=2)
    store.fail(store.claim(), "boom")
    assert store.claim() is None  # backing off
    clock.now += 2
    store.fail(store.claim(), "boom again")
    assert store.get(job_id).status == "dead"
    assert store.retry(job_id)
    assert store.get(job_id).attempts == 0


def test_expired_lease_is_recovered_and_stale_worker_ignored(store, clock):
    job_id = store.enqueue("a")
    old = store.claim(lease=10)
    clock.now += 11
    new = store.claim(lease=10)
    assert new.id == job_id and new.attempts == 2
    assert not store.complete(old, "late")
    assert store.complete(new, "ok")
    assert store.get(job_id).result == "ok"


def test_expired_last_attempt_becomes_dead(store, clock):
    job_id = store.enqueue("a", max_attempts=1)
    store.claim(lease=10)
    clock.now += 11
    assert store.claim() is None
    assert store.get(job_id).status == "dead"


def test_rejects_zero_attempts(store):
    with pytest.raises(ValueError):
        store.enqueue("a", max_attempts=0)
