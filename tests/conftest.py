# SPDX-License-Identifier: Apache-2.0
import json
import os
import re
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlencode

import pytest
from click.testing import CliRunner

from saigonos.cli import main
from saigonos.doctor import REALTIME_PATH, WAF_PROBE_PATH, websocket_accept

FAKE_DOCKER = """\
#!/bin/sh
dir="${0%/*}"
printf '%s\\n' "$(pwd -P): $*" >> "$dir/calls"
name="$2"
case "$*" in
    *" saigonos_core.keystore import") name=keystore; cat > "$dir/keystore.in" ;;
    *" saigonos_core.keystore "*) name=keystore ;;
    *" secrets import") name=secrets; cat > "$dir/secrets.in" ;;
    *" secrets show "*) name=secrets ;;
    *" -xf -"|*"--dbname=postgres --no-psqlrc --quiet") cat > "$dir/$2.in" ;;
esac
[ -f "$dir/$name.out" ] && cat "$dir/$name.out"
[ -f "$dir/$name.err" ] && cat "$dir/$name.err" >&2
[ -f "$dir/$name.code" ] && exit "$(cat "$dir/$name.code")"
exit 0
"""
ESCAPED = re.compile(r"\\[xuU][0-9a-fA-F]")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    escaped = ", ".join(item.nodeid for item in items if ESCAPED.search(item.nodeid))
    if escaped:
        raise pytest.UsageError(f"Id của kiểm thử phải viết bằng chữ không dấu: {escaped}")


class FakeDocker:
    def __init__(self, directory):
        self.directory = directory

    def reply(self, subcommand, output="", error="", code=0):
        (self.directory / f"{subcommand}.out").write_text(output, encoding="utf-8")
        (self.directory / f"{subcommand}.err").write_text(error, encoding="utf-8")
        (self.directory / f"{subcommand}.code").write_text(str(code), encoding="utf-8")

    def keys(self, apps=None, telegram=None, email=None):
        channel = {"ready": False, "problem": None}
        channels = {
            "channels/telegram": channel | {"receive": False} | (telegram or {}),
            "channels/email": channel | (email or {}),
        }
        self.reply("keystore", json.dumps({"apps": apps or {}, "channels": channels}))

    def services(self, config, rows, array=False):
        lines = json.dumps(rows) if array else "\n".join(json.dumps(row) for row in rows)
        self.reply("config", json.dumps({"services": config}))
        self.reply("ps", lines)

    @property
    def calls(self):
        log = self.directory / "calls"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


class Gateway:
    def __init__(self, server):
        self.server = server
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.routes = {}
        self.requests = []
        self.upgrade = 101
        self.accept = True
        self.healthy()

    def healthy(self, seen_url=None):
        realm = "/auth/realms/saigonos"
        discovery = {
            "issuer": f"{self.url}{realm}",
            "token_endpoint": f"{seen_url or self.url}{realm}/protocol/openid-connect/token",
        }
        path = f"{realm}/.well-known/openid-configuration"
        self.routes[path, False] = (200, json.dumps(discovery).encode())
        self.routes["/api/", False] = (200, b"{}")
        self.routes["/api/", True] = (401, b"")
        self.routes["/core/health", False] = (200, b'{"status": "ok"}')
        self.routes["/core/me", True] = (401, b"")
        self.routes["/console/", False] = (200, b"<!doctype html>")
        self.routes["/console/api/apps", False] = (401, b"")
        self.routes["/", False] = (302, b"", {"Location": "/portal/"})
        self.routes["/portal/", False] = (200, b"<!doctype html>")
        self.routes[WAF_PROBE_PATH, False] = (403, b'{"code": "SGN04"}')
        callback = f"{seen_url or self.url}/operaton/login/oauth2/code/operaton"
        query = urlencode({"client_id": "operaton", "redirect_uri": callback})
        login = f"{self.url}{realm}/protocol/openid-connect/auth?{query}"
        self.routes["/operaton/oauth2/authorization/operaton", False] = (
            302,
            b"",
            {"Location": login},
        )


@pytest.fixture(autouse=True)
def no_home_variable(monkeypatch):
    monkeypatch.delenv("SAIGONOS_HOME", raising=False)


@pytest.fixture
def closed_url():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{listener.getsockname()[1]}"


@pytest.fixture
def cli():
    def invoke(*args):
        return CliRunner().invoke(main, [str(arg) for arg in args])

    return invoke


@pytest.fixture
def docker(tmp_path, monkeypatch):
    directory = tmp_path / "bin"
    directory.mkdir()
    script = directory / "docker"
    script.write_text(FAKE_DOCKER, encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")
    fake = FakeDocker(directory)
    fake.keys()
    return fake


@pytest.fixture
def gateway():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            gateway.requests.append(self.path)
            if self.path == REALTIME_PATH:
                self.switch_protocols()
                return
            route = (self.path, "Authorization" in self.headers)
            status, body, *headers = gateway.routes.get(route, (404, b""))
            self.send_response(status)
            for name, value in (headers[0] if headers else {}).items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def switch_protocols(self):
            status = gateway.upgrade
            if self.headers.get("Upgrade") != "websocket":
                status = 400
            elif self.headers.get("Origin") != gateway.url:
                status = 403
            self.send_response(status)
            if status == 101:
                key = self.headers.get("Sec-WebSocket-Key", "")
                accept = websocket_accept(key) if gateway.accept else key
                self.send_header("Upgrade", "websocket")
                self.send_header("Connection", "Upgrade")
                self.send_header("Sec-WebSocket-Accept", accept)
            else:
                self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    gateway = Gateway(server)
    Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield gateway
    server.shutdown()
    server.server_close()
