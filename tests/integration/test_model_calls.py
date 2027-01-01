# SPDX-License-Identifier: Apache-2.0
import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from app_api import refresh
from console_api import Console

pytestmark = pytest.mark.integration

APP = "gop-y"
STAFF, LEAD = f"{APP}.nhan-vien", f"{APP}.quan-ly"
KEY, LOOKUP_KEY = "GOP_Y_AI_KEY", "GOP_Y_TRA_CUU_KEY"
SECRET = f"sk-thu-{secrets.token_urlsafe(16)}"
PROMPT = "Tóm tắt ý kiến sau trong một câu: {noi_dung}. Điểm: {diem}."
AI = {
    "name": "nho_ai",
    "title": "Nhờ AI tóm tắt",
    "on": {"event": "create"},
    "do": [
        {
            "kind": "call",
            "service": "ai",
            "method": "POST",
            "path": "/chat/completions",
            "json": {
                "model": "mo-hinh-thu",
                "messages": [{"role": "user", "content": PROMPT}],
                "diem": "{diem}",
                "gap": "{gap}",
            },
            "results": [
                {"field": "tom_tat", "path": "choices.0.message.content"},
                {"field": "muc_do", "path": "muc_do"},
            ],
        },
        {
            "kind": "notify",
            "to": [{"roles": [LEAD]}],
            "title": "Ý kiến mới: {tom_tat}",
            "body": "Mức độ {muc_do}",
        },
    ],
}
LOOKUP = {
    "name": "tra_cuu",
    "title": "Tra cứu đơn vị",
    "on": {"event": "change", "fields": ["ma_so"]},
    "do": [
        {
            "kind": "call",
            "service": "tra-cuu",
            "method": "GET",
            "path": "/don-vi/{ma_so}?ten={don_vi}",
            "results": [
                {"field": "don_vi", "path": "data.ten"},
                {"field": "so_nguoi", "path": "data.so_nguoi"},
                {"field": "ngay_lap", "path": "data.ngay_lap"},
                {"field": "gap", "path": "data.dang_hoat_dong"},
            ],
        }
    ],
}
MANIFEST = {
    "name": APP,
    "title": "Góp ý",
    "version": "1.0.0",
    "roles": [
        {"name": STAFF, "description": "Nhân viên"},
        {"name": LEAD, "description": "Quản lý"},
    ],
    "entities": [
        {
            "name": "y_kien",
            "title": "Ý kiến",
            "fields": [
                {"name": "noi_dung", "title": "Nội dung", "type": "long_text", "required": True},
                {"name": "diem", "title": "Điểm", "type": "number"},
                {"name": "gap", "title": "Gấp", "type": "boolean"},
                {"name": "tom_tat", "title": "Tóm tắt", "type": "text", "max_length": 60},
                {
                    "name": "muc_do",
                    "title": "Mức độ",
                    "type": "choice",
                    "choices": [
                        {"value": "thap", "title": "Thấp"},
                        {"value": "cao", "title": "Cao"},
                    ],
                },
                {"name": "ma_so", "title": "Mã số", "type": "text"},
                {"name": "don_vi", "title": "Đơn vị", "type": "text"},
                {"name": "so_nguoi", "title": "Số người", "type": "integer"},
                {"name": "ngay_lap", "title": "Ngày lập", "type": "date"},
            ],
            "access": [
                {"roles": [STAFF], "allow": ["read", "create", "update"]},
                {"roles": [LEAD], "allow": ["read"]},
            ],
            "automations": [AI, LOOKUP],
        }
    ],
}


def wait_for(condition, message, timeout=30):
    deadline = time.monotonic() + timeout
    while not (found := condition()):
        assert time.monotonic() < deadline, message
        time.sleep(0.1)
    return found


def host_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]


class Service(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("0.0.0.0", 0), Handler)
        self.requests = []
        self.replies = []

    def plan(self, *replies):
        self.requests.clear()
        self.replies[:] = replies


class Handler(BaseHTTPRequestHandler):
    def answer(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(size)) if size else None
        headers = {name.lower(): value for name, value in self.headers.items()}
        self.server.requests.append((self.command, self.path, headers, body))
        status, content, *more = self.server.replies.pop(0)
        data = content if isinstance(content, bytes) else json.dumps(content).encode()
        self.send_response(status)
        for name, value in (more[0] if more else {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = answer

    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def service():
    server = Service()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


class Desk:
    def __init__(self, stack, console, service):
        self.stack = stack
        self.console = console
        self.service = service
        self.staff = stack.new_user(role=STAFF)
        self.lead = stack.new_user(role=LEAD)

    def write(self, method, body, row=None):
        query = f"?id=eq.{row}" if row else ""
        reply = self.stack.call(
            method,
            f"{self.stack.url}/apps/{APP}/api/y_kien{query}",
            token=self.stack.app_token(self.staff, APP),
            body=body,
            headers={"Prefer": "return=representation"},
        )
        assert reply.status in (200, 201), reply.body
        return json.loads(reply.body)[0]["id"]

    def add(self, **fields):
        return self.write("POST", {"noi_dung": "Máy chiếu phòng 2 bị mờ", **fields})

    def values(self, row, *names):
        columns = ", ".join(names)
        [found] = self.stack.sql(f"SELECT {columns} FROM gop_y.y_kien WHERE id = {row}")
        return found

    def run(self, row, automation="nho_ai"):
        [found] = self.stack.sql(
            "SELECT id, status, coalesce(error, '') FROM core.automation_runs "
            f"WHERE app = '{APP}' AND automation = '{automation}' AND row_id = {row} "
            "ORDER BY id DESC LIMIT 1"
        )
        return found

    def finished(self, row, status, automation="nho_ai"):
        return wait_for(
            lambda: (found := self.run(row, automation))[1] == status and found,
            f"Lần chạy của dòng {row} chưa tới {status}",
        )

    def set_key(self, name, value):
        reply = self.console.call("PUT", f"keys/apps/{APP}/{name}", {"value": value})
        assert reply.status == 204, reply.body


@pytest.fixture(scope="module")
def desk(stack, service, tmp_path_factory):
    host = host_address()
    with (stack.home / ".env").open("a", encoding="utf-8") as env:
        env.write(f"SAIGONOS_SERVICE_NETWORKS={host}/32\n")
    started = stack.up()
    assert started.returncode == 0, started.stderr
    address = f"http://{host}:{service.server_port}"
    services = [
        {
            "name": "ai",
            "url": f"{address}/v1",
            "key": KEY,
            "header": "Authorization",
            "prefix": "Bearer ",
            "calls": [{"method": "POST", "path": "/chat/completions"}],
            "limit": 600,
        },
        {
            "name": "tra-cuu",
            "url": address,
            "key": LOOKUP_KEY,
            "header": "X-Api-Key",
            "calls": [{"method": "GET", "path": "/don-vi/*"}],
            "limit": 600,
        },
    ]
    folder = tmp_path_factory.mktemp("ung-dung") / APP
    folder.mkdir()
    text = json.dumps(MANIFEST | {"services": services}, ensure_ascii=False)
    (folder / "saigonos-app.json").write_text(text, encoding="utf-8")
    applied = stack.saigonos("apply", str(folder))
    assert applied.returncode == 0, applied.stdout + applied.stderr
    desk = Desk(stack, Console(stack), service)
    refresh(stack)
    desk.set_key(KEY, SECRET)
    desk.set_key(LOOKUP_KEY, "khoa-tra-cuu")
    return desk


def answer(text="Máy chiếu mờ, cần sửa", level="Cao"):
    return {"choices": [{"message": {"content": text}}], "muc_do": level}


def test_answer_of_service_is_written_and_next_step_uses_it(desk):
    desk.service.plan((200, answer()))

    row = desk.add(noi_dung='Máy chiếu "phòng 2"\nbị mờ', diem=1234.5, gap=True)
    desk.finished(row, "done")

    assert desk.values(row, "tom_tat", "muc_do") == ["Máy chiếu mờ, cần sửa", "cao"]
    [(method, path, headers, body)] = desk.service.requests
    assert (method, path) == ("POST", "/v1/chat/completions")
    assert headers["authorization"] == f"Bearer {SECRET}"
    assert headers["content-type"] == "application/json"
    said = body["messages"][0]["content"]
    assert said == 'Tóm tắt ý kiến sau trong một câu: Máy chiếu "phòng 2"\nbị mờ. Điểm: 1.234,5.'
    assert (body["diem"], body["gap"]) == (1234.5, True)
    told = desk.stack.sql(
        "SELECT title, body FROM core.notifications "
        f"WHERE recipient = '{desk.lead.id}' ORDER BY id DESC LIMIT 1"
    )
    assert told == [["Ý kiến mới: Máy chiếu mờ, cần sửa", "Mức độ Cao"]]


def test_user_saves_without_waiting_for_service(desk):
    desk.service.plan((200, answer()))
    started = time.monotonic()

    row = desk.add()

    assert time.monotonic() - started < 5
    desk.finished(row, "done")
    [[caller, status, outcome]] = desk.stack.sql(
        f"SELECT caller, status, outcome FROM core.external_calls WHERE app = '{APP}' "
        "ORDER BY id DESC LIMIT 1"
    )
    assert (caller, status, outcome) == ("automation", "200", "completed")
    assert desk.stack.sql("SELECT count(*) FROM core.automation_calls") == [["0"]]


def test_lookup_fills_number_date_and_yes_no(desk):
    desk.service.plan((200, answer()))
    row = desk.add(don_vi="Khoa A & B")
    desk.finished(row, "done")
    found = {"ten": "Khoa Công nghệ", "so_nguoi": "42", "ngay_lap": "05/09/2020"}
    desk.service.plan((200, {"data": found | {"dang_hoat_dong": True}}))

    desk.write("PATCH", {"ma_so": "CN 01/A"}, row)
    desk.finished(row, "done", "tra_cuu")

    values = desk.values(row, "don_vi", "so_nguoi", "ngay_lap", "gap")
    assert values == ["Khoa Công nghệ", "42", "2020-09-05", "t"]
    [(method, path, headers, body)] = desk.service.requests
    assert (method, path) == ("GET", "/don-vi/CN%2001%2FA?ten=Khoa%20A%20%26%20B")
    assert (headers["x-api-key"], body) == ("khoa-tra-cuu", None)


def test_busy_service_is_called_again(desk):
    desk.service.plan((429, {"error": "chậm lại"}, {"Retry-After": "1"}), (200, answer("Lần hai")))

    row = desk.add()
    desk.finished(row, "done")

    assert len(desk.service.requests) == 2
    assert desk.values(row, "tom_tat") == ["Lần hai"]


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ((400, {"error": "sai mô hình"}), "Service ai trả về mã 400"),
        ((401, {"error": "khóa sai"}), f"Service ai từ chối khóa {KEY}"),
        ((200, b"khong phai json"), "Service không trả về JSON"),
        ((200, {"choices": []}), "Nội dung trả về không có choices.0.message.content"),
        ((200, answer(level="Rất cao")), 'Giá trị "Rất cao" ở muc_do không đưa vào trường Mức độ'),
    ],
    ids=["tu-choi", "khoa-sai", "khong-phai-json", "thieu-ket-qua", "ngoai-danh-sach"],
)
def test_wrong_answer_is_in_log_and_run_can_be_started_again(desk, reply, error):
    desk.service.plan(reply)
    row = desk.add()
    run, _, said = desk.finished(row, "failed")
    assert said.startswith(error)
    assert desk.values(row, "tom_tat", "muc_do") == ["", ""]
    desk.service.plan((200, answer("Chạy lại")))

    retried = desk.console.call("POST", f"apps/{APP}/automation-runs/retry", {"run": int(run)})

    assert retried.status == 202, retried.body
    desk.finished(row, "done")
    assert desk.values(row, "tom_tat") == ["Chạy lại"]


def test_call_waits_for_key(desk):
    desk.service.plan((200, answer("Có khóa")))
    path = f"keys/apps/{APP}/{KEY}"
    assert desk.console.call("DELETE", path).status == 204
    row = desk.add()
    run, _, said = desk.finished(row, "failed")
    assert said == f"Service ai chưa có khóa {KEY}. Khóa được nhập trên console"
    assert desk.service.requests == []

    desk.set_key(KEY, SECRET)
    desk.console.call("POST", f"apps/{APP}/automation-runs/retry", {"run": int(run)})

    desk.finished(row, "done")
    assert desk.values(row, "tom_tat") == ["Có khóa"]


def test_long_answer_is_cut_to_length_of_field(desk):
    desk.service.plan((200, answer("Rất dài. " * 30)))

    row = desk.add()
    desk.finished(row, "done")

    [text] = desk.values(row, "length(tom_tat)")
    assert int(text) == 60


def test_row_deleted_while_service_answers_ends_the_run(desk):
    desk.service.plan((429, {}, {"Retry-After": "2"}), (200, answer()))
    row = desk.add()
    wait_for(lambda: desk.service.requests, "Service chưa được gọi")
    desk.stack.sql(f"DELETE FROM gop_y.y_kien WHERE id = {row}")

    desk.finished(row, "done")


def test_service_that_automation_uses_must_be_declared(desk, tmp_path):
    folder = tmp_path / APP
    folder.mkdir()
    (folder / "saigonos-app.json").write_text(
        json.dumps(MANIFEST, ensure_ascii=False), encoding="utf-8"
    )

    checked = desk.stack.saigonos("apply", "--check", str(folder))

    assert checked.returncode == 1
    assert "Ứng dụng chưa khai báo service ai." in checked.stdout + checked.stderr
