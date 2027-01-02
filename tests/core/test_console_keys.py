# SPDX-License-Identifier: Apache-2.0
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from saigonos_core import console_keys as module
from saigonos_core.keystore import EMAIL, LOCK, RECORD, TELEGRAM
from saigonos_core.main import create_app
from saigonos_core.openbao import OpenBaoUnavailableError
from saigonos_core.outcome import FAILED, SENT, Outcome
from saigonos_core.rotation import KEYS as PASSWORDS
from saigonos_core.telegram import TelegramError

KEYS = "/console/api/keys"
APP_KEY = "apps/phong-may/PHONG_MAY_AI_KEY"
TOKEN = "123456789:AAH-token"
NOW = datetime(2027, 1, 2, 3, 30, tzinfo=UTC)
BOT = {"bot_token": TOKEN, "chat_id": "-100123", "topic_id": "7", "receive": True}
MAIL = {
    "host": "smtp.example.com",
    "port": "465",
    "security": "tls",
    "username": "thong-bao@example.com",
    "password": "mat-khau",
    "sender": "thong-bao@example.com",
    "name": "Phòng Kỹ thuật",
}
SERVICE = {
    "app": "phong-may",
    "title": "Phòng máy",
    "service": "ai",
    "url": "https://api.example.com/v1",
    "key": "PHONG_MAY_AI_KEY",
    "status": 200,
    "outcome": "completed",
    "started_at": NOW,
}


class FakeConsole:
    def __init__(self):
        self.services = [SERVICE]
        self.rows = []
        self.rotation = {"every_days": None, "rotated_at": NOW}
        self.rotation |= {"failed_job": None, "failed_at": None}

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def service_session(self, caller):
        yield self

    async def fetch(self, query, *values):
        if query == module.SERVICES:
            return self.services
        if query == module.LATEST:
            latest = {row["path"]: row for row in self.rows}
            return list(latest.values())
        assert query == module.AUTHORS
        found = [row for row in self.rows if row["path"] == values[0] and row["action"] != "delete"]
        return list({row["version"]: row for row in found}.values())

    async def fetchrow(self, query):
        assert query == module.ROTATION
        return self.rotation

    async def fetchval(self, query, *values):
        assert query == module.DECLARED
        return any((row["app"], row["key"]) == values for row in self.services)

    async def execute(self, query, *values):
        if query == LOCK:
            return
        if query == module.SET_SCHEDULE:
            self.rotation["every_days"] = values[0]
            return
        assert query == RECORD
        names = ("path", "version", "action", "changed_by", "changed_name")
        self.rows.append(dict(zip(names, values, strict=True)) | {"changed_at": NOW})


@pytest.fixture
def database():
    return FakeConsole()


@pytest.fixture
def client(settings, database, scans, steps, deliveries, keys, channels):
    app = create_app(
        settings,
        database,
        scans=scans,
        steps=steps,
        deliveries=deliveries,
        keys=keys,
        channels=channels,
    )
    with TestClient(app) as client:
        yield client


@pytest.fixture
def admin(realm):
    token = realm.token(
        azp="console",
        amr=["pwd", "otp"],
        realm_access={"roles": ["authenticated", "admin"]},
        family_name="Trần",
        given_name="Quản Trị",
        email="quan-tri@example.com",
    )
    return {"Authorization": f"Bearer {token}"}


CALLS = [
    ("GET", ""),
    ("PUT", "/apps/phong-may/PHONG_MAY_AI_KEY"),
    ("PUT", "/telegram"),
    ("PUT", "/email"),
    ("PUT", "/rotation"),
    ("POST", "/telegram/test"),
    ("POST", "/email/test"),
    ("GET", f"/history/{APP_KEY}"),
    ("POST", f"/reuse/{APP_KEY}"),
    ("DELETE", f"/{APP_KEY}"),
]


@pytest.mark.parametrize(("method", "path"), CALLS)
def test_call_needs_admin_signed_in_to_console_with_otp(client, realm, vault, method, path):
    url = f"{KEYS}{path}"
    token = realm.token(
        azp="console", amr=["pwd"], realm_access={"roles": ["authenticated", "admin"]}
    )

    assert client.request(method, url).status_code == 401
    reply = client.request(method, url, headers={"Authorization": f"Bearer {token}"})
    assert reply.status_code == 403
    assert vault.stored == {}


def read(client, admin):
    reply = client.get(KEYS, headers=admin)
    assert reply.status_code == 200
    return reply.json()


def test_new_system_lists_declared_keys_and_empty_channels(client, admin):
    found = read(client, admin)

    assert found["services"] == [
        {
            "app": "phong-may",
            "title": "Phòng máy",
            "service": "ai",
            "url": "https://api.example.com/v1",
            "key": "PHONG_MAY_AI_KEY",
            "ready": False,
            "last_status": 200,
            "last_outcome": "completed",
            "last_call_at": "2027-01-02T03:30:00Z",
            "changed_at": None,
            "changed_name": None,
        }
    ]
    assert (found["telegram"]["ready"], found["telegram"]["has_token"]) == (False, False)
    assert found["telegram"]["receive"] is True
    assert (found["email"]["ready"], found["email"]["host"]) == (False, "")


def test_passwords_of_services_are_listed_without_values(client, admin, vault, database):
    vault.write("services/CORE_DOWNLOAD_KEY", {"value": "gia-tri-cu"})
    vault.write("services/CORE_DOWNLOAD_KEY", {"value": "gia-tri-moi"})
    row = {"path": "services/CORE_DOWNLOAD_KEY", "version": 2, "action": "rotate"}
    database.rows.append(row | {"changed_by": None, "changed_name": "Lịch tự đổi"})
    database.rows[0]["changed_at"] = NOW

    shown = client.get(KEYS, headers=admin)

    found = {item["name"]: item for item in shown.json()["passwords"]}
    assert list(found) == list(PASSWORDS)
    assert found["CORE_DOWNLOAD_KEY"] == {
        "name": "CORE_DOWNLOAD_KEY",
        "purpose": "Khóa ký đường dẫn tải file",
        "used_by": ["core"],
        "changed_at": "2027-01-02T02:00:00Z",
        "changed_name": "Lịch tự đổi",
    }
    assert found["POSTGRES_PASSWORD"]["changed_at"] is None
    assert shown.json()["rotation"] == {
        "every_days": None,
        "rotated_at": "2027-01-02T03:30:00Z",
        "failed_job": None,
        "failed_at": None,
    }
    assert "gia-tri" not in shown.text


def test_schedule_is_saved_and_only_listed_cycles_are_accepted(client, admin):
    assert client.put(f"{KEYS}/rotation", headers=admin, json={"every_days": 90}).is_success
    assert read(client, admin)["rotation"]["every_days"] == 90
    for wrong in (0, 45, "90"):
        reply = client.put(f"{KEYS}/rotation", headers=admin, json={"every_days": wrong})
        assert reply.status_code == 422
    assert client.put(f"{KEYS}/rotation", headers=admin, json={"every_days": None}).is_success
    assert read(client, admin)["rotation"]["every_days"] is None


def test_key_is_saved_and_never_shown_again(client, admin, vault):
    reply = client.put(f"{KEYS}/{APP_KEY}", headers=admin, json={"value": " sk-bi-mat "})

    assert reply.status_code == 204
    assert vault.read(APP_KEY).data == {"value": "sk-bi-mat"}
    shown = client.get(KEYS, headers=admin)
    [service] = shown.json()["services"]
    assert (service["ready"], service["changed_name"]) == (True, "Trần Quản Trị")
    assert "sk-bi-mat" not in shown.text


@pytest.mark.parametrize(
    "value", ["khóa có dấu", "a\nb", " ", ""], ids=["dau", "dong", "trang", "rong"]
)
def test_wrong_value_is_refused_without_repeating_it(client, admin, vault, value):
    reply = client.put(f"{KEYS}/{APP_KEY}", headers=admin, json={"value": value})

    assert reply.status_code == 422
    assert vault.stored == {}
    assert "khóa có dấu" not in reply.text


@pytest.mark.parametrize("path", ["apps/phong-may/PHONG_MAY_KHAC", "apps/kpi/PHONG_MAY_AI_KEY"])
def test_key_that_app_does_not_declare_is_refused(client, admin, vault, path):
    reply = client.put(f"{KEYS}/{path}", headers=admin, json={"value": "khoa"})

    assert reply.status_code == 404
    assert vault.stored == {}


def test_history_tells_who_changed_and_old_version_can_be_used_again(client, admin, vault):
    for value in ("mot", "hai"):
        client.put(f"{KEYS}/{APP_KEY}", headers=admin, json={"value": value})

    reply = client.post(f"{KEYS}/reuse/{APP_KEY}", headers=admin, json={"version": 1})

    assert reply.status_code == 204
    assert vault.read(APP_KEY).data == {"value": "mot"}
    versions = client.get(f"{KEYS}/history/{APP_KEY}", headers=admin)
    listed = [(item["version"], item["current"], item["action"]) for item in versions.json()]
    assert listed == [(3, True, "reuse"), (2, False, "set"), (1, False, "set")]
    assert {item["changed_name"] for item in versions.json()} == {"Trần Quản Trị"}
    assert "mot" not in versions.text


def test_removed_key_can_be_brought_back_from_history(client, admin, vault):
    client.put(f"{KEYS}/{APP_KEY}", headers=admin, json={"value": "mot"})
    client.put(f"{KEYS}/{APP_KEY}", headers=admin, json={"value": "hai"})

    assert client.delete(f"{KEYS}/{APP_KEY}", headers=admin).status_code == 204
    assert client.delete(f"{KEYS}/{APP_KEY}", headers=admin).status_code == 404

    assert read(client, admin)["services"][0]["ready"] is False
    [newest, oldest] = client.get(f"{KEYS}/history/{APP_KEY}", headers=admin).json()
    assert (newest["usable"], newest["current"], oldest["usable"]) == (False, False, True)
    gone = client.post(f"{KEYS}/reuse/{APP_KEY}", headers=admin, json={"version": 2})
    assert gone.status_code == 404
    assert client.post(f"{KEYS}/reuse/{APP_KEY}", headers=admin, json={"version": 1}).is_success
    assert vault.read(APP_KEY).data == {"value": "mot"}


@pytest.mark.parametrize(
    "path", ["services/POSTGRES_PASSWORD", "channels/khac", "apps/a/%2e%2e/b/C"]
)
def test_other_paths_of_openbao_cannot_be_reached(client, admin, path):
    assert client.get(f"{KEYS}/history/{path}", headers=admin).status_code in (404, 422)
    assert client.delete(f"{KEYS}/{path}", headers=admin).status_code in (404, 422)


def test_bot_settings_are_saved_and_token_left_empty_is_kept(client, admin, vault, channels):
    assert client.put(f"{KEYS}/telegram", headers=admin, json=BOT).status_code == 204
    changed = BOT | {"bot_token": "", "chat_id": "@nhom_ky_thuat", "topic_id": "", "receive": False}

    assert client.put(f"{KEYS}/telegram", headers=admin, json=changed).status_code == 204

    wanted = {"bot_token": TOKEN, "chat_id": "@nhom_ky_thuat", "receive": "false"}
    assert vault.read(TELEGRAM).data == wanted
    channels.receiver = SimpleNamespace(groups={(-100123, 7): "Phòng Kỹ thuật", (-5, None): "Nhóm"})
    shown = client.get(KEYS, headers=admin)
    bot = shown.json()["telegram"]
    assert (bot["ready"], bot["has_token"], bot["receive"]) == (True, True, False)
    assert bot["groups"] == [
        {"title": "Phòng Kỹ thuật", "chat_id": "-100123", "topic_id": "7"},
        {"title": "Nhóm", "chat_id": "-5", "topic_id": ""},
    ]
    assert TOKEN not in shown.text


def test_mail_settings_are_saved_and_password_left_empty_is_kept(client, admin, vault):
    assert client.put(f"{KEYS}/email", headers=admin, json=MAIL).status_code == 204
    changed = MAIL | {"password": "", "name": ""}
    assert client.put(f"{KEYS}/email", headers=admin, json=changed).status_code == 204

    wanted = {name: value for name, value in MAIL.items() if name != "name"}
    assert vault.read(EMAIL).data == wanted
    shown = client.get(KEYS, headers=admin)
    assert shown.json()["email"]["has_password"] is True
    assert "mat-khau" not in shown.text


def test_mail_without_account_drops_saved_password(client, admin, vault):
    client.put(f"{KEYS}/email", headers=admin, json=MAIL)
    changed = MAIL | {"username": "", "password": "", "security": "none", "port": ""}

    assert client.put(f"{KEYS}/email", headers=admin, json=changed).status_code == 204

    assert "password" not in vault.read(EMAIL).data


@pytest.mark.parametrize(
    ("path", "body", "detail"),
    [
        ("telegram", BOT | {"chat_id": ""}, "Cấu hình chưa đúng: thiếu mã nhóm"),
        ("telegram", {"chat_id": "-5"}, "Cấu hình chưa đúng: thiếu token của bot"),
        ("email", MAIL | {"sender": ""}, "Cấu hình chưa đúng: thiếu địa chỉ người gửi"),
        ("email", MAIL | {"password": None}, "Cấu hình chưa đúng: thiếu mật khẩu"),
    ],
    ids=["chu-de-thieu-nhom", "thieu-token", "thieu-nguoi-gui", "thieu-mat-khau"],
)
def test_wrong_channel_settings_are_refused(client, admin, vault, path, body, detail):
    reply = client.put(f"{KEYS}/{path}", headers=admin, json=body)

    assert (reply.status_code, reply.json()) == (422, {"detail": detail})
    assert vault.stored == {}


def test_bot_is_tested_with_message_to_group(client, admin, vault, monkeypatch):
    vault.write(TELEGRAM, {"bot_token": TOKEN, "chat_id": "-100123"})
    sent = []
    monkeypatch.setattr(module.telegram.Telegram, "bot_name", lambda _: "saigonos_bot")
    monkeypatch.setattr(
        module.telegram.Telegram,
        "send",
        lambda _, message: sent.append(message) or Outcome(SENT, "1"),
    )

    reply = client.post(f"{KEYS}/telegram/test", headers=admin)

    assert reply.json() == {"ok": True, "detail": "Bot @saigonos_bot đã gửi tin thử vào nhóm"}
    assert sent[0]["text"].startswith(
        "Tin thử từ SaigonOS\nQuản trị viên Trần Quản Trị gửi tin này"
    )


def test_bot_without_group_only_has_its_token_checked(client, admin, vault, monkeypatch):
    vault.write(TELEGRAM, {"bot_token": TOKEN})
    monkeypatch.setattr(module.telegram.Telegram, "bot_name", lambda _: "saigonos_bot")

    reply = client.post(f"{KEYS}/telegram/test", headers=admin).json()

    assert reply["ok"] is True
    assert "Chưa có mã nhóm" in reply["detail"]


def test_wrong_token_and_refused_message_are_told(client, admin, vault, monkeypatch):
    vault.write(TELEGRAM, {"bot_token": TOKEN, "chat_id": "-100123"})

    def refuse(_):
        raise TelegramError("Telegram trả về mã 401: Unauthorized")

    monkeypatch.setattr(module.telegram.Telegram, "bot_name", refuse)
    reply = client.post(f"{KEYS}/telegram/test", headers=admin).json()
    assert reply == {"ok": False, "detail": "Telegram trả về mã 401: Unauthorized"}

    monkeypatch.setattr(module.telegram.Telegram, "bot_name", lambda _: "saigonos_bot")
    outcome = Outcome(FAILED, "Telegram trả về mã 400: chat not found")
    monkeypatch.setattr(module.telegram.Telegram, "send", lambda *_: outcome)
    reply = client.post(f"{KEYS}/telegram/test", headers=admin).json()
    assert reply == {"ok": False, "detail": outcome.detail}


@pytest.mark.parametrize(
    "address", ["", "nguoi-khac@example.com"], ids=["cua-minh", "dia-chi-khac"]
)
def test_mail_is_tested_with_real_message(client, admin, vault, monkeypatch, address):
    vault.write(EMAIL, MAIL)
    sent = []
    monkeypatch.setattr(
        module.smtp.Smtp, "send", lambda _, message: sent.append(message) or Outcome(SENT, "1")
    )

    reply = client.post(f"{KEYS}/email/test", headers=admin, json={"address": address})

    wanted = address or "quan-tri@example.com"
    assert reply.json() == {
        "ok": True,
        "detail": f"Máy chủ SMTP đã nhận email thử gửi tới {wanted}",
    }
    assert sent[0]["To"] == wanted


def test_channel_without_settings_cannot_be_tested(client, admin):
    assert client.post(f"{KEYS}/telegram/test", headers=admin).status_code == 409
    assert client.post(f"{KEYS}/email/test", headers=admin, json={}).status_code == 409
    reply = client.post(f"{KEYS}/email/test", headers=admin, json={"address": "khong-phai"})
    assert reply.status_code == 422


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "", None),
        ("PUT", f"/{APP_KEY}", {"value": "khoa"}),
        ("GET", f"/history/{APP_KEY}", None),
        ("DELETE", f"/{APP_KEY}", None),
    ],
    ids=["xem", "nhap", "lich-su", "xoa"],
)
def test_console_tells_when_openbao_is_not_ready(client, admin, vault, method, path, body):
    vault.problem = OpenBaoUnavailableError("Không gọi được OpenBao")

    reply = client.request(method, f"{KEYS}{path}", headers=admin, json=body)

    assert (reply.status_code, reply.json()) == (503, {"detail": module.NO_STORE})
