"""Entrypoint for the SAQ worker (the [A] ingestion + [D] intelligence passes).

This is intentionally defensive: the worker layer (``app/workers``) is owned by Agent D and
may be mid-build, and ``saq`` is an optional runtime dep. We try the simplest correct thing —
hand SAQ the queue ``settings`` object that ``app.workers.queue`` exposes — and fail with a
clear message rather than a stack trace if the pieces aren't in place yet.

Usage:
    python -m scripts.run_worker
    # equivalent to: saq app.workers.queue.settings
"""
from __future__ import annotations

import sys


def main() -> int:
    try:
        from saq.worker import start  # type: ignore
    except Exception as exc:  # pragma: no cover - depends on optional dep
        print(f"[run_worker] SAQ is not installed or importable: {exc}", file=sys.stderr)
        print("[run_worker] install it with `pip install saq` and retry.", file=sys.stderr)
        return 1

    # The SAQ worker is configured by a `settings` dict/object in app.workers.queue
    # (owned by Agent D). It maps the queue, concurrency, and the registered functions.
    settings_path = "app.workers.queue.settings"
    try:
        # Validate the path resolves before handing it to SAQ for a clearer error.
        import importlib

        module_name, attr = settings_path.rsplit(".", 1)
        module = importlib.import_module(module_name)
        if not hasattr(module, attr):
            raise AttributeError(f"{module_name!r} has no attribute {attr!r}")
    except Exception as exc:  # pragma: no cover - depends on Agent D's module
        print(
            f"[run_worker] worker queue settings not available at {settings_path}: {exc}",
            file=sys.stderr,
        )
        print(
            "[run_worker] the workers layer (app/workers/queue.py) is not ready yet.",
            file=sys.stderr,
        )
        return 1

    print(f"[run_worker] starting SAQ worker from {settings_path} ...")
    start(settings_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
