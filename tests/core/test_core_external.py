# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import math
import select
import socket
import threading
import time
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address

import pytest
from fastapi.testclient import TestClient

from saigonos_core import __version__
from saigonos_core.callers import caller_of
from saigonos_core.external import (
    APP,
    BODY_LIMIT,
    FINISH,
    LOCK,
    NO_STORE,
    RECENT,
    START,
    Relay,
)
from saigonos_core.main import create_app
from saigonos_core.manifest import ExternalService
from saigonos_core.openbao import OpenBaoUnavailableError
from saigonos_core.outbound import Outbound
from saigonos_core.service_paths import declared_call, glob_matches, valid_path

APP_NAME = "phong-may"
ROLE = "phong-may.giao-vien"
KEY = "PHONG_MAY_AI_KEY"
SECRET = "khoa-cua-dich-vu-ai"
PUBLIC = "93.184.216.34"
SERVICE = {
    "name": "ai",
    "url": "https://ai.example.com/api/v1",
    "key": KEY,
    "header": "Authorization",
    "prefix": "Bearer ",
    "calls": [
        {"method": "POST", "path": "/chat/completions"},
        {"method": "GET", "path": "/models"},
        {"method": "GET", "path": "/models/**"},
        {"method": "DELETE", "path": "/files/*"},
    ],
    "limit": 3,
}
SEARCH = {
    "name": "tim-kiem",
    "url": "http://192.168.1.50:8080",
    "key": "PHONG_MAY_SEARCH_KEY",
    "header": "X-Api-Key",
    "calls": [{"method": "GET", "path": "/"}],
}
CHAT = f"/ext/{APP_NAME}/ai/chat/completions"
SAFE = {
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "content-security-policy": "sandbox",
    "x-accel-buffering": "no",
}


class FakeConnection:
    def __init__(self, calls, caller):
        self.calls = calls
        self.caller = caller

    async def fetchrow(self, query, *arguments):
        self.calls.queries.append(query)
        if query == APP:
            app = self.calls.apps.get(arguments[0])
            if app is None:
                return None
            return {"roles": json.dumps(app["roles"]), "services": json.dumps(app["services"])}
        assert query == RECENT
        now = self.calls.now
        recent = [
            row["started_at"]
            for row in self.calls.rows
            if (row["app"], row["service"], row["caller"]) == arguments
            and row["started_at"] > now - 60
        ]
        wait = math.ceil(min(recent) + 60 - now) if recent else None
        return {"calls": len(recent), "wait": wait}

    async def fetchval(self, query, *arguments):
        self.calls.queries.append(query)
        assert query == START
        names = ("app", "service", "caller", "method", "path", "sent")
        row = dict(zip(names, arguments, strict=True)) | {"id": len(self.calls.rows) + 1}
        row |= {"started_at": self.calls.now, "status": None, "received": 0, "outcome": None}
        row["writer"] = self.caller.claims["sub"]
        self.calls.rows.append(row)
        return row["id"]

    async def execute(self, query, *arguments):
        self.calls.queries.append(query)
        if query == LOCK:
            self.calls.locks.append(arguments[0])
            return
        assert query == FINISH
        record, status, received, outcome = arguments
        row = self.calls.rows[record - 1]
        if row["outcome"] is None:
            row |= {"status": status, "received": received, "outcome": outcome}
            row["finisher"] = self.caller.claims["sub"]


class FakeCalls:
    def __init__(self):
        roles = [{"name": ROLE, "description": "Giáo viên"}, {"name": "phong-may.phu-trach"}]
        self.apps = {APP_NAME: {"roles": roles, "services": [SERVICE, SEARCH]}}
        self.rows = []
        self.queries = []
        self.locks = []
        self.now = 1000.0
        self.down = False

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def service_session(self, caller):
        if self.down:
            raise OSError("PostgreSQL chưa sẵn sàng")
        yield FakeConnection(self, caller)

    def started(self, **fields):
        row = {"app": APP_NAME, "service": "ai", "caller": "u", "method": "POST"}
        row |= {"path": "/chat/completions", "sent": 2, "id": len(self.rows) + 1}
        row |= {"started_at": self.now, "status": None, "received": 0, "outcome": None}
        self.rows.append(row | fields)
        return row["id"]


class FakeService:
    def __init__(self):
        self.requests = []
        self.plan = {}
        self.closed = threading.Event()
        self.sent = []
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def answer(self):
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                headers = list(self.headers.items())
                service.requests.append((self.command, self.path, headers, body))
                plan = service.plan
                plan.get("received", lambda: None)()
                if plan.get("drop"):
                    self.close_connection = True
                    return
                if not service.hold(self.connection, plan.get("hold", 0)):
                    return
                self.send_response(plan.get("status", 200))
                for name, value in plan.get("headers", [("Content-Type", "application/json")]):
                    self.send_header(name, value)
                chunks = plan.get("chunks", [b'{"ok": true}'])
                self.close_connection = True
                if not plan.get("chunked"):
                    content = b"".join(chunks)
                    self.send_header("Content-Length", str(len(content)))
                    self.end_headers()
                    self.wfile.write(content)
                    return
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                service.stream(self.wfile, chunks, plan)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = answer

            def log_message(self, format, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def hold(self, connection, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            readable, _, _ = select.select([connection], [], [], 0.02)
            if readable:
                try:
                    data = connection.recv(1, socket.MSG_PEEK)
                except OSError:
                    data = b""
                if not data:
                    self.closed.set()
                    return False
        return True

    def stream(self, output, chunks, plan):
        try:
            for index, chunk in enumerate(chunks):
                self.sent.append(chunk)
                output.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                output.flush()
                gate = plan.get("gates", {}).get(index)
                if gate is not None:
                    gate.wait(5)
                time.sleep(plan.get("pause", 0))
            if not plan.get("cut"):
                output.write(b"0\r\n\r\n")
                output.flush()
        except OSError:
            self.closed.set()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def headers(self, index=-1):
        return {name.lower(): value for name, value in self.requests[index][2]}


@pytest.fixture
def service():
    fake = FakeService()
    yield fake
    fake.stop()


class FakeNetwork:
    def __init__(self, service):
        self.service = service
        self.answers = [ip_address(PUBLIC)]
        self.failure = None
        self.opened = []

    async def resolve(self, host, port, timeout):
        return self.answers

    async def open(self, address, target, timeout):
        self.opened.append((str(address), target))
        if self.failure is not None:
            raise self.failure
        return await asyncio.open_connection("127.0.0.1", self.service.port)


@pytest.fixture
def network(service):
    return FakeNetwork(service)


@pytest.fixture
def calls():
    return FakeCalls()


def outbound_of(network, tmp_path, **options):
    return Outbound(
        routes=tmp_path / "khong-co",
        ipv6_routes=tmp_path / "khong-co",
        resolver=network.resolve,
        opener=network.open,
        **options,
    )


@pytest.fixture
def outbound(network, tmp_path):
    return outbound_of(network, tmp_path, timeout=2)


@pytest.fixture
def client(settings, calls, scans, steps, deliveries, outbound, vault, keys, channels):
    vault.write(f"apps/{APP_NAME}/{KEY}", {"value": SECRET})
    vault.write(f"apps/{APP_NAME}/PHONG_MAY_SEARCH_KEY", {"value": "khoa-tim-kiem"})
    app = create_app(
        settings,
        calls,
        scans=scans,
        steps=steps,
        deliveries=deliveries,
        keys=keys,
        channels=channels,
    )
    app.state.outbound = outbound
    with TestClient(app) as test_client:
        yield test_client


def token_of(realm, sub="giao-vien-1", azp=APP_NAME, roles=(ROLE,)):
    access = {"roles": ["offline_access", "authenticated", *roles]}
    return realm.token(sub=sub, azp=azp, realm_access=access)


@pytest.fixture
def teacher(realm):
    return {"Authorization": f"Bearer {token_of(realm)}"}


def fields_of(row, **fields):
    return {name: row[name] for name in fields} == fields


def ask(client, headers, path=CHAT, method="POST", **options):
    if method in {"POST", "PUT", "PATCH"} and "content" not in options:
        options.setdefault("json", {"model": "mo-hinh", "stream": True})
    return client.request(method, path, headers=headers, **options)


@pytest.mark.parametrize(
    ("path", "valid"),
    [
        ("/", True),
        ("/chat/completions", True),
        ("/models/", True),
        ("/.well-known/tai-lieu", True),
        ("/~nguoi-dung/v1.2", True),
        ("", False),
        ("chat", False),
        ("//chat", False),
        ("/a/./b", False),
        ("/a/../b", False),
        ("/..", False),
        ("/a b", False),
        ("/a%2Fb", False),
        ("/a?b", False),
        pytest.param("/tệp", False, id="chu-co-dau-False"),
    ],
)
def test_path_of_call_has_only_plain_segments(path, valid):
    assert valid_path(path) is valid


@pytest.mark.parametrize(
    ("pattern", "path", "matched"),
    [
        ("/chat/completions", "/chat/completions", True),
        ("/chat/completions", "/chat/completions/", False),
        ("/models/*", "/models/mo-hinh", True),
        ("/models/*", "/models/a/b", False),
        ("/models/*", "/models/", True),
        ("/models/**", "/models/a/b", True),
        ("/models/**", "/models/", True),
        ("/models/**", "/models", False),
        ("/v1.0/*", "/v1x0/a", False),
        ("/files/*/content", "/files/f1/content", True),
    ],
)
def test_declared_path_matches_like_glob_of_access_rules(pattern, path, matched):
    assert glob_matches(pattern, path) is matched


def test_call_must_match_method_and_path_of_one_declared_call():
    service = ExternalService.model_validate(SERVICE)

    assert declared_call(service, "POST", "/chat/completions")
    assert declared_call(service, "GET", "/models/mo-hinh/endpoints")
    assert not declared_call(service, "GET", "/chat/completions")
    assert not declared_call(service, "PUT", "/models")
    assert not declared_call(service, "GET", "/models/../files/x")
    assert not declared_call(service, "DELETE", "/files/a/b")


def test_call_without_access_token_is_refused_before_reading_body(client, calls, service):
    reply = ask(client, {})

    assert reply.status_code == 401
    assert reply.headers["WWW-Authenticate"] == "Bearer"
    assert calls.queries == []
    assert service.requests == []


def test_token_of_other_app_is_refused(client, realm, calls, service):
    headers = {"Authorization": f"Bearer {token_of(realm, azp='nghi-phep')}"}

    reply = ask(client, headers)

    assert reply.status_code == 403
    assert reply.json() == {"detail": f"Access token không được cấp cho ứng dụng {APP_NAME}"}
    assert calls.queries == []


def test_token_without_client_is_refused(client, realm, calls):
    headers = {"Authorization": f"Bearer {token_of(realm, azp=None)}"}

    assert ask(client, headers).status_code == 403


def test_app_that_is_not_installed_has_no_services(client, realm, calls, service):
    headers = {"Authorization": f"Bearer {token_of(realm, azp='nghi-phep')}"}

    reply = ask(client, headers, "/ext/nghi-phep/ai/chat/completions")

    assert reply.status_code == 404
    assert reply.json() == {"detail": "Ứng dụng nghi-phep chưa được cài đặt"}
    assert service.requests == []


def test_service_that_app_does_not_declare_is_not_found(client, teacher, service):
    reply = ask(client, teacher, f"/ext/{APP_NAME}/khac/chat/completions")

    assert reply.status_code == 404
    assert reply.json() == {"detail": f"Ứng dụng {APP_NAME} không khai báo service khac"}


def test_caller_needs_a_role_of_app(client, realm, calls, service):
    headers = {"Authorization": f"Bearer {token_of(realm, roles=('nghi-phep.quan-ly',))}"}

    reply = ask(client, headers)

    assert reply.status_code == 403
    assert reply.json() == {"detail": f"Lời gọi này cần một role của ứng dụng {APP_NAME}"}
    assert calls.rows == []
    assert service.requests == []


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/chat/completions"),
        ("POST", "/models"),
        ("PUT", "/chat/completions"),
        ("PATCH", "/chat/completions"),
        ("DELETE", "/files/a/b"),
        ("POST", "/chat/completions/"),
    ],
)
def test_call_that_is_not_declared_is_refused(client, teacher, calls, service, method, path):
    reply = ask(client, teacher, f"/ext/{APP_NAME}/ai{path}", method)

    assert reply.status_code == 403
    assert reply.json() == {"detail": f"Service ai không cho gọi {method} {path}"}
    assert calls.rows == []
    assert service.requests == []


def test_service_without_key_is_off(client, teacher, calls, service, vault):
    vault.delete(f"apps/{APP_NAME}/{KEY}")

    reply = ask(client, teacher)

    assert reply.status_code == 503
    assert reply.json() == {"detail": f"Service ai đang tắt vì chưa có khóa {KEY} trên console"}
    assert calls.rows == []
    assert service.requests == []


def test_key_of_same_name_in_other_app_is_not_used(client, teacher, service, vault):
    vault.forget(f"apps/{APP_NAME}/{KEY}")
    vault.write(f"apps/kpi/{KEY}", {"value": "khoa-cua-kpi"})

    assert ask(client, teacher).status_code == 503
    assert service.requests == []


def test_call_waits_for_openbao_that_has_not_started(client, teacher, calls, service, vault):
    vault.problem = OpenBaoUnavailableError("Không gọi được OpenBao")

    reply = ask(client, teacher)

    assert (reply.status_code, reply.json()) == (503, {"detail": NO_STORE})
    assert calls.rows == []
    assert service.requests == []


def test_key_already_read_is_used_while_openbao_is_down(client, teacher, service, vault, keys):
    ask(client, teacher)
    vault.problem = OpenBaoUnavailableError("Không gọi được OpenBao")
    keys.expire()

    assert ask(client, teacher).status_code == 200
    assert len(service.requests) == 2


def test_call_is_forwarded_with_key_and_only_headers_of_content(client, teacher, service, network):
    body = json.dumps({"model": "mo-hinh", "messages": [{"content": "Tóm tắt tháng 11"}]})
    headers = teacher | {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "Accept-Language": "vi",
        "Last-Event-ID": "7",
        "Cookie": "phien=bi-mat",
        "Origin": "https://dx.example.com",
        "X-Forwarded-For": "203.0.113.9",
        "X-Access-Token": "token-cua-nguoi-dung",
        "X-Userinfo": "thong-tin",
        "Proxy-Authorization": "Basic bi-mat",
    }

    reply = client.post(f"{CHAT}?stream=1", headers=headers, content=body.encode())

    assert reply.status_code == 200, reply.text
    [(method, path, sent, received)] = service.requests
    assert (method, path, received) == ("POST", "/api/v1/chat/completions?stream=1", body.encode())
    assert dict(sent) == {
        "host": "ai.example.com",
        "user-agent": f"SaigonOS/{__version__}",
        "accept-encoding": "identity",
        "connection": "close",
        "content-length": str(len(body.encode())),
        "accept": "text/event-stream",
        "accept-language": "vi",
        "content-type": "application/json",
        "last-event-id": "7",
        "Authorization": f"Bearer {SECRET}",
    }
    assert network.opened[0][0] == PUBLIC


def test_key_goes_in_declared_header_without_prefix(client, teacher, service):
    reply = ask(client, teacher, f"/ext/{APP_NAME}/tim-kiem/", "GET")

    assert reply.status_code == 200
    [(method, path, _, received)] = service.requests
    assert (method, path, received) == ("GET", "/", b"")
    assert service.headers()["x-api-key"] == "khoa-tim-kiem"
    assert service.headers()["host"] == "192.168.1.50:8080"
    assert "content-length" not in service.headers()
    assert "authorization" not in service.headers()


def test_empty_post_still_sends_zero_length(client, teacher, service):
    reply = client.post(CHAT, headers=teacher)

    assert reply.status_code == 200
    assert service.headers()["content-length"] == "0"


def test_reply_keeps_status_content_and_only_safe_headers(client, teacher, service):
    content = json.dumps({"id": "cmpl-1", "choices": []}).encode()
    service.plan = {
        "status": 201,
        "headers": [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Language", "vi"),
            ("Set-Cookie", "phien=cua-dich-vu"),
            ("Strict-Transport-Security", "max-age=1"),
            ("Access-Control-Allow-Origin", "*"),
            ("Location", "https://ai.example.com/khac"),
            ("Content-Security-Policy", "default-src *"),
            ("Cache-Control", "public, max-age=600"),
            ("X-Request-Id", "yc-1"),
        ],
        "chunks": [content],
    }

    reply = ask(client, teacher)

    assert reply.status_code == 201
    assert reply.content == content
    assert dict(reply.headers) == SAFE | {
        "content-type": "application/json; charset=utf-8",
        "content-language": "vi",
        "content-length": str(len(content)),
    }


def test_rate_limit_of_service_passes_through_with_retry_after(client, teacher, service):
    service.plan = {"status": 429, "headers": [("Retry-After", "30")], "chunks": [b"cham lai"]}

    reply = ask(client, teacher)

    assert reply.status_code == 429
    assert reply.headers["Retry-After"] == "30"
    assert reply.content == b"cham lai"


def test_key_refused_by_service_is_bad_gateway_not_logout(client, teacher, service, calls):
    service.plan = {"status": 401, "chunks": [b'{"error": "No auth credentials found"}']}

    reply = ask(client, teacher)

    assert reply.status_code == 502
    assert reply.json() == {
        "detail": f"Service ai từ chối khóa {KEY}. Quản trị viên cần kiểm tra khóa này trên console"
    }
    assert "WWW-Authenticate" not in reply.headers
    assert fields_of(calls.rows[0], status=502, outcome="failed")


def test_each_call_is_recorded_by_caller_with_size_and_outcome(client, teacher, calls, service):
    service.plan = {"chunked": True, "chunks": [b"data: mot\n\n", b"data: hai\n\n"]}

    reply = client.post(CHAT, headers=teacher, content=b'{"a":1}')

    assert reply.status_code == 200
    assert reply.content == b"data: mot\n\ndata: hai\n\n"
    assert calls.rows == [
        {
            "id": 1,
            "app": APP_NAME,
            "service": "ai",
            "caller": "giao-vien-1",
            "method": "POST",
            "path": "/chat/completions",
            "sent": 7,
            "started_at": 1000.0,
            "status": 200,
            "received": 22,
            "outcome": "completed",
            "writer": "giao-vien-1",
            "finisher": "giao-vien-1",
        }
    ]
    assert calls.queries[:4] == [APP, LOCK, RECENT, START]
    assert calls.locks == [f"{APP_NAME}/ai/giao-vien-1"]


def test_caller_gets_limit_calls_per_minute_then_waits(client, realm, teacher, calls, service):
    other = {"Authorization": f"Bearer {token_of(realm, sub='giao-vien-2')}"}
    replies = [ask(client, teacher).status_code for _ in range(3)]
    calls.now += 20
    refused = ask(client, teacher)
    elsewhere = ask(client, other)
    calls.now += 41
    again = ask(client, teacher)

    assert replies == [200, 200, 200]
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == "40"
    assert refused.json() == {
        "detail": "Mỗi người dùng chỉ được gọi service ai 3 lần mỗi phút. Hãy thử lại sau 40 giây"
    }
    assert elsewhere.status_code == 200
    assert again.status_code == 200
    assert len(calls.rows) == 5
    assert len(service.requests) == 5


@pytest.mark.parametrize("streamed", [False, True])
def test_body_larger_than_one_megabyte_is_refused(client, teacher, calls, service, streamed):
    content = b"a" * (BODY_LIMIT + 1)
    if streamed:
        content = iter([content[: BODY_LIMIT // 2], content[BODY_LIMIT // 2 :]])

    reply = client.post(CHAT, headers=teacher, content=content)

    assert reply.status_code == 413
    assert reply.json() == {"detail": "Nội dung của lời gọi lớn hơn 1 MB"}
    assert calls.rows == []
    assert service.requests == []


def test_body_of_exactly_one_megabyte_is_forwarded(client, teacher, service):
    reply = client.post(CHAT, headers=teacher, content=b"a" * BODY_LIMIT)

    assert reply.status_code == 200
    assert len(service.requests[0][3]) == BODY_LIMIT


def test_service_at_internal_address_is_not_called(client, teacher, calls, service, network):
    network.answers = [ip_address("10.0.0.5")]

    reply = ask(client, teacher)

    assert reply.status_code == 502
    assert reply.json()["detail"].startswith(
        "Lõi không gọi tới ai.example.com vì địa chỉ 10.0.0.5 thuộc mạng nội bộ"
    )
    assert network.opened == []
    assert (calls.rows[0]["status"], calls.rows[0]["outcome"]) == (502, "failed")


def test_service_closing_without_reply_is_bad_gateway(client, teacher, calls, service):
    service.plan = {"drop": True}

    reply = ask(client, teacher)

    assert reply.status_code == 502
    assert reply.json() == {
        "detail": "Mất kết nối tới service ai: service đóng kết nối trước khi trả lời"
    }
    assert fields_of(calls.rows[0], status=502, outcome="failed")


def test_unreachable_service_is_bad_gateway(client, teacher, calls, network):
    network.failure = ConnectionRefusedError(111, "Connection refused")

    reply = ask(client, teacher)

    assert reply.status_code == 502
    assert reply.json() == {
        "detail": f"Không kết nối được tới ai.example.com ({PUBLIC}: Connection refused)"
    }
    assert (reply.headers["cache-control"], reply.headers["x-content-type-options"]) == (
        "no-store",
        "nosniff",
    )
    assert fields_of(calls.rows[0], status=502, outcome="failed", received=0)


def test_service_that_does_not_answer_in_time_is_gateway_timeout(
    client, teacher, calls, service, network, tmp_path
):
    client.app.state.outbound = outbound_of(network, tmp_path, timeout=0.2)
    service.plan = {"hold": 2}

    reply = ask(client, teacher)

    assert reply.status_code == 504
    assert reply.json() == {"detail": "Service ai không trả lời sau 0.2 giây"}
    assert service.closed.wait(2)
    assert (calls.rows[0]["status"], calls.rows[0]["outcome"]) == (504, "failed")


def test_reply_still_reaches_browser_when_database_stops_during_call(
    client, teacher, calls, service
):
    service.plan = {"received": lambda: setattr(calls, "down", True)}

    reply = ask(client, teacher)

    assert reply.status_code == 200
    assert reply.json() == {"ok": True}
    assert len(calls.rows) == 1
    assert calls.rows[0]["outcome"] is None


def test_openapi_lists_one_operation_per_method(client):
    document = client.get("/openapi.json").json()
    operations = document["paths"]["/ext/{app}/{service}/{path}"]

    assert sorted(operations) == ["delete", "get", "patch", "post", "put"]
    assert len({operation["operationId"] for operation in operations.values()}) == 5
    assert all(operation["security"] == [{"HTTPBearer": []}] for operation in operations.values())


def relay_of(calls, outbound, record):
    service = ExternalService.model_validate(SERVICE)
    caller = caller_of({"sub": "u", "realm_access": {"roles": ["authenticated", ROLE]}})
    headers = [("host", "ai.example.com"), ("content-length", "2")]
    request = ("POST", "/api/v1/chat/completions", headers, b"{}")
    return Relay(outbound, calls, caller, record, APP_NAME, service, request)


def run(relay, disconnect_when=lambda message, sent: False):
    sent = []

    async def main():
        gone = asyncio.Event()

        async def receive():
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append((time.monotonic(), message))
            if disconnect_when(message, sent):
                gone.set()

        await relay({"type": "http"}, receive, send)

    asyncio.run(main())
    return sent


def bodies(sent):
    return [message["body"] for _, message in sent if message["type"] == "http.response.body"]


def test_each_piece_reaches_browser_before_service_sends_the_next(calls, service, outbound):
    gates = {0: threading.Event(), 1: threading.Event()}
    pieces = [b": OPENROUTER PROCESSING\n\n", b'data: {"a": 1}\n\n', b"data: [DONE]\n\n"]
    service.plan = {"chunked": True, "chunks": pieces, "gates": gates}
    seen = []

    def watch(message, sent):
        if message["type"] == "http.response.body" and message["body"]:
            seen.append((message["body"], list(service.sent)))
            gates.get(len(seen) - 1, threading.Event()).set()
        return False

    sent = run(relay_of(calls, outbound, calls.started()), watch)

    assert [body for body, _ in seen] == pieces
    assert [len(sent_by_service) for _, sent_by_service in seen] == [1, 2, 3]
    assert bodies(sent)[-1] == b""
    assert sent[-1][1]["more_body"] is False
    total = sum(map(len, pieces))
    assert fields_of(calls.rows[0], status=200, received=total, outcome="completed")


def test_browser_leaving_mid_stream_closes_call_to_service(calls, service, outbound):
    pieces = [b"data: %d\n\n" % number for number in range(200)]
    service.plan = {"chunked": True, "chunks": pieces, "pause": 0.02}

    def leave_after_second(message, sent):
        return len(bodies(sent)) == 2

    started = time.monotonic()
    sent = run(relay_of(calls, outbound, calls.started()), leave_after_second)

    assert service.closed.wait(2)
    assert time.monotonic() - started < 2
    assert len(service.sent) < len(pieces)
    assert all(message.get("more_body", True) for _, message in sent)
    assert calls.rows[0]["outcome"] == "disconnected"
    assert calls.rows[0]["status"] == 200


def test_browser_leaving_while_service_thinks_closes_call_at_once(calls, service, outbound):
    service.plan = {"hold": 3}
    record = calls.started()
    relay = relay_of(calls, outbound, record)

    async def main():
        async def receive():
            await asyncio.sleep(0.2)
            return {"type": "http.disconnect"}

        async def send(message):
            raise AssertionError("không được trả lời trình duyệt đã ngắt kết nối")

        started = time.monotonic()
        await relay({"type": "http"}, receive, send)
        return time.monotonic() - started

    elapsed = asyncio.run(main())

    assert elapsed < 1
    assert service.closed.wait(2)
    assert (calls.rows[0]["status"], calls.rows[0]["outcome"]) == (None, "disconnected")


def test_service_cutting_stream_short_leaves_reply_unfinished(calls, service, outbound):
    service.plan = {"chunked": True, "chunks": [b"data: mot\n\n"], "cut": True}

    sent = run(relay_of(calls, outbound, calls.started()))

    assert bodies(sent) == [b"data: mot\n\n"]
    assert sent[-1][1]["more_body"] is True
    assert fields_of(calls.rows[0], status=200, received=11, outcome="failed")
