"""A failed release must restore data before public traffic resumes."""
import importlib.util
from pathlib import Path
import sqlite3
import subprocess
import tarfile
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location('cloud_remote', Path(__file__).parents[1] / 'deploy/cloud_remote.py')
cloud = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cloud)


@pytest.mark.parametrize('failure', ['migration', 'readiness'])
def test_failed_publish_restores_database_and_service_before_nginx(monkeypatch, tmp_path, failure):
    data = tmp_path / 'data'
    data.mkdir()
    database = data / 'goalcal.db'
    with sqlite3.connect(database) as connection:
        connection.execute('CREATE TABLE marker (value TEXT)')
        connection.execute("INSERT INTO marker VALUES ('original')")
    archive = tmp_path / 'release.tar.gz'
    with tarfile.open(archive, 'w:gz'):
        pass
    override = tmp_path / 'app/release.conf'
    override.parent.mkdir()
    override.write_text('previous app')
    backup_override = tmp_path / 'backup/release.conf'
    monkeypatch.setattr(cloud, 'DATA', data)
    monkeypatch.setattr(cloud, 'RELEASES', tmp_path / 'releases')
    monkeypatch.setattr(cloud, 'OVERRIDE', override)
    monkeypatch.setattr(cloud, 'BACKUP_OVERRIDE', backup_override)
    monkeypatch.setattr(cloud.os, 'chown', lambda *args: None)
    monkeypatch.setattr(cloud.pwd, 'getpwnam', lambda name: SimpleNamespace(pw_uid=0, pw_gid=0))
    monkeypatch.setattr(cloud.subprocess, 'check_output', lambda *args, **kwargs: '{}')
    monkeypatch.setattr(cloud.subprocess, 'run', lambda *args, **kwargs: SimpleNamespace(returncode=0))
    events = []

    def run(command, **kwargs):
        if command[:3] == ['python3', '-m', 'venv']:
            Path(command[3]).mkdir()
        if command[0] == 'runuser':
            with sqlite3.connect(database) as connection:
                connection.execute("UPDATE marker SET value='migrated'")
            if failure == 'migration':
                raise subprocess.CalledProcessError(1, command)

    def systemctl(*args):
        events.append(args)
        if args == ('start', 'nginx'):
            with sqlite3.connect(database) as connection:
                assert connection.execute('SELECT value FROM marker').fetchone()[0] == 'original'
            assert override.read_text() == 'previous app'
            assert not backup_override.exists()

    attempts = []

    def healthy():
        attempts.append(True)
        if failure == 'readiness' and len(attempts) == 1:
            raise RuntimeError('Candidate failed')

    monkeypatch.setattr(cloud, 'run', run)
    monkeypatch.setattr(cloud, 'systemctl', systemctl)
    monkeypatch.setattr(cloud, 'healthy', healthy)
    with pytest.raises((RuntimeError, subprocess.CalledProcessError)):
        cloud.deploy('20261201T000000Z-abcd123', archive)
    assert events.index(('stop', 'nginx')) < events.index(('stop', cloud.SERVICE))
    assert ('start', 'goalcal-backup.timer') in events
    assert events.index(('start', cloud.SERVICE)) < events.index(('start', 'nginx'))
