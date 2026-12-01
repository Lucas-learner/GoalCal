"""Run as root on the GoalCal host after uploading a release."""
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import time
from urllib.request import ProxyHandler, build_opener

SERVICE = 'goalcal-trial.service'
RELEASES = Path('/opt/goalcal-releases')
DATA = Path('/var/lib/goalcal-trial')
OVERRIDE = Path('/etc/systemd/system/goalcal-trial.service.d/release.conf')
BACKUP_OVERRIDE = Path('/etc/systemd/system/goalcal-backup.service.d/release.conf')


def run(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def systemctl(*args):
    run(['systemctl', *args])


def backup_database(source, target):
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Database integrity check failed')
    target.chmod(0o600)


def healthy():
    opener = build_opener(ProxyHandler({}))
    for _ in range(45):
        try:
            with opener.open('http://127.0.0.1:8521/_goalcal/health', timeout=3) as response:
                if json.load(response).get('application') == 'goalcal-web':
                    return
        except (OSError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError('Application did not become healthy')


def deploy(release, archive):
    if not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z-[a-f0-9]+', release):
        raise ValueError('Invalid release identifier')
    destination = RELEASES / release
    destination.mkdir(parents=True, exist_ok=False)
    with tarfile.open(archive) as package:
        package.extractall(destination, filter='data')
    run(['python3', '-m', 'venv', str(destination / 'venv')])
    python = str(destination / 'venv/bin/python')
    run([python, '-m', 'pip', 'install', '--disable-pip-version-check', '--only-binary=:all:',
         '-r', str(destination / 'requirements.lock')])
    # Parse production settings using the application's dotenv implementation.
    env_json = subprocess.check_output([python, '-c',
        'import json; from dotenv import dotenv_values; print(json.dumps(dict(dotenv_values("/etc/goalcal-trial.env"))))'], text=True)
    environment = {**os.environ, **{key: value for key, value in json.loads(env_json).items() if value is not None}}
    environment['GOALCAL_ENV_FILE'] = '/etc/goalcal-trial.env'
    account = pwd.getpwnam('goalcal-cloud')
    for item in [destination, *destination.rglob('*')]:
        if not item.is_symlink():
            os.chown(item, 0, account.pw_gid)
            item.chmod(item.stat().st_mode | (0o050 if item.is_dir() or item.stat().st_mode & 0o100 else 0o040))
    previous = {path: path.read_bytes() if path.exists() else None
                for path in (OVERRIDE, BACKUP_OVERRIDE)}
    snapshot = DATA / 'backups' / ('pre-publish-' + release + '.db')
    snapshot.parent.mkdir(mode=0o700, exist_ok=True)
    timer_active = subprocess.run(['systemctl', 'is-active', '--quiet', 'goalcal-backup.timer']).returncode == 0
    application_stopped = False
    backup_ready = False
    committed = False
    try:
        systemctl('stop', 'goalcal-backup.timer', 'goalcal-backup.service')
        # Block public requests while migrating and validating, so rollback cannot lose new writes.
        systemctl('stop', 'nginx')
        systemctl('stop', SERVICE)
        application_stopped = True
        backup_database(DATA / 'goalcal.db', snapshot)
        backup_ready = True
        run(['runuser', '-u', 'goalcal-cloud', '--', python, '-m', 'goalcal.admin', 'migrate'],
            cwd=destination, env=environment)
        for path, action in ((OVERRIDE, 'app'), (BACKUP_OVERRIDE, 'backup')):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('[Service]\nWorkingDirectory=' + str(destination) + '\nExecStart=\nExecStart=' +
                            python + ' -m goalcal.service ' + action + '\n')
        systemctl('daemon-reload')
        systemctl('start', SERVICE)
        healthy()
        # Nginx resumes traffic only after the new application passes readiness.
        systemctl('start', 'nginx')
        committed = True
        print('Release active:', release, flush=True)
    except BaseException:
        if application_stopped:
            systemctl('stop', SERVICE)
            if backup_ready:
                backup_database(snapshot, DATA / 'goalcal.db')
                os.chown(DATA / 'goalcal.db', account.pw_uid, account.pw_gid)
            for path, content in previous.items():
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(content)
            systemctl('daemon-reload')
            systemctl('start', SERVICE)
            healthy()
        raise
    finally:
        systemctl('start', 'nginx')
        if timer_active:
            systemctl('start', 'goalcal-backup.timer')
        if not committed:
            print('Publish failed. Previous application configuration retained.', flush=True)
    opener = build_opener(ProxyHandler({}))
    with opener.open('https://goalcal.zhang.sarl/_goalcal/health', timeout=20) as response:
        if json.load(response).get('application') != 'goalcal-web':
            raise RuntimeError('Public verification failed. New release is active; inspect before retrying.')
    print('Public HTTPS health verified. Snapshot:', snapshot, flush=True)
    retained = {destination}
    for content in previous.values():
        if content:
            for line in content.decode().splitlines():
                if line.startswith('WorkingDirectory='):
                    retained.add(Path(line.split('=', 1)[1]))
    for old in RELEASES.iterdir():
        if old not in retained and old.is_dir() and not old.is_symlink() and re.fullmatch(r'[0-9]{8}T[0-9]{6}Z-[a-f0-9]+', old.name):
            shutil.rmtree(old)


if __name__ == '__main__':
    with open('/run/goalcal-publish.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(sys.argv[1], sys.argv[2])
