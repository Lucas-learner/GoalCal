"""launchd child supervisor with bounded application/tunnel stdout logs."""
import argparse
import logging
from logging.handlers import RotatingFileHandler
import os
import signal
import subprocess
import sys
import threading
import time
from .config import ROOT
from .db import init_db
from .storage import database_path, backup
from .logging_setup import configure_logging
from .tunnel_edge_proxy import edge_proxy_arguments
from .tunnel_watchdog import METRICS_ADDRESS, TunnelWatchdog


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('service', choices=['app', 'tunnel', 'backup'])
    parser.add_argument('--cloudflared')
    parser.add_argument('--config')
    args = parser.parse_args()
    configure_logging()
    if args.service == 'backup':
        init_db()
        backup()
        logging.getLogger('goalcal.audit').info('daily_backup_completed')
        return
    if args.service == 'app':
        init_db()  # fail before binding port if migration fails
        gateway_port = os.getenv('GOALCAL_GATEWAY_PORT', '8517')
        commands = [
            ('gateway', [sys.executable, '-m', 'uvicorn', 'goalcal.auth_proxy:app',
                         '--host', '127.0.0.1', '--port', gateway_port,
                         '--proxy-headers', '--forwarded-allow-ips', '127.0.0.1',
                         '--no-access-log', '--log-level', 'warning']),
        ]
    else:
        if not args.cloudflared or not args.config:
            parser.error('Cloudflare requires --cloudflared and --config')
        commands = [('tunnel', [args.cloudflared, 'tunnel', '--config', args.config,
                                '--metrics', METRICS_ADDRESS, 'run'])]
    path = database_path().parent / 'logs' / f'{args.service}.log'
    cloudflare_tunnel = args.service == 'tunnel'
    proxy_port = os.getenv('GOALCAL_TUNNEL_EDGE_PROXY_PORT')
    if cloudflare_tunnel and proxy_port:
        with edge_proxy_arguments(int(proxy_port)) as proxy_arguments:
            command = commands[0][1]
            command[-1:-1] = proxy_arguments
            supervise(commands, path, cloudflare_tunnel)
    else:
        supervise(commands, path, cloudflare_tunnel)


def supervise(commands, path, cloudflare_tunnel):
    handler = RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5)
    log = logging.getLogger('service_output'); log.addHandler(handler); log.setLevel(logging.INFO)
    children = [
        (name, subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True))
        for name, command in commands
    ]
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True
        for _, child in children:
            if child.poll() is None:
                child.terminate()

    def pump(name, child):
        for line in child.stdout:
            log.info('%s %s', name, line.rstrip())

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    threads = [threading.Thread(target=pump, args=(name, child), daemon=True)
               for name, child in children]
    for thread in threads:
        thread.start()
    watchdog = (TunnelWatchdog(logging.getLogger('goalcal.maintenance'))
                if cloudflare_tunnel else None)
    failed = False
    try:
        while not stopping and all(child.poll() is None for _, child in children):
            if watchdog and watchdog.restart_required():
                # Exit nonzero after cleaning up the child. launchd KeepAlive
                # starts a fresh supervisor; each attempt gets a full grace period.
                from . import alerts
                alerts.notify(
                    "Cloudflare 隧道断连触发重启",
                    "TunnelWatchdog 检测到隧道持续失联，正在重启隧道进程。",
                    level="warn",
                    category="tunnel",
                    dedupe_key="tunnel_watchdog_restart",
                    blocking=True,
                    timeout=5.0,
                )
                break
            time.sleep(0.25)
        failed = not stopping
        if failed:
            from . import alerts
            exited = [f"{name}(code={child.poll()})" for name, child in children if child.poll() is not None]
            alerts.notify(
                "GoalCal 服务进程异常退出",
                f"受管子进程异常退出：`{', '.join(exited) or 'unknown'}`，服务将由进程管理器拉起。",
                level="error",
                category="service",
                dedupe_key=f"service_exit:{','.join(name for name, _ in children)}",
                blocking=True,
                timeout=5.0,
            )
    finally:
        stop()
        for _, child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        for thread in threads:
            thread.join(timeout=1)
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        logging.getLogger('goalcal').error('local_command_failed error_type=%s', type(exc).__name__)
        from . import alerts
        alerts.notify_exception(
            category="service",
            title="GoalCal 命令行/服务启动失败",
            exc=exc,
            context={"argv": " ".join(sys.argv[1:]) or "service"},
            level="error",
            dedupe_key=f"service_crash:{type(exc).__name__}",
            blocking=True,
        )
        raise SystemExit(f'Operation failed ({type(exc).__name__}); check local configuration and backups') from None
