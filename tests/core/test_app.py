# SPDX-License-Identifier: Apache-2.0
import os
import socket
from contextlib import asynccontextmanager
from dataclasses import replace
from importlib.metadata import version
from ipaddress import ip_network

import asyncpg
import pytest
from fastapi.testclient import TestClient

import saigonos_core
from saigonos_core.clamav import ClamAV
from saigonos_core.deliveries import EMAIL, TELEGRAM, TELEGRAM_PERSONAL
from saigonos_core.downloads import DownloadLinks
from saigonos_core.main import BUSY, ME, create_app
from saigonos_core.realtime import SubscriptionTokens
from saigonos_core.storage import Storage

LOGIN_NEEDED = "Lời gọi này cần access token của người dùng đã đăng nhập"


class FakeConnection:
    def __init__(self, database):
        self.database = database

    async def fetchrow(self, query):
        self.database.queries.append(query)
        return self.database.row


class FakeDatabase:
    def __init__(self):
        self.up = True
        self.refused = None
        self.state = "chưa mở"
        self.callers = []
        self.queries = []
        self.row = {"uid": "4f1b0c0e-nguoi-dung", "unit": "khoa-a", "role": "authenticated"}

    async def open(self):
        self.state = "đang mở"

    async def close(self):
        self.state = "đã đóng"

    async def available(self):
        return self.up

    @asynccontextmanager
    async def session(self, caller):
        if self.refused is not None:
            raise self.refused
        self.callers.append(caller)
        yield FakeConnection(self)


@pytest.fixture
def database():
    return FakeDatabase()


@pytest.fixture
def client(settings, database, scans, steps, deliveries):
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)
    with TestClient(app) as client:
        yield client


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_database_is_open_only_while_app_runs(settings, database, scans, steps, deliveries):
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)

    with TestClient(app):
        running = database.state

    assert (running, database.state) == ("đang mở", "đã đóng")


def test_scans_run_only_while_app_runs(settings, database, scans, steps, deliveries):
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)

    with TestClient(app) as client:
        client.get("/health")
        running = scans.state

    assert (running, scans.state) == ("đang chạy", "đã dừng")


def test_file_deletions_run_only_while_app_runs(
    settings, database, scans, steps, deliveries, deletions, monkeypatch
):
    monkeypatch.setattr("saigonos_core.main.Deletions", lambda *_: deletions)
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)

    with TestClient(app) as client:
        client.get("/health")
        running = deletions.state

    assert (running, deletions.state) == ("đang chạy", "đã dừng")


def test_steps_run_only_while_app_runs(settings, database, scans, steps, deliveries):
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)

    with TestClient(app) as client:
        client.get("/health")
        running = steps.state

    assert (running, steps.state) == ("đang chạy", "đã dừng")


def test_deliveries_run_only_while_app_runs(settings, database, scans, steps, deliveries):
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)

    with TestClient(app) as client:
        client.get("/health")
        running = [worker.state for worker in deliveries]

    assert running == ["đang chạy"] * 2
    assert [worker.state for worker in deliveries] == ["đã dừng"] * 2


def test_telegram_reader_runs_only_while_app_runs(
    settings, database, scans, steps, deliveries, telegram_reader
):
    app = create_app(
        settings,
        database,
        scans=scans,
        steps=steps,
        deliveries=deliveries,
        receiver=telegram_reader,
    )

    with TestClient(app) as client:
        client.get("/health")
        running = telegram_reader.state

    assert (running, telegram_reader.state) == ("đang chạy", "đã dừng")


def test_health_follows_database(client, database):
    healthy = client.get("/health")
    database.up = False
    broken = client.get("/health")

    assert (healthy.status_code, healthy.json()) == (200, {"status": "ok"})
    assert broken.status_code == 503
    assert broken.json() == {"detail": "Không kết nối được cơ sở dữ liệu"}


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError(),
        ConnectionRefusedError(111, "Connection refused"),
        socket.gaierror(-2, "Name or service not known"),
        asyncpg.TooManyConnectionsError("sorry, too many clients already"),
        asyncpg.CannotConnectNowError("the database system is starting up"),
        asyncpg.ConnectionDoesNotExistError("connection was closed in the middle of operation"),
    ],
    ids=[
        "het-gio",
        "bi-tu-choi",
        "khong-thay-may",
        "qua-so-ket-noi",
        "dang-khoi-dong",
        "mat-ket-noi",
    ],
)
def test_database_out_of_reach_gives_503_with_time_to_retry(client, database, realm, error):
    database.refused = error

    reply = client.get("/me", headers=bearer(realm.token()))

    assert reply.status_code == 503
    assert reply.headers["Retry-After"] == "5"
    assert reply.json() == {"detail": BUSY}


def test_other_database_errors_still_give_500(settings, database, scans, steps, deliveries, realm):
    database.refused = asyncpg.InsufficientPrivilegeError("permission denied for table x")
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)

    with TestClient(app, raise_server_exceptions=False) as client:
        reply = client.get("/me", headers=bearer(realm.token()))

    assert reply.status_code == 500


def test_me_returns_what_database_sees_for_caller(client, database, realm):
    reply = client.get("/me", headers=bearer(realm.token()))

    [caller] = database.callers
    assert reply.status_code == 200
    assert reply.json() == database.row
    assert database.queries == [ME]
    assert (caller.role, caller.claims["role"]) == ("authenticated", "authenticated")
    assert (caller.claims["sub"], caller.claims["unit"]) == (realm.subject, "khoa-a")


def test_me_accepts_user_without_unit(client, database, realm):
    database.row = database.row | {"unit": None}

    reply = client.get("/me", headers=bearer(realm.token(unit=None)))

    assert reply.status_code == 200
    assert reply.json()["unit"] is None


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Basic YWRtaW46YWRtaW4="}, bearer("")])
def test_me_needs_access_token(client, database, headers):
    reply = client.get("/me", headers=headers)

    assert reply.status_code == 401
    assert reply.json() == {"detail": LOGIN_NEEDED}
    assert reply.headers["WWW-Authenticate"] == "Bearer"
    assert database.callers == []


@pytest.mark.parametrize(
    "name",
    [
        "khong-phai-jwt",
        "sua-noi-dung",
        "khong-ky",
        "ky-hs256-bang-khoa-cong-khai",
        "ky-bang-khoa-khac",
        "kid-khong-co-trong-jwks",
    ],
)
def test_me_rejects_forged_token(client, database, realm, name):
    reply = client.get("/me", headers=bearer(realm.forged_tokens()[name]))

    assert reply.status_code == 401
    assert reply.json() == {"detail": "Access token không hợp lệ"}
    assert reply.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'
    assert database.callers == []


def test_me_rejects_expired_token(client, database, realm):
    reply = client.get("/me", headers=bearer(realm.token(exp=1)))

    assert reply.status_code == 401
    assert reply.json() == {"detail": "Access token không hợp lệ"}
    assert database.callers == []


def test_me_treats_token_without_role_authenticated_as_call_without_token(client, database, realm):
    token = realm.token(realm_access={"roles": ["offline_access"]})

    reply = client.get("/me", headers=bearer(token))

    assert reply.status_code == 401
    assert reply.json() == {"detail": LOGIN_NEEDED}
    assert database.callers == []


def test_me_answers_503_when_keys_cannot_be_fetched(client, database, realm):
    realm.stop()

    reply = client.get("/me", headers=bearer(realm.token()))

    assert reply.status_code == 503
    assert "không lấy được khóa ký của Keycloak" in reply.json()["detail"]
    assert database.callers == []


def test_openapi_document_describes_api_behind_gateway(client, settings):
    document = client.get("/openapi.json").json()

    assert document["info"]["title"] == "SaigonOS Core API"
    assert document["info"]["version"] == version("saigonos")
    assert document["servers"] == [{"url": settings.public_url}]
    assert document["components"]["securitySchemes"] == {
        "HTTPBearer": {
            "type": "http",
            "scheme": "bearer",
            "description": "Access token do Keycloak cấp",
        }
    }
    assert document["paths"]["/me"]["get"]["security"] == [{"HTTPBearer": []}]
    assert "security" not in document["paths"]["/health"]["get"]


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/"])
def test_app_serves_no_page_that_loads_scripts_from_other_sites(client, path):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/health/"), ("GET", "/me/"), ("POST", "/files/"), ("GET", "/notifications/")],
)
def test_path_with_trailing_slash_is_not_redirected_outside_gateway_prefix(client, method, path):
    reply = client.request(method, path, follow_redirects=False)

    assert reply.status_code == 404
    assert "location" not in reply.headers


def test_core_version_matches_project_version():
    assert saigonos_core.__version__ == version("saigonos")


TELEGRAM_VARIABLES = (
    "TELEGRAM_API_URL",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "TELEGRAM_TOPIC_ID",
    "TELEGRAM_RECEIVE",
)
TELEGRAM_TOKEN = "123456789:AAH-khoa_cua-bot"
SMTP_VARIABLES = (
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_SECURITY",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "SMTP_FROM_NAME",
)


@pytest.fixture
def environment(monkeypatch, settings):
    values = {
        "JWT_ISSUER": settings.issuer,
        "JWKS_URL": settings.jwks_url,
        "PUBLIC_URL": settings.public_url,
        "S3_URL": settings.storage_url,
        "S3_ACCESS_KEY": settings.storage_access_key,
        "S3_SECRET_KEY": settings.storage_secret_key,
        "MAX_FILE_SIZE": "25",
        "CLAMAV_HOST": settings.clamav_host,
        "CLAMAV_PORT": "3311",
        "DOWNLOAD_KEY": "khoa-khac",
        "OPERATON_URL": "http://may-khac:8080/operaton/engine-rest",
        "OPERATON_PASSWORD": "mat-khau-khac",
        "SUBSCRIPTION_KEY": "khoa-ky-token-kenh-khac-cua-centrifugo",
        "SAIGONOS_URL": "https://dx-khac.example.com",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    keys = [name for name in os.environ if name.startswith("APP_KEY_")]
    for name in (*TELEGRAM_VARIABLES, *SMTP_VARIABLES, "SERVICE_NETWORKS", *keys):
        monkeypatch.delenv(name, raising=False)


def test_settings_come_from_environment(environment, settings):
    database = FakeDatabase()

    app = create_app(database=database)

    assert app.state.settings == replace(
        settings,
        max_file_size=25,
        clamav_port=3311,
        download_key="khoa-khac",
        operaton_url="http://may-khac:8080/operaton/engine-rest",
        operaton_password="mat-khau-khac",
        subscription_key="khoa-ky-token-kenh-khac-cua-centrifugo",
        site_url="https://dx-khac.example.com",
        lake_interval=3600,
        metrics_port=9100,
    )
    assert [timer.interval for timer in app.state.timers] == [3600]
    assert (app.state.metrics.database, app.state.metrics.port) == (database, 9100)
    assert app.state.downloads == DownloadLinks("khoa-khac")
    assert app.state.subscription_tokens == SubscriptionTokens(
        "khoa-ky-token-kenh-khac-cua-centrifugo"
    )
    assert app.state.tokens.issuer == settings.issuer
    assert app.state.tokens.keys.uri == settings.jwks_url
    assert app.state.storage == Storage(
        settings.storage_url, settings.storage_access_key, settings.storage_secret_key
    )
    assert app.state.scans.database is database
    assert app.state.scans.storage is app.state.storage
    assert app.state.scans.clamav == ClamAV(settings.clamav_host, 3311)
    assert app.state.operaton.url == "http://may-khac:8080/operaton/engine-rest"
    assert app.state.operaton.authorization == "Basic Y29yZTptYXQta2hhdS1raGFj"
    assert app.state.processes.operaton is app.state.operaton
    assert app.state.steps.database is database
    assert app.state.steps.operaton is app.state.operaton
    assert app.state.steps.processes is app.state.processes
    assert app.state.steps.worker == f"saigonos-core-{socket.gethostname()}"
    channels = [worker.channel for worker in app.state.deliveries]
    assert channels == [TELEGRAM, TELEGRAM_PERSONAL, EMAIL]
    for worker in app.state.deliveries:
        assert worker.database is database
        assert worker.site_url == "https://dx-khac.example.com"
        assert (worker.sender, worker.problem, worker.missing) == (None, None, None)
    assert (app.state.telegram, app.state.receiver) == (None, None)
    assert app.servers == [{"url": settings.public_url}]


def test_keys_of_services_and_local_networks_come_from_environment(
    environment, monkeypatch, caplog
):
    monkeypatch.setenv("APP_KEY_PHONG_MAY_AI_KEY", "khoa-cua-dich-vu")
    monkeypatch.setenv("APP_KEY_PHONG_MAY_TRONG", "")
    monkeypatch.setenv("SERVICE_NETWORKS", " 192.168.1.0/24, khong-phai 10.0.5.7 ")

    app = create_app(database=FakeDatabase())

    assert app.state.settings.app_keys == {"PHONG_MAY_AI_KEY": "khoa-cua-dich-vu"}
    assert app.state.outbound.keys == {"PHONG_MAY_AI_KEY": "khoa-cua-dich-vu"}
    assert app.state.outbound.networks == (ip_network("192.168.1.0/24"), ip_network("10.0.5.7/32"))
    assert "khoa-cua-dich-vu" not in repr(app.state.settings) + repr(app.state.outbound)
    assert (
        "SAIGONOS_SERVICE_NETWORKS có giá trị không phải dải mạng: khong-phai. "
        "Lõi bỏ qua các giá trị"
    ) in caplog.text


def test_telegram_settings_come_from_environment_without_spaces(environment, monkeypatch):
    values = ["http://bot-api:8081 ", f" {TELEGRAM_TOKEN}", " -1001234567890 ", "7 ", " false "]
    for name, value in zip(TELEGRAM_VARIABLES, values, strict=True):
        monkeypatch.setenv(name, value)

    app = create_app(database=FakeDatabase())

    telegram = app.state.deliveries[0].sender
    assert app.state.settings.telegram_api_url == "http://bot-api:8081"
    assert (app.state.settings.telegram_bot_token, app.state.settings.telegram_topic_id) == (
        TELEGRAM_TOKEN,
        "7",
    )
    assert (telegram.host, telegram.port, telegram.path) == (
        "bot-api",
        8081,
        f"/bot{TELEGRAM_TOKEN}/sendMessage",
    )
    assert (telegram.chat_id, telegram.topic_id) == (-1001234567890, 7)
    assert app.state.deliveries[0].problem is None
    assert app.state.telegram is telegram
    assert app.state.deliveries[1].sender.telegram is telegram
    assert app.state.settings.telegram_receive == "false"


def test_empty_api_url_falls_back_to_telegram(environment, monkeypatch):
    monkeypatch.setenv("TELEGRAM_API_URL", " ")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "@nhom_ky_thuat")

    app = create_app(database=FakeDatabase())

    assert app.state.settings.telegram_api_url == "https://api.telegram.org"
    assert app.state.deliveries[0].sender.host == "api.telegram.org"


def test_token_alone_gives_personal_messages_and_skips_group_messages(environment, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN)

    app = create_app(database=FakeDatabase())

    group, personal, email = app.state.deliveries
    assert (group.sender, group.problem) == (None, None)
    assert group.missing == "Chưa cấu hình TELEGRAM_CHAT_ID"
    assert personal.sender.telegram is app.state.telegram
    assert (personal.problem, personal.missing) == (None, None)
    assert app.state.telegram.base == f"/bot{TELEGRAM_TOKEN}"
    assert app.state.telegram.chat_id is None
    assert (email.sender, email.problem) == (None, None)


def test_token_lets_core_read_messages_sent_to_bot(environment, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN)
    database = FakeDatabase()

    app = create_app(database=database)

    receiver = app.state.receiver
    assert (receiver.database, receiver.telegram) == (database, app.state.telegram)


@pytest.mark.parametrize("value", ["false", "False"])
def test_receive_false_keeps_core_from_reading_messages_of_bot(environment, monkeypatch, value):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN)
    monkeypatch.setenv("TELEGRAM_RECEIVE", value)

    app = create_app(database=FakeDatabase())

    assert app.state.receiver is None
    assert app.state.telegram is not None


def test_invalid_receive_setting_keeps_core_from_reading_messages_of_bot(
    environment, monkeypatch, caplog
):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN)
    monkeypatch.setenv("TELEGRAM_RECEIVE", "khong")

    app = create_app(database=FakeDatabase())

    assert app.state.receiver is None
    assert (
        "TELEGRAM_RECEIVE chỉ nhận giá trị true hoặc false. "
        "Service core không đọc tin của bot Telegram"
    ) in caplog.text


def test_invalid_telegram_settings_turn_telegram_off_and_keep_core_running(
    environment, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN)
    monkeypatch.setenv("TELEGRAM_TOPIC_ID", "7")

    app = create_app(database=FakeDatabase())

    telegram, personal, email = app.state.deliveries
    assert (telegram.sender, personal.sender) == (None, None)
    assert telegram.problem == personal.problem == "thiếu TELEGRAM_CHAT_ID"
    assert (app.state.telegram, app.state.receiver) == (None, None)
    assert (email.sender, email.problem) == (None, None)


def test_smtp_settings_come_from_environment_without_spaces(environment, monkeypatch):
    values = [" smtp.gmail.com ", "", " starttls", "thong-bao@example.com ", " abcdefghijklmnop "]
    values += [" thong-bao@example.com", " Phòng Kỹ thuật "]
    for name, value in zip(SMTP_VARIABLES, values, strict=True):
        monkeypatch.setenv(name, value)

    app = create_app(database=FakeDatabase())

    email = app.state.deliveries[2].sender
    assert app.state.settings.smtp_host == "smtp.gmail.com"
    assert (app.state.settings.smtp_password, app.state.settings.smtp_from_name) == (
        "abcdefghijklmnop",
        "Phòng Kỹ thuật",
    )
    assert (email.host, email.port, email.security) == ("smtp.gmail.com", 587, "starttls")
    assert (email.username, email.password) == ("thong-bao@example.com", "abcdefghijklmnop")
    assert (email.sender, email.name) == ("thong-bao@example.com", "Phòng Kỹ thuật")
    assert app.state.deliveries[2].problem is None


def test_invalid_smtp_settings_turn_email_off_and_keep_telegram(environment, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")

    app = create_app(database=FakeDatabase())

    telegram, _, email = app.state.deliveries
    assert (email.sender, email.problem) == (None, "thiếu SMTP_FROM")
    assert (telegram.sender, telegram.problem) == (None, None)
