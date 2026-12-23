"""Run Trait d'Union Studio web + Django-Q2 inside one Coolify container.

Coolify manages a single application/container. This lightweight supervisor
applies pending migrations, then starts Gunicorn and qcluster, forwards
termination signals to both processes,
and exits if either critical process stops unexpectedly so Coolify can restart
the container cleanly.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time


processes: list[subprocess.Popen] = []
stopping = False


def _terminate_all(signum: int | None = None, _frame=None) -> None:
    global stopping
    if stopping:
        return
    stopping = True

    for process in processes:
        if process.poll() is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass

    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if all(process.poll() is not None for process in processes):
            break
        time.sleep(0.2)

    for process in processes:
        if process.poll() is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass


def _server_commands() -> list[list[str]]:
    port = os.environ.get("PORT", "8000")
    workers = os.environ.get("GUNICORN_WORKERS", "2")
    threads = os.environ.get("GUNICORN_THREADS", "4")
    timeout = os.environ.get("GUNICORN_TIMEOUT", "120")
    return [
        [
            "gunicorn",
            "config.wsgi:application",
            "--preload",
            "--bind",
            f"0.0.0.0:{port}",
            "--workers",
            workers,
            "--threads",
            threads,
            "--timeout",
            timeout,
        ],
        [sys.executable, "manage.py", "qcluster"],
    ]


def _apply_migrations() -> None:
    """Bring the schema up to date before anything serves a request.

    Coolify's post-deployment command also migrates, but only once the new
    container is already up: in between, the new code queried columns that did
    not exist yet and the home page answered 500. Migrating here first closes
    that window — the HEALTHCHECK cannot pass before Gunicorn listens, so
    Coolify keeps routing traffic to the previous container meanwhile.

    A failed migration stops the container instead of serving a schema the code
    does not match; the previous container then stays in service.
    """
    timeout = int(os.environ.get("MIGRATE_TIMEOUT", "600"))
    try:
        subprocess.run(
            [sys.executable, "manage.py", "migrate", "--noinput"],
            check=True,
            timeout=timeout,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"[TUS] migrate failed, not starting: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1) from exc


def _run_totp_startup() -> None:
    """Optional one-shot TOTP re-enrolment (TOTP_RESET_USER / TOTP_RESET_DATE).

    Never blocks the web server from starting if it fails.
    """
    try:
        subprocess.run([sys.executable, "manage.py", "totp_startup"], check=True, timeout=120)
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"[TUS] totp_startup failed: {exc}", file=sys.stderr, flush=True)


def main() -> None:
    signal.signal(signal.SIGTERM, _terminate_all)
    signal.signal(signal.SIGINT, _terminate_all)

    _apply_migrations()
    _run_totp_startup()

    try:
        for command in _server_commands():
            processes.append(subprocess.Popen(command))

        while True:
            for process in processes:
                return_code = process.poll()
                if return_code is not None:
                    if not stopping:
                        print(
                            f"[TUS] Critical process exited with code {return_code}; stopping container.",
                            file=sys.stderr,
                            flush=True,
                        )
                        _terminate_all()
                        raise SystemExit(return_code or 1)
                    raise SystemExit(return_code)
            time.sleep(1)
    finally:
        _terminate_all()


if __name__ == "__main__":
    main()
