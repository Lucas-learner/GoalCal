"""Exercise the bundled application against a temporary profile and mock provider."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, Request
from uuid import uuid4

KEY = "goalcal-smoke-test-key"


class ModelProvider(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        authorized = (
            self.path == "/v1/chat/completions"
            and self.headers["Authorization"] == f"Bearer {KEY}"
            and body["model"] == "test-model"
            and body["response_format"] == {"type": "json_object"}
        )
        self.send_response(200 if authorized else 401)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"choices":[{"message":{"content":"{\\"ok\\":true}"},"finish_reason":"stop"}]}')

    def log_message(self, *_):
        pass


@contextmanager
def launch(executable, directory):
    with subprocess.Popen(
        [str(executable), "--data-dir", str(directory), "--timezone", "Asia/Shanghai"],
        cwd=directory, env={"HOME": str(directory), "PATH": "/usr/bin:/bin"},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as process:
        try:
            if not select.select([process.stdout], [], [], 30)[0]:
                raise RuntimeError("Desktop backend did not start")
            manifest = json.loads(process.stdout.readline())
            base = urlsplit(manifest["url"])
            origin = f"{base.scheme}://{base.netloc}"

            def request(path, *, method="GET", body=None, authenticated=True, headers=None):
                request_headers = {}
                if authenticated:
                    request_headers["Cookie"] = f"{manifest['cookie']}={manifest['token']}"
                if method != "GET":
                    request_headers.update({
                        "Origin": origin,
                        "Content-Type": "application/json",
                        "Idempotency-Key": str(uuid4()),
                    })
                request_headers.update(headers or {})
                payload = json.dumps(body or {}).encode() if method != "GET" else None
                opener = build_opener(ProxyHandler({}))
                try:
                    response = opener.open(Request(origin + path, payload, request_headers, method=method), timeout=20)
                except HTTPError as error:
                    response = error
                with response:
                    if response.headers.get_content_type() == "application/json":
                        return response.status, json.load(response)
                    return response.status, response.read()

            yield request
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                raise
        assert process.returncode == 0


def run(executable):
    with TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1", 0), ModelProvider) as provider:
        Thread(target=provider.serve_forever, daemon=True).start()
        directory = Path(temp)
        try:
            with launch(executable, directory) as request:
                assert request("/_goalcal/health")[0] == 200
                assert request("/app/")[0] == 200
                assert request("/api/v1/me", authenticated=False)[0] == 401
                assert request("/api/v1/me", headers={"Host": "example.invalid"})[0] == 400
                status, local = request("/api/v1/me")
                assert status == 200 and local["desktop"] and local["timezone"] == "Asia/Shanghai"
                assert local["desktop_setup_required"]
                assert request("/api/v1/today")[0] == 200
                assert request("/api/v1/me", method="PATCH", body={"theme": "dark"})[0] == 200
                status, draft = request("/api/v1/goal-drafts", method="POST", body={"title": "雅思备考"})
                assert status == 200 and draft["steps"]
                goal = {field: draft[field] for field in ("title", "deadline", "steps", "version")}
                goal["draft_id"] = draft["id"]
                status, saved = request("/api/v1/goals", method="POST", body=goal)
                assert status == 200
                goal_id = saved["goal"]["id"]
                model_path = "/api/v1/desktop/model"
                assert request(model_path) == (200, {"base_url": "", "model": "", "configured": False})
                assert request(model_path + "/test", method="POST")[0] == 422
                body = {
                    "base_url": f"http://127.0.0.1:{provider.server_port}/v1",
                    "model": "test-model",
                    "api_key": KEY,
                }
                assert request(model_path, method="PUT", body=body, authenticated=False)[0] == 401
                assert request(model_path, method="PUT", body=body, headers={"Origin": "https://example.invalid"})[0] == 403
                status, error = request(model_path + "/setup", method="POST", body={**body, "api_key": "wrong-key"})
                assert status == 422 and error["error"]["code"] == "model_connection_failed"
                assert request("/api/v1/me")[1]["desktop_setup_required"]
                assert not (directory / "model.credentials").exists()
                status, settings = request(model_path + "/setup", method="POST", body=body)
                assert status == 200 and settings == {
                    "base_url": body["base_url"], "model": body["model"], "configured": True,
                }
                assert KEY.encode() not in (directory / "model.credentials").read_bytes()
                assert not request("/api/v1/me")[1]["desktop_setup_required"]
                assert os.stat(directory / "model.credentials").st_mode & 0o777 == 0o600
                assert request(model_path + "/test", method="POST") == (200, {"ok": True})
                assert request(model_path, method="PUT", body={
                    "base_url": "https://example.invalid/v1", "model": "test-model",
                })[0] == 422

            with launch(executable, directory) as request:
                assert request("/api/v1/me")[1]["theme"] == "dark"
                assert request(f"/api/v1/goals/{goal_id}")[1]["title"] == draft["title"]
                assert request(model_path) == (200, settings)
                assert request(model_path + "/test", method="POST") == (200, {"ok": True})
                assert request(model_path, method="DELETE")[1]["configured"] is False
                assert request(model_path + "/test", method="POST")[0] == 422
                assert not request("/api/v1/me")[1]["desktop_setup_required"]

            skipped_profile = directory / "skipped"
            skipped_profile.mkdir()
            with launch(executable, skipped_profile) as request:
                assert request("/api/v1/me")[1]["desktop_setup_required"]
                assert request(model_path + "/skip-setup", method="POST") == (200, {"ok": True})
            with launch(executable, skipped_profile) as request:
                assert not request("/api/v1/me")[1]["desktop_setup_required"]
                assert not request(model_path)[1]["configured"]
        except Exception:
            log = directory / "logs/application.log"
            if log.is_file():
                print(log.read_text(encoding="utf-8"), file=sys.stderr)
            raise
        finally:
            provider.shutdown()
    print("Bundled macOS backend smoke test passed")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
