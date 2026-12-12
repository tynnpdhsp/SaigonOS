# SPDX-License-Identifier: Apache-2.0
import copy
import hashlib
import logging
import math
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from saigonos_core.main import create_app
from saigonos_core.telegram import TelegramError
from saigonos_core.telegram_links import (
    ACTIVE,
    CREATE,
    FIND,
    FORGET,
    LIFETIME,
    LOCK,
    MAX_CODES,
    NO_BOT,
    NO_NAME,
    NOT_LINKED,
    NOT_RECEIVING,
    UNLINK,
)
from saigonos_core.telegram_receiver import EXPIRE

NOW = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
OTHER = "9a8b7c6d-nguoi-khac"
LINKED_AT = NOW - timedelta(days=2)
CODE = re.compile(r"https://t\.me/lich_bot\?start=([A-Za-z0-9_-]{32})")
CALLS = [("GET", "/telegram/link"), ("POST", "/telegram/link"), ("DELETE", "/telegram/link")]


class FakeConnection:
    def __init__(self, database, sub):
        self.database = database
        self.sub = sub

    def run(self, query, args):
        self.database.calls.append((query, args))

    def own_codes(self):
        return [code for code in self.database.codes if code["sub"] == self.sub]

    async def execute(self, query, *args):
        self.run(query, args)
        database = self.database
        if query == LOCK:
            database.locks.append(self.sub)
        elif query == EXPIRE:
            database.codes = [code for code in database.codes if code["expires_at"] > database.now]
        else:
            assert query == FORGET
            database.codes = [code for code in database.codes if code["sub"] != self.sub]

    async def fetchrow(self, query, *args):
        self.run(query, args)
        if query == ACTIVE:
            times = [code["expires_at"] for code in self.own_codes()]
            seconds = (min(times) - self.database.now).total_seconds() if times else None
            return {"codes": len(times), "wait": None if seconds is None else math.ceil(seconds)}
        assert query == FIND
        link = self.database.links.get(self.sub)
        if link is None:
            return None
        return {"telegram_name": link["telegram_name"], "linked_at": link["linked_at"]}

    async def fetchval(self, query, *args):
        self.run(query, args)
        database = self.database
        if query == CREATE:
            hashed, account, lifetime = args
            expires_at = database.now + timedelta(seconds=lifetime)
            database.codes.append(
                {"hash": hashed, "sub": self.sub, "account": account, "expires_at": expires_at}
            )
            return expires_at
        assert query == UNLINK
        if self.sub not in database.links:
            return None
        del database.links[self.sub]
        database.audit.append((self.sub, "DELETE", self.sub))
        return self.sub


class FakeLinks:
    def __init__(self):
        self.now = NOW
        self.codes = []
        self.links = {}
        self.audit = []
        self.calls = []
        self.locks = []
        self.callers = []

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def service_session(self, caller):
        self.callers.append(caller)
        saved = copy.deepcopy((self.codes, self.links, self.audit))
        try:
            yield FakeConnection(self, caller.claims["sub"])
        except BaseException:
            self.codes, self.links, self.audit = saved
            raise

    def add_code(self, sub, seconds):
        expires_at = self.now + timedelta(seconds=seconds)
        self.codes.append({"hash": b"", "sub": sub, "account": sub, "expires_at": expires_at})

    def add_link(self, sub, name="Ty Nguyễn (@tynnp)"):
        self.links[sub] = {"chat_id": 555000111, "telegram_name": name, "linked_at": LINKED_AT}


class FakeBot:
    def __init__(self):
        self.asked = 0
        self.error = None

    def bot_name(self):
        self.asked += 1
        if self.error is not None:
            raise self.error
        return "lich_bot"


@pytest.fixture
def links():
    return FakeLinks()


@pytest.fixture
def bot():
    return FakeBot()


@pytest.fixture
def app(settings, links, scans, steps, deliveries, telegram_reader, bot):
    app = create_app(
        settings,
        links,
        scans=scans,
        steps=steps,
        deliveries=deliveries,
        receiver=telegram_reader,
    )
    app.state.telegram = bot
    return app


@pytest.fixture
def client(app):
    with TestClient(app) as client:
        yield client


def bearer(realm, **changes):
    return {"Authorization": f"Bearer {realm.token(**changes)}"}


def instant(value):
    return value.isoformat().replace("+00:00", "Z")


def create(client, realm, **changes):
    return client.post("/telegram/link", headers=bearer(realm, **changes))


def test_link_url_opens_chat_with_bot_and_code_is_kept_as_hash(client, links, realm):
    reply = create(client, realm, preferred_username="tynnp")

    assert reply.status_code == 200
    code = CODE.fullmatch(reply.json()["url"])[1]
    assert LIFETIME == 600
    assert reply.json()["expires_at"] == instant(NOW + timedelta(minutes=10))
    assert links.codes == [
        {
            "hash": hashlib.sha256(code.encode()).digest(),
            "sub": realm.subject,
            "account": "tynnp",
            "expires_at": NOW + timedelta(minutes=10),
        }
    ]


def test_each_link_url_has_its_own_code(client, links, realm):
    urls = {create(client, realm).json()["url"] for _ in range(2)}

    assert len(urls) == 2
    assert len(links.codes) == 2


@pytest.mark.parametrize(
    ("changes", "account"),
    [
        ({"preferred_username": " tynnp ", "email": "ty@example.com"}, "tynnp"),
        ({"preferred_username": "", "email": "ty@example.com"}, "ty@example.com"),
        ({"preferred_username": 7}, "4f1b0c0e-nguoi-dung"),
        ({"preferred_username": "a" * 400}, "a" * 300),
    ],
    ids=["username", "email", "sub", "qua-dai"],
)
def test_account_of_code_is_username_then_email_then_sub(client, links, realm, changes, account):
    create(client, realm, **changes)

    assert [code["account"] for code in links.codes] == [account]


def test_codes_are_counted_under_lock_of_account_after_expired_codes_are_removed(
    client, links, realm
):
    create(client, realm)

    assert [query for query, _ in links.calls] == [LOCK, EXPIRE, ACTIVE, CREATE]
    assert links.locks == [realm.subject]


def test_account_with_every_allowed_unused_code_waits_for_oldest_to_expire(client, links, realm):
    for seconds in (100, 200, 300, 400, 500):
        links.add_code(realm.subject, seconds)

    reply = create(client, realm)

    assert MAX_CODES == 5
    assert reply.status_code == 429
    assert reply.headers["Retry-After"] == "100"
    assert reply.json() == {
        "detail": (
            "Mỗi tài khoản chỉ có tối đa 5 đường dẫn kết nối chưa dùng. Hãy thử lại sau 100 giây"
        )
    }
    assert len(links.codes) == 5


def test_expired_codes_are_removed_and_do_not_count(client, links, realm):
    for seconds in (-300, -200, -100, -1, 0):
        links.add_code(realm.subject, seconds)

    reply = create(client, realm)

    assert reply.status_code == 200
    assert [code["expires_at"] for code in links.codes] == [NOW + timedelta(minutes=10)]


def test_codes_of_other_accounts_do_not_count(client, links, realm):
    for seconds in range(1, MAX_CODES + 1):
        links.add_code(OTHER, seconds * 60)

    assert create(client, realm).status_code == 200
    assert len(links.codes) == MAX_CODES + 1


@pytest.mark.parametrize(
    ("missing", "detail"),
    [("telegram", NO_BOT), ("receiver", NOT_RECEIVING)],
    ids=["chua-co-bot", "khong-doc-tin"],
)
def test_link_url_needs_bot_whose_messages_core_reads(app, client, links, realm, missing, detail):
    setattr(app.state, missing, None)

    reply = create(client, realm)

    assert (reply.status_code, reply.json()) == (503, {"detail": detail})
    assert links.calls == []


def test_name_of_bot_that_cannot_be_read_gives_502(client, links, realm, bot, caplog):
    bot.error = TelegramError("Telegram trả về mã 401: Unauthorized")

    reply = create(client, realm)

    assert reply.status_code == 502
    assert reply.json() == {"detail": f"{NO_NAME}: Telegram trả về mã 401: Unauthorized"}
    assert links.calls == []
    logged = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert logged == [f"{NO_NAME}: Telegram trả về mã 401: Unauthorized"]


def test_status_of_account_without_link(client, links, realm):
    links.add_link(OTHER)

    reply = client.get("/telegram/link", headers=bearer(realm))

    assert reply.status_code == 200
    assert reply.json() == {
        "available": True,
        "linked": False,
        "telegram_name": None,
        "linked_at": None,
    }


def test_status_of_linked_account_has_telegram_name_but_not_chat(client, links, realm):
    links.add_link(realm.subject)

    reply = client.get("/telegram/link", headers=bearer(realm))

    assert reply.json() == {
        "available": True,
        "linked": True,
        "telegram_name": "Ty Nguyễn (@tynnp)",
        "linked_at": instant(LINKED_AT),
    }
    assert [query for query, _ in links.calls] == [FIND]


@pytest.mark.parametrize("missing", ["telegram", "receiver"], ids=["chua-co-bot", "khong-doc-tin"])
def test_status_tells_that_link_url_cannot_be_made(app, client, links, realm, missing):
    links.add_link(realm.subject)
    setattr(app.state, missing, None)

    reply = client.get("/telegram/link", headers=bearer(realm))

    assert (reply.json()["available"], reply.json()["linked"]) == (False, True)


def test_unlink_removes_link_and_unused_codes_of_caller(client, links, realm):
    links.add_link(realm.subject)
    links.add_link(OTHER, "An")
    links.add_code(realm.subject, 300)
    links.add_code(OTHER, 300)

    reply = client.delete("/telegram/link", headers=bearer(realm))

    assert (reply.status_code, reply.content) == (204, b"")
    assert list(links.links) == [OTHER]
    assert [code["sub"] for code in links.codes] == [OTHER]
    assert links.audit == [(realm.subject, "DELETE", realm.subject)]


def test_unlink_without_link_gives_404_and_still_removes_unused_codes(client, links, realm):
    links.add_code(realm.subject, 300)

    reply = client.delete("/telegram/link", headers=bearer(realm))

    assert (reply.status_code, reply.json()) == (404, {"detail": NOT_LINKED})
    assert links.codes == []
    assert links.audit == []


@pytest.mark.parametrize(("method", "path"), CALLS, ids=["trang-thai", "tao", "huy"])
def test_link_calls_run_in_service_session_of_caller(client, links, realm, method, path):
    links.add_link(realm.subject)

    client.request(method, path, headers=bearer(realm))

    [caller] = links.callers
    assert (caller.role, caller.claims["sub"]) == ("authenticated", realm.subject)


@pytest.mark.parametrize(("method", "path"), CALLS, ids=["trang-thai", "tao", "huy"])
@pytest.mark.parametrize(
    "roles", [None, ["offline_access"]], ids=["khong-co-token", "khong-co-role-authenticated"]
)
def test_link_calls_need_access_token_of_user(client, links, bot, realm, method, path, roles):
    headers = {} if roles is None else bearer(realm, realm_access={"roles": roles})

    reply = client.request(method, path, headers=headers)

    assert reply.status_code == 401
    assert (links.calls, bot.asked) == ([], 0)


def test_openapi_document_describes_link_calls(client):
    calls = client.get("/openapi.json").json()["paths"]["/telegram/link"]

    assert {method: set(call["responses"]) for method, call in calls.items()} == {
        "get": {"200", "401", "503"},
        "post": {"200", "401", "429", "502", "503"},
        "delete": {"204", "401", "404", "503"},
    }
    assert {str(call["security"]) for call in calls.values()} == {"[{'HTTPBearer': []}]"}
