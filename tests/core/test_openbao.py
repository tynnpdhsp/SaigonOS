# SPDX-License-Identifier: Apache-2.0
import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from saigonos_core.openbao import (
    OpenBao,
    OpenBaoError,
    OpenBaoUnavailableError,
    Stored,
    from_environment,
)

PATH = "apps/kpi/KPI_AI_KEY"
SECRET = "khoa-dang-nhap"


class Server(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.calls = []
        self.logins = 0
        self.valid = set()
        self.replies = {}


class Handler(BaseHTTPRequestHandler):
    def answer(self):
        server = self.server
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        server.calls.append((self.command, self.path, body))
        if self.path == "/v1/auth/approle/login":
            if body != {"role_id": "core", "secret_id": SECRET}:
                return self.reply(400, {"errors": ["invalid role or secret ID"]})
            server.logins += 1
            token = f"token-{server.logins}"
            server.valid.add(token)
            return self.reply(200, {"auth": {"client_token": token}})
        if self.headers.get("X-Vault-Token") not in server.valid:
            return self.reply(403, {"errors": ["permission denied"]})
        return self.reply(*server.replies.get((self.command, self.path), (404, {"errors": []})))

    do_GET = do_POST = do_DELETE = do_LIST = answer

    def reply(self, status, content):
        data = content if isinstance(content, bytes) else json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


@pytest.fixture
def server():
    server = Server()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def secret_file(tmp_path):
    path = tmp_path / "core.secret"
    path.write_text(SECRET, encoding="ascii")
    return path


@pytest.fixture
def vault(server, secret_file):
    return OpenBao(f"http://127.0.0.1:{server.server_port}", secret_file)


def paths(server):
    return [(method, path) for method, path, _ in server.calls]


def test_value_is_read_with_one_login(vault, server):
    found = {"data": {"value": "khoa"}, "metadata": {"version": 3}}
    server.replies["GET", f"/v1/saigonos/data/{PATH}"] = (200, {"data": found})
    server.replies["GET", f"/v1/saigonos/data/{PATH}?version=2"] = (200, {"data": found})

    assert vault.read(PATH) == Stored({"value": "khoa"}, 3)
    assert vault.read(PATH, 2) == Stored({"value": "khoa"}, 3)
    assert server.logins == 1


def test_missing_and_deleted_values_are_nothing(vault, server):
    deleted = {"data": {"data": None, "metadata": {"version": 4, "deletion_time": "2027-01-02"}}}
    server.replies["GET", "/v1/saigonos/data/channels/email"] = (404, deleted)

    assert vault.read(PATH) is None
    assert vault.read("channels/email") is None
    assert vault.versions(PATH) == []
    assert vault.names("apps") == []


def test_expired_token_is_replaced_once(vault, server):
    server.replies["POST", f"/v1/saigonos/data/{PATH}"] = (200, {"data": {"version": 1}})
    vault.write(PATH, {"value": "cu"})
    server.valid.clear()
    server.replies["POST", f"/v1/saigonos/data/{PATH}"] = (200, {"data": {"version": 2}})

    assert vault.write(PATH, {"value": "moi"}) == 2
    assert server.logins == 2
    assert server.calls[-1] == ("POST", f"/v1/saigonos/data/{PATH}", {"data": {"value": "moi"}})


def test_value_outside_policy_is_refused(vault, server):
    server.replies["GET", "/v1/saigonos/data/services/POSTGRES_PASSWORD"] = (403, {"errors": []})

    with pytest.raises(OpenBaoError, match="mã 403") as refused:
        vault.read("services/POSTGRES_PASSWORD")

    assert not isinstance(refused.value, OpenBaoUnavailableError)
    assert server.logins == 2


def test_versions_are_listed_newest_first(vault, server):
    moment = "2027-01-01T20:23:28.695437123Z"
    version = {"created_time": moment, "deletion_time": "", "destroyed": False}
    listed = {
        "9": version | {"deletion_time": moment},
        "10": version,
        "8": version | {"destroyed": True},
    }
    server.replies["GET", f"/v1/saigonos/metadata/{PATH}"] = (200, {"data": {"versions": listed}})

    found = vault.versions(PATH)

    assert [(item.number, item.usable) for item in found] == [(10, True), (9, False), (8, False)]
    assert found[0].created_at == datetime(2027, 1, 1, 20, 23, 28, 695437, tzinfo=UTC)


def test_names_delete_and_forget_use_their_own_calls(vault, server):
    server.replies["LIST", "/v1/saigonos/metadata/apps/kpi"] = (200, {"data": {"keys": ["A", "B"]}})
    server.replies["DELETE", f"/v1/saigonos/data/{PATH}"] = (204, b"")
    server.replies["DELETE", f"/v1/saigonos/metadata/{PATH}"] = (204, b"")

    assert vault.names("apps/kpi") == ["A", "B"]
    vault.delete(PATH)
    vault.forget(PATH)

    assert paths(server)[-2:] == [
        ("DELETE", f"/v1/saigonos/data/{PATH}"),
        ("DELETE", f"/v1/saigonos/metadata/{PATH}"),
    ]


def test_write_without_version_is_an_error(vault, server):
    server.replies["POST", f"/v1/saigonos/data/{PATH}"] = (204, b"")

    with pytest.raises(OpenBaoError, match="không lưu được"):
        vault.write(PATH, {"value": "khoa"})


@pytest.mark.parametrize("status", [500, 503], ids=["loi", "chua-mo-khoa"])
def test_sealed_or_failing_server_is_unavailable(vault, server, status):
    server.replies["GET", f"/v1/saigonos/data/{PATH}"] = (status, b"khong phai json")

    with pytest.raises(OpenBaoUnavailableError, match=f"mã {status}"):
        vault.read(PATH)


def test_stopped_server_is_unavailable(secret_file):
    with pytest.raises(OpenBaoUnavailableError, match="Không gọi được OpenBao"):
        OpenBao("http://127.0.0.1:9", secret_file).read(PATH)


def test_wrong_login_secret_is_told_without_showing_it(server, tmp_path):
    wrong = tmp_path / "sai.secret"
    wrong.write_text("khoa-sai", encoding="ascii")
    vault = OpenBao(f"http://127.0.0.1:{server.server_port}", wrong)

    with pytest.raises(OpenBaoError, match="không cho đăng nhập, mã 400") as refused:
        vault.read(PATH)

    assert "khoa-sai" not in str(refused.value)


def test_missing_login_secret_is_told(server, tmp_path):
    vault = OpenBao(f"http://127.0.0.1:{server.server_port}", tmp_path / "khong-co")

    with pytest.raises(OpenBaoError, match="Không đọc được file"):
        vault.read(PATH)


def test_address_and_secret_come_from_environment(monkeypatch, secret_file):
    monkeypatch.setenv("OPENBAO_URL", "http://openbao:8200")
    monkeypatch.setenv("OPENBAO_SECRET_FILE", str(secret_file))

    vault = from_environment()

    assert (vault.host, vault.port, vault.secret_file) == ("openbao", 8200, secret_file)
