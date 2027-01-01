# SPDX-License-Identifier: Apache-2.0
import base64
import hashlib
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from console_api import Console

pytestmark = pytest.mark.integration

APP = "tro-ly"
ROLE = f"{APP}.nguoi-dung"
KEY = "TRO_LY_AI_KEY"
STREAM_SECONDS = 30
LONG_WAIT = 70
WAF_TOO_BIG = "Nội dung của lời gọi lớn hơn 1 MB nên tường lửa ứng dụng web không kiểm tra được."
CHAT = f"/core/ext/{APP}/ai/chat/completions"
INTERNAL = "Dải mạng nội bộ phải được khai trong SAIGONOS_SERVICE_NETWORKS"


def wait_for(condition, message, timeout=30):
    deadline = time.monotonic() + timeout
    while not (value := condition()):
        assert time.monotonic() < deadline, message
        time.sleep(0.2)
    return value


def host_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]


class FakeAi:
    def __init__(self):
        self.requests = []
        self.closed = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                fake.record(self, b"")
                parts = urlsplit(self.path)
                if parts.path == "/v1/cham":
                    seconds = int(parse_qs(parts.query)["giay"][0])
                    time.sleep(seconds)
                    self.reply(200, {"cho": seconds})
                elif parts.path == "/v1/models":
                    self.reply(200, {"data": [{"id": "mo-hinh-thu"}]})
                else:
                    self.reply(404, {"error": "khong co"})

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                fake.record(self, body)
                request = json.loads(body)
                if not request.get("stream"):
                    digest = hashlib.sha256(body).hexdigest()
                    self.reply(200, {"nhan": len(body), "sha256": digest})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                self.close_connection = True
                try:
                    for _ in range(request.get("giay", 0)):
                        self.chunk(b": OPENROUTER PROCESSING\n\n")
                        time.sleep(1)
                    for word in ("Xin", " chào", "!"):
                        content = json.dumps({"choices": [{"delta": {"content": word}}]})
                        self.chunk(f"data: {content}\n\n".encode())
                    self.chunk(b"data: [DONE]\n\n")
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                except OSError:
                    fake.closed.append(time.monotonic())

            def chunk(self, data):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                self.wfile.flush()

            def reply(self, status, data):
                content = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Set-Cookie", "phien=cua-ben-ngoai")
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, format, *args):
                pass

        self.server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def record(self, handler, body):
        headers = {name.lower(): value for name, value in handler.headers.items()}
        self.requests.append((handler.command, handler.path, headers, body))

    def paths(self):
        return [path for _, path, _, _ in self.requests]


@pytest.fixture(scope="module")
def ai():
    fake = FakeAi()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def manifest_of(base, core_address):
    service = {"key": KEY, "header": "Authorization", "prefix": "Bearer "}
    return {
        "name": APP,
        "title": "Trợ lý thử",
        "version": "0.1.0",
        "roles": [{"name": ROLE, "description": "Người dùng trợ lý"}],
        "services": [
            service
            | {
                "name": "ai",
                "url": f"{base}/v1",
                "calls": [
                    {"method": "POST", "path": "/chat/completions"},
                    {"method": "GET", "path": "/models"},
                    {"method": "GET", "path": "/cham"},
                ],
                "limit": 30,
            },
            service
            | {
                "name": "dem",
                "url": f"{base}/v1",
                "calls": [{"method": "GET", "path": "/models"}],
                "limit": 2,
            },
            {
                "name": "tat",
                "url": f"{base}/v1",
                "key": "TRO_LY_TAT_KEY",
                "header": "X-Api-Key",
                "calls": [{"method": "GET", "path": "/models"}],
            },
            service
            | {
                "name": "noi-bo",
                "url": f"http://{core_address}:2379",
                "calls": [{"method": "GET", "path": "/version"}],
            },
        ],
    }


def append_env(stack, **values):
    with (stack.home / ".env").open("a", encoding="utf-8") as env:
        env.writelines(f"{name}={value}\n" for name, value in values.items())


@pytest.fixture(scope="module")
def assistant(caddy_stack, ai, tmp_path_factory):
    host = host_address()
    assert not ipaddress.ip_address(host).is_global, host
    etcd = caddy_stack.inspect(
        caddy_stack.container("etcd"), "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"
    )
    folder = tmp_path_factory.mktemp("ung-dung") / APP
    folder.mkdir()
    manifest = manifest_of(f"http://{host}:{ai.port}", etcd)
    (folder / "saigonos-app.json").write_text(json.dumps(manifest, ensure_ascii=False), "utf-8")
    applied = caddy_stack.saigonos("apply", str(folder))
    assert applied.returncode == 0, applied.stdout + applied.stderr
    secret = f"sk-thu-{secrets.token_urlsafe(24)}"
    append_env(caddy_stack, **{KEY: secret})
    started = caddy_stack.up()
    assert started.returncode == 0, started.stderr
    user = caddy_stack.new_user(role=ROLE)
    return {"host": host, "etcd": etcd, "secret": secret, "user": user}


@pytest.fixture(scope="module")
def listed(caddy_stack, assistant):
    subnet = caddy_stack.run_docker(
        "network",
        "inspect",
        caddy_stack.network("default"),
        "--format",
        "{{(index .IPAM.Config 0).Subnet}}",
    ).stdout.strip()
    networks = f"{assistant['host']}/32,{subnet}"
    append_env(caddy_stack, SAIGONOS_SERVICE_NETWORKS=networks)
    started = caddy_stack.up()
    assert started.returncode == 0, started.stderr
    return assistant | {
        "networks": networks,
        "token": caddy_stack.app_token(assistant["user"], APP),
    }


def call(stack, method, path, token=None, **options):
    return stack.call(method, f"{stack.url}{path}", token=token, **options)


def detail(reply):
    return reply.status, json.loads(reply.body)["detail"]


def test_service_in_local_network_is_refused_until_its_network_is_listed(
    caddy_stack, assistant, ai
):
    token = caddy_stack.app_token(assistant["user"], APP)

    reply = call(caddy_stack, "GET", f"/core/ext/{APP}/ai/models", token)

    host = assistant["host"]
    assert detail(reply) == (
        502,
        f"Lõi không gọi tới {host} vì địa chỉ {host} thuộc mạng nội bộ. {INTERNAL}",
    )
    assert ai.requests == []


def test_call_without_token_of_logged_in_user_is_refused(caddy_stack, listed, ai):
    before = len(ai.requests)

    reply = call(caddy_stack, "POST", CHAT, body={"model": "mo-hinh-thu"})

    assert reply.status == 401
    assert len(ai.requests) == before


def test_token_of_other_client_and_caller_without_role_are_refused(caddy_stack, listed, ai):
    other_client = caddy_stack.token(listed["user"])
    stranger = caddy_stack.app_token(caddy_stack.new_user(), APP)
    before = len(ai.requests)

    replies = [
        call(caddy_stack, "GET", f"/core/ext/{APP}/ai/models", token)
        for token in (other_client, stranger)
    ]

    assert [detail(reply) for reply in replies] == [
        (403, f"Access token không được cấp cho ứng dụng {APP}"),
        (403, f"Lời gọi này cần một role của ứng dụng {APP}"),
    ]
    assert len(ai.requests) == before


def test_call_that_is_not_declared_is_refused(caddy_stack, listed, ai):
    replies = [
        call(caddy_stack, "GET", f"/core/ext/{APP}/ai/admin", listed["token"]),
        call(caddy_stack, "DELETE", f"/core/ext/{APP}/ai/models", listed["token"]),
    ]

    assert [detail(reply) for reply in replies] == [
        (403, "Service ai không cho gọi GET /admin"),
        (403, "Service ai không cho gọi DELETE /models"),
    ]
    assert "/v1/admin" not in ai.paths()


def test_service_without_key_is_off(caddy_stack, listed):
    reply = call(caddy_stack, "GET", f"/core/ext/{APP}/tat/models", listed["token"])

    assert detail(reply) == (
        503,
        "Service tat đang tắt vì chưa có khóa TRO_LY_TAT_KEY trên console",
    )


def test_network_of_core_stays_closed_even_when_listed(caddy_stack, listed):
    etcd = listed["etcd"]

    reply = call(caddy_stack, "GET", f"/core/ext/{APP}/noi-bo/version", listed["token"])

    assert detail(reply) == (
        502,
        f"Lõi không gọi tới {etcd} vì địa chỉ {etcd} là địa chỉ loopback, link-local, "
        "multicast, địa chỉ dành riêng hoặc thuộc mạng của các service lõi",
    )


def test_caller_gets_limit_of_service_per_minute(caddy_stack, listed):
    replies = [
        call(caddy_stack, "GET", f"/core/ext/{APP}/dem/models", listed["token"]) for _ in range(3)
    ]

    assert [reply.status for reply in replies] == [200, 200, 429]
    assert 1 <= int(replies[2].headers["Retry-After"]) <= 60
    assert json.loads(replies[2].body)["detail"].startswith(
        "Mỗi người dùng chỉ được gọi service dem 2 lần mỗi phút."
    )


def test_reply_carries_no_key_and_only_safe_headers(caddy_stack, listed, ai):
    reply = call(caddy_stack, "GET", f"/core/ext/{APP}/ai/models", listed["token"])

    _, _, sent, _ = ai.requests[-1]
    assert reply.status == 200
    assert json.loads(reply.body) == {"data": [{"id": "mo-hinh-thu"}]}
    assert sent["authorization"] == f"Bearer {listed['secret']}"
    assert listed["token"] not in json.dumps(sent)
    assert "cookie" not in sent
    assert reply.headers["Content-Security-Policy"] == "sandbox"
    assert reply.headers["X-Content-Type-Options"] == "nosniff"
    assert "Set-Cookie" not in reply.headers
    assert "X-Accel-Buffering" not in reply.headers
    assert listed["secret"] not in str(reply.headers) + reply.body.decode()


def read_stream(connection, response, stop=None):
    pieces = []
    while data := response.read1(65536):
        pieces.append((time.monotonic(), data))
        if stop is not None and len(pieces) >= stop:
            break
    return pieces


def latest_call(stack):
    def finished():
        [row] = stack.sql(
            "SELECT path, status, outcome, received FROM core.external_calls "
            "ORDER BY id DESC LIMIT 1"
        )
        return row if row[2] else None

    return wait_for(finished, "lõi chưa ghi kết quả của lời gọi")


def open_stream(stack, token, seconds):
    parts = urlsplit(stack.url)
    connection = HTTPSConnection(parts.hostname, parts.port, timeout=120, context=stack.context)
    body = json.dumps({"model": "mo-hinh-thu", "stream": True, "giay": seconds})
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    sent = time.monotonic()
    connection.request("POST", CHAT, body=body, headers=headers)
    return connection, connection.getresponse(), sent


def test_stream_of_thirty_seconds_reaches_browser_piece_by_piece(caddy_stack, listed):
    connection, response, sent = open_stream(caddy_stack, listed["token"], STREAM_SECONDS)
    try:
        pieces = read_stream(connection, response)
    finally:
        connection.close()

    text = b"".join(data for _, data in pieces).decode()
    assert response.status == 200
    assert response.headers["Content-Type"] == "text/event-stream"
    assert pieces[0][0] - sent < 5
    assert pieces[-1][0] - sent >= STREAM_SECONDS
    assert len(pieces) >= STREAM_SECONDS * 2 // 3
    assert text.count(": OPENROUTER PROCESSING\n\n") == STREAM_SECONDS
    assert text.endswith("data: [DONE]\n\n")
    assert '"content": " ch\\u00e0o"' in text
    assert latest_call(caddy_stack) == [
        "/chat/completions",
        "200",
        "completed",
        str(len(text.encode())),
    ]


def test_browser_leaving_mid_stream_closes_call_to_service(caddy_stack, listed, ai):
    connection, response, _ = open_stream(caddy_stack, listed["token"], 60)
    read_stream(connection, response, stop=3)
    connection.sock.shutdown(socket.SHUT_RDWR)
    connection.close()
    left = time.monotonic()

    closed = wait_for(lambda: ai.closed, "service giả chưa thấy kết nối bị đóng", timeout=20)

    assert closed[0] - left < 10
    assert latest_call(caddy_stack)[:3] == ["/chat/completions", "200", "disconnected"]


def long_conversation():
    rows = [
        {
            "ma": f"CC-{number % 30 + 1:02d}",
            "viec": f"Soạn công văn số {number}/UBND-VP ngày {number % 28 + 1:02d}/11/2026 "
            "về việc tổng hợp báo cáo tình hình thực hiện nhiệm vụ tháng 11",
            "han": "2026-11-20",
            "xong": "2026-11-22",
            "lam_lai": number % 3,
            "ghi_chu": "Trễ 2 ngày do chờ số liệu của phòng Kế hoạch (đã có xác nhận).",
        }
        for number in range(1, 2900)
    ]
    table = "\n".join(
        f"| {index} | CC-{index:02d} | Báo cáo tình hình thực hiện nhiệm vụ | {70 + index % 25} |"
        for index in range(1, 31)
    )
    tool = {
        "type": "function",
        "function": {
            "name": "doc_viec_trong_thang",
            "description": "Đọc danh sách việc của một công chức trong một tháng.",
            "parameters": {
                "type": "object",
                "properties": {"ma": {"type": "string"}, "thang": {"type": "string"}},
                "required": ["ma", "thang"],
            },
        },
    }
    return {
        "model": "mo-hinh-thu",
        "tools": [tool],
        "messages": [
            {
                "role": "system",
                "content": "Bạn là trợ lý chấm KPI theo Nghị định 335/2025/NĐ-CP. Chỉ dùng dữ "
                "liệu được cung cấp, trả lời bằng tiếng Việt và dẫn từng dòng việc.",
            },
            {
                "role": "user",
                "content": "Dữ liệu tháng 11/2026:\n" + json.dumps(rows, ensure_ascii=False),
            },
            {
                "role": "assistant",
                "content": "| STT | Mã | Sản phẩm | Điểm |\n|---|---|---|---|\n" + table,
            },
            {
                "role": "user",
                "content": "Vì sao tháng này tôi được 78 điểm? Liệt kê việc trễ hạn (> 0 ngày), "
                "việc phải làm lại và tỷ lệ % hoàn thành.",
            },
        ],
    }


def test_long_conversation_passes_waf_unchanged(caddy_stack, listed):
    body = json.dumps(long_conversation(), ensure_ascii=False).encode()
    assert 800_000 < len(body) < 1_048_576

    reply = call(
        caddy_stack,
        "POST",
        CHAT,
        listed["token"],
        content=body,
        headers={"Content-Type": "application/json"},
    )

    assert reply.status == 200, reply.body[:500]
    assert json.loads(reply.body) == {"nhan": len(body), "sha256": hashlib.sha256(body).hexdigest()}


def test_image_in_body_reaches_service_unchanged(caddy_stack, listed):
    image = base64.b64encode(b"\xff\xd8\xff\xe0" + secrets.token_bytes(200_000)).decode()
    content = [
        {"type": "text", "text": "Ảnh chụp giấy mời:"},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}},
    ]
    message = {"model": "mo-hinh-thu", "messages": [{"role": "user", "content": content}]}
    body = json.dumps(message, ensure_ascii=False).encode()

    reply = call(
        caddy_stack,
        "POST",
        CHAT,
        listed["token"],
        content=body,
        headers={"Content-Type": "application/json"},
    )

    assert reply.status == 200, reply.body[:500]
    assert json.loads(reply.body) == {"nhan": len(body), "sha256": hashlib.sha256(body).hexdigest()}


def test_body_larger_than_waf_checks_is_refused(caddy_stack, listed):
    reply = call(caddy_stack, "POST", CHAT, listed["token"], body={"noi_dung": "a" * 1_100_000})

    assert (reply.status, json.loads(reply.body)["message"]) == (413, WAF_TOO_BIG)


def test_reply_after_seventy_seconds_still_reaches_browser(caddy_stack, listed):
    started = time.monotonic()

    reply = call(
        caddy_stack,
        "GET",
        f"/core/ext/{APP}/ai/cham?giay={LONG_WAIT}",
        listed["token"],
        timeout=150,
    )

    assert reply.status == 200, reply.body
    assert json.loads(reply.body) == {"cho": LONG_WAIT}
    assert time.monotonic() - started >= LONG_WAIT


def sent_key(stack, listed, ai):
    token = stack.app_token(listed["user"], APP)
    reply = call(stack, "POST", CHAT, token, body={"messages": []})
    assert reply.status == 200, reply.body
    return ai.requests[-1][2]["authorization"]


def test_key_changed_on_console_is_used_by_next_call_and_old_one_comes_back(
    caddy_stack, listed, ai
):
    console = Console(caddy_stack)
    path = f"apps/{APP}/{KEY}"
    fresh = f"sk-moi-{secrets.token_urlsafe(24)}"

    saved = console.call("PUT", f"keys/{path}", {"value": fresh})
    assert saved.status == 204, saved.body
    assert sent_key(caddy_stack, listed, ai) == f"Bearer {fresh}"

    shown = console.call("GET", "keys")
    versions = console.json("GET", f"keys/history/{path}")
    assert fresh.encode() not in shown.body
    assert [(item["version"], item["current"], item["action"]) for item in versions] == [
        (2, True, "set"),
        (1, False, "import"),
    ]
    [service] = [item for item in json.loads(shown.body)["services"] if item["service"] == "ai"]
    assert (service["ready"], service["last_status"]) == (True, 200)
    assert console.call("POST", f"keys/reuse/{path}", {"version": 1}).status == 204
    assert sent_key(caddy_stack, listed, ai) == f"Bearer {listed['secret']}"


def test_other_user_cannot_reach_keys(caddy_stack, listed):
    for token in (None, listed["token"]):
        reply = call(caddy_stack, "GET", "/console/api/keys", token)
        assert reply.status in (401, 403), reply.body


def test_moved_key_is_no_longer_in_env_or_container_settings(caddy_stack, listed):
    settings = caddy_stack.inspect(caddy_stack.container("core"), "{{json .Config.Env}}")

    assert KEY not in caddy_stack.env
    assert listed["secret"] not in settings
    store = caddy_stack.compose_result(
        "run", "--rm", "-T", "backup", "-C", "/openbao", "-cf", "-", "."
    )
    assert store.returncode == 0
    assert listed["secret"] not in store.stdout


def test_key_stays_out_of_audit_log_and_logs(caddy_stack, listed):
    secret = listed["secret"]
    [[audited]] = caddy_stack.sql(
        "SELECT count(*) FROM core.audit_log WHERE table_name = 'external_calls'"
    )
    [[leaked]] = caddy_stack.sql(
        "SELECT count(*) FROM core.audit_log "
        f"WHERE strpos(concat(old_row::text, new_row::text), '{secret}') > 0"
    )

    assert int(audited) > 0
    assert leaked == "0"
    assert secret not in caddy_stack.logs("core") + caddy_stack.logs("apisix")


def test_doctor_reports_services_and_listed_networks(caddy_stack, listed):
    result = caddy_stack.saigonos("doctor")

    networks = re.escape(listed["networks"].replace(",", ", "))
    assert result.returncode == 0, result.stdout
    assert re.search(rf"BÌNH THƯỜNG +Service {APP}/ai +đang bật\n", result.stdout)
    assert re.search(
        rf"BÌNH THƯỜNG +Service {APP}/tat +đang tắt vì chưa có khóa TRO_LY_TAT_KEY\. Khóa",
        result.stdout,
    )
    assert re.search(
        rf"BÌNH THƯỜNG +Dải mạng của service bên ngoài +cho gọi tới {networks}\n", result.stdout
    )
