# SPDX-License-Identifier: Apache-2.0
import json
import re
from pathlib import Path
from typing import get_args

import pytest

import saigonos
from saigonos.keys import SERVICE_KEYS
from saigonos_core import rotation
from saigonos_core.app_database import ApplyError
from saigonos_core.app_keycloak import Reply
from saigonos_core.console_keys import Schedule
from saigonos_core.openbao import OpenBaoUnavailableError
from saigonos_core.operaton import OperatonUnavailableError
from saigonos_core.rotation import CHANGES, COMMAND, KEYS, SERVICES, Holders, rotate

OPENBAO = Path(saigonos.__file__).parent / "stack" / "config" / "openbao"
CLIENTS = {"operaton": "OPERATON_CLIENT_SECRET", "grafana": "GRAFANA_CLIENT_SECRET"}


class FakeKeycloak:
    username = "admin"

    def __init__(self, vault):
        self.password = self.admin = vault.read(f"{SERVICES}/KEYCLOAK_ADMIN_PASSWORD").data["value"]
        self.token = None
        self.secrets = {
            client: vault.read(f"{SERVICES}/{name}").data["value"]
            for client, name in CLIENTS.items()
        }
        self.problem = None

    def log_in(self):
        if self.password != self.admin:
            raise ApplyError("Không đăng nhập được realm master của Keycloak")
        self.token = "token"

    def check(self):
        if self.token is None:
            self.log_in()
        if self.problem:
            raise ApplyError(self.problem)

    def call(self, method, path, body=None):
        self.check()
        if method == "GET":
            client = path.partition("clientId=")[2]
            known = {"id": f"id-{client}", "clientId": client, "secret": "***"}
            return [known] if client in self.secrets else []
        assert path == f"/clients/{body['id']}"
        self.secrets[body["clientId"]] = body["secret"]
        return None

    def send(self, method, path, payload, kind):
        self.check()
        if method == "GET":
            assert path == "/admin/realms/master/users?exact=true&username=admin"
            return Reply(200, [{"id": "id-admin"}])
        assert path == "/admin/realms/master/users/id-admin/reset-password"
        self.admin = json.loads(payload)["value"]
        return Reply(204, None)


class FakeOperaton:
    password = ""
    failure = None

    def __init__(self, url, password):
        self.given = password

    def call(self, method, path, body):
        assert (method, path) == ("PUT", "/user/core/credentials")
        if FakeOperaton.failure:
            raise FakeOperaton.failure
        if self.given != FakeOperaton.password or body["authenticatedUserPassword"] != self.given:
            raise OperatonUnavailableError("Operaton từ chối tài khoản core")
        FakeOperaton.password = body["password"]
        return 204, None


@pytest.fixture
def stored(vault):
    for name in KEYS:
        vault.write(f"{SERVICES}/{name}", {"value": f"cu-{name}"})
    return vault


@pytest.fixture
def holders(stored, monkeypatch):
    monkeypatch.setattr(rotation, "Operaton", FakeOperaton)
    monkeypatch.setattr(FakeOperaton, "password", "cu-CORE_OPERATON_PASSWORD")
    monkeypatch.setattr(FakeOperaton, "failure", None)
    return Holders(FakeKeycloak(stored), "http://operaton:8080/operaton/engine-rest")


def value_of(vault, name):
    return vault.read(f"{SERVICES}/{name}").data["value"]


def kept_by(holders):
    keycloak = holders.keycloak
    return {
        "KEYCLOAK_ADMIN_PASSWORD": keycloak.admin,
        "OPERATON_CLIENT_SECRET": keycloak.secrets["operaton"],
        "GRAFANA_CLIENT_SECRET": keycloak.secrets["grafana"],
        "CORE_OPERATON_PASSWORD": FakeOperaton.password,
    }


def test_every_password_gets_new_random_value_known_by_its_holder(stored, holders):
    lines = []

    done = rotate(KEYS, stored, holders, lines.append)

    fresh = {name: value_of(stored, name) for name in KEYS}
    assert sorted(done) == sorted((name, 2) for name in KEYS)
    assert all(re.fullmatch(r"[A-Za-z0-9]{32}", value) for value in fresh.values())
    assert len(set(fresh.values())) == len(KEYS)
    assert kept_by(holders) == {name: fresh[name] for name in CHANGES}
    assert holders.keycloak.password == fresh["KEYCLOAK_ADMIN_PASSWORD"]
    assert lines[-1] == "Các service dùng mật khẩu vừa đổi đang chạy lại"
    assert not any(value in line for line in lines for value in fresh.values())


def test_one_password_changes_alone(stored, holders):
    lines = []

    rotate(["CORE_DB_PASSWORD"], stored, holders, lines.append)

    assert [name for name in KEYS if value_of(stored, name) != f"cu-{name}"] == ["CORE_DB_PASSWORD"]
    assert lines == [
        "Đã đổi CORE_DB_PASSWORD: Service core đăng nhập PostgreSQL",
        "Các service dùng mật khẩu vừa đổi đang chạy lại",
    ]


def test_refused_change_puts_old_passwords_back(stored, holders):
    FakeOperaton.failure = OperatonUnavailableError("Không kết nối được Operaton")

    with pytest.raises(ApplyError, match="Không đổi được mật khẩu ở Operaton"):
        rotate(KEYS, stored, holders, print)

    assert kept_by(holders) == {name: f"cu-{name}" for name in CHANGES}
    assert all(value_of(stored, name) == f"cu-{name}" for name in KEYS)


def test_nothing_changes_when_openbao_cannot_be_read(stored, holders):
    stored.problem = OpenBaoUnavailableError("Không gọi được OpenBao")

    with pytest.raises(ApplyError, match="chưa đổi mật khẩu nào"):
        rotate(KEYS, stored, holders, print)

    stored.problem = None
    assert kept_by(holders) == {name: f"cu-{name}" for name in CHANGES}


@pytest.mark.parametrize("saved", [0, 2], ids=["chua-luu", "luu-mot-phan"])
def test_password_that_openbao_did_not_save_goes_back_to_old_one(stored, holders, saved):
    write, count = stored.write, []

    def limited(path, data):
        if len(count) == saved:
            raise OpenBaoUnavailableError("Không gọi được OpenBao")
        count.append(path)
        return write(path, data)

    stored.write, lines = limited, []
    if saved:
        done = [name for name, _ in rotate(KEYS, stored, holders, lines.append)]
    else:
        done = []
        with pytest.raises(ApplyError, match="nên giữ mật khẩu cũ"):
            rotate(KEYS, stored, holders, lines.append)

    assert len(done) == saved
    assert kept_by(holders) == {name: value_of(stored, name) for name in CHANGES}
    assert any("nên giữ mật khẩu cũ" in line for line in lines) is bool(saved)


def test_password_missing_in_openbao_is_told(stored, holders):
    stored.forget(f"{SERVICES}/APISIX_ADMIN_KEY")

    with pytest.raises(ApplyError, match="OpenBao chưa có APISIX_ADMIN_KEY"):
        rotate(KEYS, stored, holders, print)


@pytest.mark.parametrize(("names", "every"), [(list(KEYS), True), (["CORE_DB_PASSWORD"], False)])
def test_change_is_recorded_and_full_change_restarts_schedule(
    stored, holders, monkeypatch, names, every
):
    executed = []

    class Connection:
        def transaction(self):
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def execute(self, query, *values):
            executed.append((query, *values))

        async def close(self):
            executed.append("close")

    async def connect():
        assert all(value_of(stored, name) == f"cu-{name}" for name in KEYS)
        return Connection()

    monkeypatch.setattr(rotation, "connect", connect)
    assert rotation.rotate_and_record(names, stored, holders, COMMAND, print) is True

    records = [item for item in executed if item[0] == rotation.RECORD]
    assert sorted(item[1] for item in records) == sorted(f"{SERVICES}/{name}" for name in names)
    assert {item[2:] for item in records} == {(2, None, "Lệnh saigonos")}
    assert ((rotation.ALL_DONE,) in executed) is every
    assert executed[-1] == "close"


def test_command_scripts_and_core_know_the_same_passwords():
    listed = (OPENBAO / "service-keys").read_text(encoding="utf-8").splitlines()
    names = [line for line in listed if line and not line.startswith("#")]

    assert names == list(SERVICE_KEYS) == list(KEYS)
    assert {name: key.purpose for name, key in KEYS.items()} == SERVICE_KEYS


def test_every_template_reads_known_passwords_and_every_password_is_used():
    templates = {
        path.stem: set(re.findall(r"services/([A-Z_]+)", path.read_text(encoding="utf-8")))
        for path in (OPENBAO / "agent").glob("*.ctmpl")
    }
    settings = (OPENBAO / "agent" / "agent.hcl").read_text(encoding="utf-8")

    assert set(re.findall(r"/config/agent/([a-z]+)\.ctmpl", settings)) == set(templates)
    assert set().union(*templates.values()) == set(KEYS)
    places = {"database": "postgres", "realm": "keycloak", "processes": "operaton"}
    for name, key in KEYS.items():
        users = {places.get(group, group) for group, found in templates.items() if name in found}
        assert users >= set(key.used_by) - {"keycloak"}, name


def test_console_offers_cycles_that_database_and_core_accept():
    stack = Path(saigonos.__file__).parent / "stack"
    migration = stack / "config" / "postgres" / "migrations" / "0052_key_rotation.sql"
    page = stack / "core" / "saigonos_core" / "web" / "console" / "js" / "model" / "keys.js"
    allowed = re.search(r"every_days IN \(([\d, ]+)\)", migration.read_text(encoding="utf-8"))[1]
    offered = re.findall(r'value: "(\d+)", title: "Tự đổi', page.read_text(encoding="utf-8"))
    accepted = get_args(get_args(Schedule.model_fields["every_days"].annotation)[0])

    assert [int(days) for days in offered] == [int(days) for days in allowed.split(",")]
    assert [int(days) for days in offered] == list(accepted)
