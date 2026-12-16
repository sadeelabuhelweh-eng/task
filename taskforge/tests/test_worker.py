import json
import threading
import time
from urllib.request import urlopen

import pytest

from taskforge import JobStore, Registry, Worker
from taskforge.cli import main
from taskforge.dashboard import make_server, render


@pytest.fixture
def store(tmp_path):
    return JobStore(str(tmp_path / "test.db"))


@pytest.fixture
def registry():
    registry = Registry()
    registry.task("add")(lambda a, b: a + b)

    def boom():
        raise RuntimeError("nope")

    registry.task()(boom)
    return registry


def test_success_and_failure(store, registry):
    ok = store.enqueue("add", {"a": 2, "b": 3})
    bad = store.enqueue("boom", max_attempts=1)
    missing = store.enqueue("ghost", max_attempts=1)
    worker = Worker(store, registry)
    while worker.run_once():
        pass
    assert store.get(ok).result == 5
    assert store.get(bad).error == "RuntimeError: nope"
    assert "unknown task" in store.get(missing).error


def test_heartbeat_keeps_long_job_owned(store, registry):
    registry.task("sleep")(lambda: time.sleep(0.8))
    job_id = store.enqueue("sleep")
    thread = threading.Thread(target=Worker(store, registry, lease=0.3).run_once)
    thread.start()
    time.sleep(0.5)
    assert store.claim() is None  # would be reclaimable without heartbeats
    thread.join()
    job = store.get(job_id)
    assert job.status == "done" and job.attempts == 1


def test_concurrent_workers_run_each_job_once(store):
    seen = []
    registry = Registry()
    registry.task("record")(lambda n: seen.append(n))
    for n in range(40):
        store.enqueue("record", {"n": n})

    def drain():
        worker = Worker(store, registry)
        while worker.run_once():
            pass

    threads = [threading.Thread(target=drain) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(seen) == list(range(40))


def test_dashboard_escapes_and_serves_json(store):
    store.enqueue("<script>")
    assert "<td><script>" not in render(store)
    server = make_server(store, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/api/stats"
        with urlopen(url) as response:
            assert json.load(response)["pending"] == 1
    finally:
        server.shutdown()
        server.server_close()


def test_cli(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "enqueue", "add", "--payload", '{"a":1,"b":2}']) == 0
    assert main(["--db", db, "stats"]) == 0
    assert "pending  1" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--db", db, "enqueue", "add", "--payload", "[1]"])
