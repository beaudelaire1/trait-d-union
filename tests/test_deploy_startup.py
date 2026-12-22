"""The container must not serve requests before its database schema is current.

A deployment used to start Gunicorn first and migrate later (Coolify
post-deployment command): in between, the home page queried a column that did
not exist yet and answered 500.
"""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parents[1] / 'deploy' / 'run_coolify.py'


def _load_runner():
    """Fresh copy of the supervisor module (it keeps process state globally)."""
    spec = importlib.util.spec_from_file_location('run_coolify_under_test', RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _ExitedProcess:
    def poll(self):
        return 0

    def terminate(self):
        pass

    def kill(self):
        pass


@pytest.fixture
def runner(monkeypatch):
    module = _load_runner()
    calls: list[tuple[str, list[str]]] = []

    def fake_run(cmd, **kwargs):
        calls.append(('run', cmd))
        return subprocess.CompletedProcess(cmd, 0)

    def fake_popen(cmd, **kwargs):
        calls.append(('popen', cmd))
        return _ExitedProcess()

    monkeypatch.setattr(module.subprocess, 'run', fake_run)
    monkeypatch.setattr(module.subprocess, 'Popen', fake_popen)
    monkeypatch.setattr(module.signal, 'signal', lambda *a: None)
    monkeypatch.setattr(module.time, 'sleep', lambda s: None)
    module.calls = calls
    return module


def test_migrations_run_before_any_server_starts(runner):
    with pytest.raises(SystemExit):
        runner.main()

    steps = [(kind, cmd[-2:] if kind == 'run' else cmd[0]) for kind, cmd in runner.calls]
    assert steps[0] == ('run', ['migrate', '--noinput'])
    assert steps[1] == ('run', ['manage.py', 'totp_startup'])
    assert ('popen', 'gunicorn') in steps[2:]


def test_failed_migration_stops_the_container_without_serving(runner, monkeypatch):
    def failing_run(cmd, **kwargs):
        runner.calls.append(('run', cmd))
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(runner.subprocess, 'run', failing_run)

    with pytest.raises(SystemExit) as exit_info:
        runner.main()

    assert exit_info.value.code == 1
    assert not [call for call in runner.calls if call[0] == 'popen']


@pytest.mark.django_db
def test_healthz_is_degraded_while_a_migration_is_pending(client, monkeypatch):
    from django.db.migrations.executor import MigrationExecutor

    from apps.pages import healthz

    monkeypatch.setattr(healthz, '_schema_up_to_date', False)
    monkeypatch.setattr(MigrationExecutor, 'migration_plan', lambda self, targets: [('pending', False)])

    assert client.get('/healthz/').status_code == 503


@pytest.mark.django_db
def test_healthz_is_healthy_once_the_schema_is_current(client, monkeypatch):
    from apps.pages import healthz

    monkeypatch.setattr(healthz, '_schema_up_to_date', False)

    assert client.get('/healthz/').status_code == 200
    assert healthz._schema_up_to_date is True
