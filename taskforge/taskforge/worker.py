"""Pulls jobs from the store and runs them."""
from __future__ import annotations

import logging
import threading

from .registry import Registry, default_registry
from .store import Job, JobStore

log = logging.getLogger("taskforge")


class Worker:
    def __init__(self, store: JobStore, registry: Registry = default_registry,
                 *, lease: float = 30, poll_interval: float = 0.5):
        self.store = store
        self.registry = registry
        self.lease = lease
        self.poll_interval = poll_interval
        self._stop = threading.Event()

    def run_once(self) -> bool:
        """Run one job. Returns False if nothing was ready."""
        job = self.store.claim(self.lease)
        if job is None:
            return False
        func = self.registry.get(job.task)
        if func is None:
            self.store.fail(job, f"unknown task: {job.task}")
            return True

        finished = threading.Event()
        beat = threading.Thread(target=self._heartbeat, args=(job, finished), daemon=True)
        beat.start()
        try:
            self.store.complete(job, func(**job.payload))
            log.info("job %s (%s) done", job.id, job.task)
        except Exception as exc:  # a failing task must not kill the worker
            log.warning("job %s (%s) failed: %s", job.id, job.task, exc)
            self.store.fail(job, f"{type(exc).__name__}: {exc}")
        finally:
            finished.set()
            beat.join()
        return True

    def _heartbeat(self, job: Job, finished: threading.Event) -> None:
        while not finished.wait(self.lease / 3):
            if not self.store.heartbeat(job, self.lease):
                return

    def run_forever(self) -> None:
        while not self._stop.is_set():
            if not self.run_once():
                self._stop.wait(self.poll_interval)

    def stop(self) -> None:
        self._stop.set()
