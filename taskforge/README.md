# TaskForge

A background job queue for Python with **no runtime dependencies**. Jobs are stored in SQLite.

## Features
- Priorities and delayed jobs
- Automatic retries with exponential backoff, and a dead-letter state
- Leases and heartbeats, so jobs from crashed workers are recovered
- Safe with several worker processes on one machine
- Command line, web dashboard and JSON API

## Quick start
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

taskforge enqueue add --payload '{"a": 2, "b": 3}'
taskforge enqueue flaky --max-attempts 5
taskforge worker --tasks examples.tasks
```
In another terminal, run `taskforge dashboard` and open http://127.0.0.1:8000.

On Windows cmd, write the payload as `"{\"a\": 2, \"b\": 3}"`.

## Define your own tasks
```python
from taskforge import task

@task()
def send_report(user_id: int):
    ...
```

## How it works
`pending → running → done`, or back to `pending` with backoff after a failure,
and `dead` once attempts run out.

A worker claims a job inside a `BEGIN IMMEDIATE` transaction, so two workers cannot claim
the same one. The claim is a time-limited lease that a heartbeat thread renews. If the
worker dies, the lease expires and the job is requeued. A stale worker cannot overwrite
the newer attempt.

## Design limits
- Delivery is **at least once**: a job can run again after a crash, so make tasks safe to repeat.
- SQLite suits a single machine. It is not meant for a distributed cluster.
- The dashboard has no login and listens only on localhost. Do not expose it publicly.

## Tests
```bash
pytest
ruff check .
```

## Roadmap
- [ ] Cron-style recurring jobs
- [ ] Task timeouts
- [ ] PostgreSQL backend
- [ ] Docker image
