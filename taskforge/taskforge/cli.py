"""Command line interface."""
from __future__ import annotations

import argparse
import importlib
import json
import logging
import os
import sys

from .dashboard import make_server
from .store import STATUSES, JobStore
from .worker import Worker


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="taskforge", description="Background job queue")
    parser.add_argument("--db", default="taskforge.db", help="SQLite file (default: %(default)s)")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("enqueue", help="add a job")
    add.add_argument("task")
    add.add_argument("--payload", default="{}", help="JSON object of task arguments")
    add.add_argument("--priority", type=int, default=0)
    add.add_argument("--delay", type=float, default=0, help="seconds to wait")
    add.add_argument("--max-attempts", type=int, default=3)

    work = sub.add_parser("worker", help="run jobs")
    work.add_argument("--tasks", required=True, help="module that defines your tasks")

    listing = sub.add_parser("list", help="show recent jobs")
    listing.add_argument("--status", choices=STATUSES)
    sub.add_parser("stats", help="count jobs by status")
    sub.add_parser("retry", help="requeue a dead job").add_argument("job_id", type=int)
    web = sub.add_parser("dashboard", help="start the web dashboard")
    web.add_argument("--port", type=int, default=8000)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = JobStore(args.db)

    if args.command == "enqueue":
        try:
            payload = json.loads(args.payload)
            if not isinstance(payload, dict):
                raise ValueError("payload must be a JSON object")
            job_id = store.enqueue(args.task, payload, priority=args.priority,
                                   delay=args.delay, max_attempts=args.max_attempts)
        except ValueError as exc:
            parser.error(str(exc))
        print(job_id)
    elif args.command == "worker":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
        sys.path.insert(0, os.getcwd())
        importlib.import_module(args.tasks)
        try:
            Worker(store).run_forever()
        except KeyboardInterrupt:
            pass
    elif args.command == "list":
        for job in store.list(args.status):
            print(f"{job.id:>5}  {job.status:<8} {job.task:<20} "
                  f"{job.attempts}/{job.max_attempts}  {job.error or ''}")
    elif args.command == "stats":
        for status, count in store.stats().items():
            print(f"{status:<8} {count}")
    elif args.command == "retry":
        if not store.retry(args.job_id):
            print(f"job {args.job_id} is not dead", file=sys.stderr)
            return 1
    elif args.command == "dashboard":
        print(f"Dashboard on http://127.0.0.1:{args.port}")
        try:
            make_server(store, port=args.port).serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
