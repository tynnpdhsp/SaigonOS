# SPDX-License-Identifier: Apache-2.0
import asyncio
import io
import json
from contextlib import asynccontextmanager

import pytest

from saigonos_core import keystore
from saigonos_core.keystore import (
    COMMAND,
    DELETE,
    EMAIL,
    IMPORT,
    LOCK,
    LONGEST,
    NOT_PRINTABLE,
    RECORD,
    SET,
    TELEGRAM,
    TOO_LONG,
    Actor,
    KeyStore,
    bring_in,
    forget,
    main,
    overview,
    value_problem,
)
from saigonos_core.openbao import OpenBaoUnavailableError

PATH = "apps/kpi/KPI_AI_KEY"
TOKEN = "123456789:AAH-token"
ADMIN = Actor("4f1b0c0e", "Trần Quản Trị")
DOWN = OpenBaoUnavailableError("Không gọi được OpenBao")
MAIL = {"host": "smtp.example.com", "sender": "thong-bao@example.com"}


class FakeConnection:
    def __init__(self):
        self.locks = []
        self.rows = []
        self.closed = False

    @asynccontextmanager
    async def transaction(self):
        yield

    async def execute(self, query, *values):
        if query == LOCK:
            self.locks.append(values[0])
        else:
            assert query == RECORD
            self.rows.append(values)

    async def close(self):
        self.closed = True


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def connection():
    return FakeConnection()


def run(action):
    return asyncio.run(action)


def test_value_is_kept_for_a_minute(vault):
    clock = Clock()
    keys = KeyStore(vault, clock=clock)
    vault.write(PATH, {"value": "cu"})
    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == "cu"
    vault.write(PATH, {"value": "moi"})
    clock.now += 59
    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == "cu"
    clock.now += 1

    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == "moi"
    assert vault.reads == [PATH] * 2


def test_change_announced_by_database_is_read_at_once(vault, keys):
    vault.write(PATH, {"value": "cu"})
    run(keys.app_key("kpi", "KPI_AI_KEY"))
    vault.write(PATH, {"value": "moi"})
    keys.expire()

    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == "moi"


def test_value_read_while_it_changes_is_read_again(vault, keys):
    vault.write(PATH, {"value": "cu"})
    read = vault.read

    def changing(path, version=None):
        found = read(path, version)
        keys.expire()
        return found

    vault.read = changing
    run(keys.app_key("kpi", "KPI_AI_KEY"))
    vault.read = read
    vault.write(PATH, {"value": "moi"})

    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == "moi"


def test_last_value_is_used_while_openbao_is_down(vault, keys, caplog):
    vault.write(PATH, {"value": "khoa"})
    run(keys.app_key("kpi", "KPI_AI_KEY"))
    keys.expire()
    vault.problem = DOWN

    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == "khoa"
    assert "dùng tiếp giá trị đã đọc trước đó" in caplog.text
    with pytest.raises(OpenBaoUnavailableError):
        run(keys.app_key("kpi", "KPI_KHAC"))


def test_missing_value_is_empty(keys):
    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == ""


def test_save_records_who_changed_it_but_not_the_value(vault, keys, connection):
    assert run(keys.save(connection, PATH, {"value": "bi-mat"}, SET, ADMIN)) == 1
    assert run(keys.save(connection, PATH, {"value": "bi-mat-2"}, SET, ADMIN)) == 2

    assert connection.locks == [PATH] * 2
    assert connection.rows == [
        (PATH, 1, SET, "4f1b0c0e", "Trần Quản Trị"),
        (PATH, 2, SET, "4f1b0c0e", "Trần Quản Trị"),
    ]
    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == "bi-mat-2"


def test_remove_keeps_old_versions_and_tells_when_there_is_nothing(vault, keys, connection):
    vault.write(PATH, {"value": "mot"})
    vault.write(PATH, {"value": "hai"})

    assert run(keys.remove(connection, PATH, ADMIN)) is True
    assert run(keys.remove(connection, PATH, ADMIN)) is False

    assert connection.rows == [(PATH, 2, DELETE, "4f1b0c0e", "Trần Quản Trị")]
    assert run(keys.app_key("kpi", "KPI_AI_KEY")) == ""
    assert vault.read(PATH, 1).data == {"value": "mot"}


@pytest.mark.parametrize(
    ("value", "problem"),
    [
        ("sk-or-v1-abc", None),
        ("abcd efgh", None),
        ("a" * LONGEST, None),
        ("a" * (LONGEST + 1), TOO_LONG),
        ("", NOT_PRINTABLE),
        (" abc", NOT_PRINTABLE),
        ("abc\r\nX-Khac: 1", NOT_PRINTABLE),
        ("khóa", NOT_PRINTABLE),
    ],
    ids=["thuong", "co-khoang-trang", "dai-nhat", "qua-dai", "rong", "thua", "xuong-dong", "dau"],
)
def test_value_goes_into_a_header_so_it_is_checked(value, problem):
    assert value_problem(value) == problem


def test_env_values_are_brought_in_once(vault, keys, connection):
    given = {
        "keys": [{"app": "kpi", "key": "KPI_AI_KEY", "value": "khoa"}],
        "settings": {"TELEGRAM_BOT_TOKEN": TOKEN, "SMTP_HOST": "smtp.example.com"}
        | {"SMTP_FROM": "thong-bao@example.com", "SMTP_FROM_NAME": "Phòng Kỹ thuật"},
    }

    first = run(bring_in(keys, connection, given))
    second = run(bring_in(keys, connection, given))

    names = ["KPI_AI_KEY", "TELEGRAM_BOT_TOKEN", "SMTP_HOST", "SMTP_FROM", "SMTP_FROM_NAME"]
    assert first == second == {"saved": names, "problems": []}
    assert connection.rows == [(path, 1, IMPORT, None, COMMAND) for path in (PATH, TELEGRAM, EMAIL)]
    assert vault.read(PATH).data == {"value": "khoa"}
    assert vault.read(TELEGRAM).data == {"bot_token": TOKEN}
    assert vault.read(EMAIL).data == MAIL | {"name": "Phòng Kỹ thuật"}


def test_env_value_changes_only_its_own_setting(vault, keys, connection):
    vault.write(TELEGRAM, {"bot_token": TOKEN, "chat_id": "-100123"})

    run(bring_in(keys, connection, {"settings": {"TELEGRAM_TOPIC_ID": "7"}}))

    assert vault.read(TELEGRAM).data == {"bot_token": TOKEN, "chat_id": "-100123", "topic_id": "7"}


def test_wrong_env_values_are_left_where_they_are(vault, keys, connection):
    given = {
        "keys": [{"app": "kpi", "key": "KPI_AI_KEY", "value": "khóa có dấu"}],
        "settings": {"SMTP_HOST": "smtp.example.com", "TELEGRAM_BOT_TOKEN": TOKEN},
    }

    answer = run(bring_in(keys, connection, given))

    assert answer == {
        "saved": ["TELEGRAM_BOT_TOKEN"],
        "problems": [f"KPI_AI_KEY: {NOT_PRINTABLE}", "SMTP_HOST: thiếu địa chỉ người gửi"],
    }
    assert vault.read(PATH) is None
    assert vault.read(EMAIL) is None


def test_overview_tells_names_and_state_without_values(vault, keys):
    vault.write(PATH, {"value": "khoa-bi-mat"})
    vault.write("apps/kpi/KPI_CU", {"value": "khoa"})
    vault.delete("apps/kpi/KPI_CU")
    vault.write(TELEGRAM, {"bot_token": TOKEN, "receive": "false"})
    vault.write(EMAIL, {"host": "smtp.example.com"})

    found = run(overview(keys))

    assert found == {
        "apps": {"kpi": ["KPI_AI_KEY"]},
        "channels": {
            TELEGRAM: {"ready": True, "problem": None, "receive": False},
            EMAIL: {"ready": False, "problem": "thiếu địa chỉ người gửi"},
        },
    }
    assert "khoa-bi-mat" not in json.dumps(found)


def test_overview_of_new_system(keys):
    nothing = {"ready": False, "problem": None}
    assert run(overview(keys)) == {
        "apps": {},
        "channels": {TELEGRAM: nothing | {"receive": False}, EMAIL: nothing},
    }


def test_forget_removes_every_version_of_one_app(vault, keys, connection):
    vault.write(PATH, {"value": "khoa"})
    vault.write("apps/lich/LICH_AI_KEY", {"value": "khoa"})

    assert run(forget(keys, connection, "kpi")) == ["KPI_AI_KEY"]

    assert vault.stored.keys() == {"apps/lich/LICH_AI_KEY"}
    assert connection.rows == [(PATH, 1, DELETE, None, None)]


@pytest.fixture
def command(monkeypatch, vault, connection):
    async def connect(**_):
        return connection

    monkeypatch.setattr(keystore, "from_environment", lambda: vault)
    monkeypatch.setattr(keystore.asyncpg, "connect", connect)


def test_import_command_reads_values_from_stdin(command, monkeypatch, capsys, vault, connection):
    given = {"keys": [{"app": "kpi", "key": "KPI_AI_KEY", "value": "khoa"}], "settings": {}}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(given)))

    assert main(["import"]) == 0

    assert json.loads(capsys.readouterr().out) == {"saved": ["KPI_AI_KEY"], "problems": []}
    assert vault.read(PATH).data == {"value": "khoa"}
    assert connection.closed


def test_forget_and_status_commands(command, capsys, vault):
    vault.write(PATH, {"value": "khoa"})

    assert main(["status"]) == 0
    assert json.loads(capsys.readouterr().out)["apps"] == {"kpi": ["KPI_AI_KEY"]}
    assert main(["forget", "kpi"]) == 0
    assert json.loads(capsys.readouterr().out) == ["KPI_AI_KEY"]


def test_command_tells_when_openbao_is_down(command, capsys, vault):
    vault.problem = DOWN

    assert main(["status"]) == 1
    assert capsys.readouterr().err == "Không gọi được OpenBao\n"


@pytest.mark.parametrize("arguments", [[], ["xem"], ["forget"], ["status", "kpi"]])
def test_unknown_command_is_refused(command, arguments):
    assert main(arguments) == 2
