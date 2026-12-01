"""Publish GoalCal or connect to its Google Cloud host."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
KEYS = ROOT / 'var/cloud/google'


def cloud_target():
    host = os.getenv('GOALCAL_CLOUD_HOST', '').strip()
    proxy = os.getenv('GOALCAL_SSH_PROXY', '').strip()
    config_path = KEYS / 'deploy.json'
    if config_path.is_file():
        config = json.loads(config_path.read_text(encoding='utf-8'))
        host = host or str(config.get('host', '')).strip()
        proxy = proxy or str(config.get('proxy', '')).strip()
    if not host:
        raise SystemExit(
            'Set GOALCAL_CLOUD_HOST or configure host in var/cloud/google/deploy.json'
        )
    return host, proxy


def run(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def ssh_options(connection, host, proxy):
    options = ['-i', str(KEYS / 'ssh'), '-o', 'IdentitiesOnly=yes', '-o',
               f'UserKnownHostsFile={KEYS / "known_hosts"}', '-o', 'StrictHostKeyChecking=yes',
               '-o', 'ConnectTimeout=8', '-o', 'ServerAliveInterval=15',
               '-o', 'ServerAliveCountMax=3']
    if connection == 'auto':
        try:
            run(['ssh', *options, '-o', 'BatchMode=yes', host, 'true'],
                timeout=12, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            connection = 'direct'
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            connection = 'proxy' if proxy else 'direct'
    if connection == 'proxy':
        if not proxy:
            raise SystemExit('Proxy connection requested, but GOALCAL_SSH_PROXY / deploy.json proxy is unset')
        options += ['-o', f'ProxyCommand=/usr/bin/nc -G 10 -X connect -x {shlex.quote(proxy)} %h %p']
    return options


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['publish', 'ssh'])
    parser.add_argument('--connection', choices=['auto', 'direct', 'proxy'], default='auto')
    parser.add_argument('--prepare-only', action='store_true', help='Test and package without uploading')
    args = parser.parse_args()
    host, proxy = cloud_target()
    if args.action == 'ssh':
        os.execvp('ssh', ['ssh', *ssh_options(args.connection, host, proxy), host])
    run(['make', 'test'], cwd=ROOT)
    revision = subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, text=True).strip()
    release = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + revision
    output = ROOT / 'var/cloud/google/releases' / release
    output.mkdir(parents=True, mode=0o700)
    archive = output / 'release.tar.gz'
    with tarfile.open(archive, 'w:gz') as package:
        for relative in ('goalcal', 'frontend/dist', 'requirements.lock'):
            package.add(ROOT / relative, arcname=relative,
                        filter=lambda item: None if '__pycache__' in Path(item.name).parts or item.name.endswith('.pyc') else item)
    print(f'Prepared {release} from the current working tree', flush=True)
    if args.prepare_only:
        print(archive)
        return
    options = ssh_options(args.connection, host, proxy)
    remote = '/home/goalcaltest/goalcal-publish-' + release
    run(['ssh', *options, host, 'mkdir -m 700 ' + shlex.quote(remote)])
    run(['scp', *options, str(archive), str(ROOT / 'deploy/cloud_remote.py'), host + ':' + remote + '/'])
    command = (f'sudo -n systemd-run --unit=goalcal-publish-{release} --wait --collect '
               f'--property=Type=exec /usr/bin/python3 {remote}/cloud_remote.py '
               f'{release} {remote}/release.tar.gz')
    run(['ssh', *options, host, command])
    run(['ssh', *options, host, 'rm -r ' + shlex.quote(remote)])
    print('Published https://goalcal.zhang.sarl/', flush=True)


if __name__ == '__main__':
    main()
