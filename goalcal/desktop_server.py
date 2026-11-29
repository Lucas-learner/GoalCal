"""Local backend started by GoalCal.app. Its stdin pipe belongs to the launcher."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import socket
import sys
from threading import Thread
import time
from zoneinfo import ZoneInfo


def _local_session(tz):
    from . import auth
    from .storage import connect

    with connect() as con:
        row = con.execute("SELECT id FROM users WHERE username = 'local'").fetchone()
    user_id = row["id"] if row else auth.create_user("local", secrets.token_urlsafe(32), tz, admin=True)
    token = secrets.token_urlsafe(32)
    with connect() as con:
        # A single launcher owns this profile. Clear sessions left by a previous crash.
        con.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user_id,))
        con.execute("INSERT INTO auth_sessions VALUES (?, ?, ?)",
                    (auth.digest(token), user_id, time.time() + auth.session_ttl_seconds()))
    return token


def _serve(tz):
    import uvicorn
    from uvicorn.protocols.http.h11_impl import H11Protocol

    from . import auth
    from .auth_proxy import COOKIE_NAME, app
    from .db import init_db
    from .logging_setup import configure_logging
    from starlette.responses import PlainTextResponse

    configure_logging()
    init_db()
    token = _local_session(tz)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            address = f"127.0.0.1:{listener.getsockname()[1]}"

            async def local_app(scope, receive, send):
                if scope["type"] == "http" and (b"host", address.encode("ascii")) not in scope["headers"]:
                    await PlainTextResponse("Invalid host", status_code=400)(scope, receive, send)
                    return
                await app(scope, receive, send)

            server = uvicorn.Server(uvicorn.Config(
                local_app, http=H11Protocol, ws="none", loop="asyncio", lifespan="on",
                proxy_headers=False, access_log=False, log_level="warning", timeout_graceful_shutdown=3,
            ))

            def watch_launcher():
                sys.stdin.buffer.read(1)
                server.should_exit = True

            Thread(target=watch_launcher, daemon=True).start()
            print(json.dumps({"url": f"http://{address}/app/", "cookie": COOKIE_NAME, "token": token}), flush=True)
            server.run(sockets=[listener])
    finally:
        auth.logout(token)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--timezone", required=True)
    args = parser.parse_args()
    ZoneInfo(args.timezone)
    os.umask(0o077)
    directory = args.data_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Initialize GoalCal configuration only after the profile and runtime mode are set.
    os.environ.update(
        GOALCAL_DESKTOP="1", GOALCAL_PRODUCTION="0", GOALCAL_ENV_FILE=os.devnull,
        GOALCAL_DB_URL=f"sqlite:///{directory / 'goalcal.db'}", GOALCAL_LEGACY_UI="0",
        GOALCAL_OPEN_REGISTRATION="0",
    )
    with (directory / ".instance.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _serve(args.timezone)
