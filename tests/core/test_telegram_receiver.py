# SPDX-License-Identifier: Apache-2.0
import asyncio
import copy
import hashlib
import json
import logging
import threading
import time
from contextlib import asynccontextmanager, suppress

import asyncpg
import pytest

from saigonos_core import telegram_receiver
from saigonos_core.database import SEAL_CLAIMS, SET_CLAIMS
from saigonos_core.outcome import FAILED, RETRY, SENT, WAIT, Outcome
from saigonos_core.telegram import BLOCKED, CONFLICT, RECEIVED, Updates
from saigonos_core.telegram_receiver import (
    ADVANCE,
    CLAIM,
    CLEAR,
    EXPIRE,
    LINK,
    MOVE,
    OWNER,
    RECORD,
    STORED,
    UNLINK,
    Receiver,
    code_hash,
    command_of,
    name_of,
)

CODE = "Ma-lien-ket_0123456789abcdefghijk"
SUB = "4f1b0c0e-nguoi-dung"
OTHER = "9a8b7c6d-nguoi-khac"
CHAT = 555000111
OTHER_CHAT = 555000222
TY = {"id": CHAT, "type": "private", "first_name": "Ty", "last_name": "Nguyễn", "username": "tynnp"}
AN = {"id": OTHER_CHAT, "type": "private", "first_name": "An"}
GROUP = {"id": -1001234567890, "type": "supergroup", "title": "Phòng Kỹ thuật"}
LINKED = (
    "Đã kết nối với tài khoản tynnp. Bot sẽ gửi tin riêng cho bạn trong chat này. "
    "Gửi /stop để hủy kết nối."
)
WRONG_CODE = "Đường dẫn kết nối không đúng hoặc đã hết hạn. Hãy tạo đường dẫn mới trong ứng dụng."
HOW_TO_LINK = (
    "Để nhận tin riêng, hãy tạo đường dẫn kết nối Telegram trong ứng dụng rồi mở đường dẫn đó."
)
ALREADY_LINKED = "Chat này đã được kết nối. Gửi /stop để hủy kết nối."
UNLINKED = "Đã hủy kết nối. Bot không gửi tin riêng cho bạn nữa."
NOT_LINKED = "Chat này chưa kết nối với tài khoản nào."
CONFLICT_DETAIL = (
    "Telegram trả về mã 409: Conflict: terminated by other getUpdates request; "
    "make sure that only one bot instance is running"
)
STOPPING = "Không nhận được tin từ Telegram: service core đang dừng"


class FakeConnection:
    def __init__(self, database):
        self.database = database

    def run(self, query):
        self.database.queries.append(query)
        if query in self.database.failures:
            raise self.database.failures.pop(query)

    async def fetchval(self, query, *args):
        self.run(query)
        if query == STORED:
            return self.database.receiver["next_offset"]
        assert query == OWNER
        return self.database.owner(*args)

    async def fetchrow(self, query, hashed):
        self.run(query)
        assert query == CLAIM
        code = self.database.codes.get(hashed)
        if code is None or not code["valid"]:
            return None
        del self.database.codes[hashed]
        return {"sub": code["sub"], "account": code["account"]}

    async def execute(self, query, *args):
        self.run(query)
        database = self.database
        if query == SET_CLAIMS:
            database.claims = json.loads(args[0])
        elif query == SEAL_CLAIMS:
            database.actor = database.claims["sub"]
        elif query == ADVANCE:
            database.receiver["next_offset"] = args[0]
        elif query == RECORD:
            offset, status, error = args
            database.receiver |= {"next_offset": offset, "status": status, "error": error}
            database.receiver["checks"] += 1
        elif query == EXPIRE:
            database.codes = {key: code for key, code in database.codes.items() if code["valid"]}
        elif query == CLEAR:
            codes = database.codes.items()
            database.codes = {key: code for key, code in codes if code["sub"] != args[0]}
        elif query == MOVE:
            chat_id, sub = args
            for other in [other for other, link in database.links.items() if other != sub]:
                if database.links[other]["chat_id"] == chat_id:
                    database.change("DELETE", other)
        elif query == LINK:
            sub, chat_id, name = args
            assert database.owner(chat_id) in (None, sub)
            database.change("UPDATE" if sub in database.links else "INSERT", sub)
            database.links[sub] = {"chat_id": chat_id, "telegram_name": name}
        else:
            assert query == UNLINK
            database.change("DELETE", database.owner(*args))


class FakeDatabase:
    def __init__(self):
        self.codes = {}
        self.links = {}
        self.receiver = {"next_offset": 0, "status": None, "error": None, "checks": 0}
        self.audit = []
        self.queries = []
        self.failures = {}
        self.claims = None
        self.actor = None

    def add_code(self, code=CODE, sub=SUB, account="tynnp", valid=True):
        self.codes[code_hash(code)] = {"sub": sub, "account": account, "valid": valid}

    def add_link(self, sub=SUB, chat_id=CHAT, name="Ty Nguyễn (@tynnp)"):
        self.links[sub] = {"chat_id": chat_id, "telegram_name": name}

    def owner(self, chat_id):
        return next((sub for sub, link in self.links.items() if link["chat_id"] == chat_id), None)

    def change(self, operation, sub):
        self.audit.append((self.actor, operation, sub))
        if operation == "DELETE":
            del self.links[sub]

    @asynccontextmanager
    async def transaction(self):
        saved = copy.deepcopy((self.codes, self.links, self.receiver, self.audit))
        self.claims, self.actor = None, None
        try:
            yield FakeConnection(self)
        except BaseException:
            self.codes, self.links, self.receiver, self.audit = saved
            raise
        finally:
            self.claims, self.actor = None, None


class FakeTelegram:
    def __init__(self):
        self.polls = []
        self.offsets = []
        self.waits = []
        self.outcomes = []
        self.sent = []
        self.aborted = False
        self.waiting = threading.Event()
        self.released = threading.Event()

    def updates(self, offset, wait):
        self.offsets.append(offset)
        self.waits.append(wait)
        if self.polls:
            return self.polls.pop(0)
        self.waiting.set()
        self.released.wait(5)
        return Updates(RETRY, [], STOPPING)

    def send_to(self, chat_id, message):
        self.sent.append((chat_id, message))
        return self.outcomes.pop(0) if self.outcomes else Outcome(SENT, str(len(self.sent)))

    def abort(self):
        self.aborted = True
        self.released.set()


@pytest.fixture
def database():
    return FakeDatabase()


@pytest.fixture
def telegram():
    return FakeTelegram()


@pytest.fixture
def receiver(database, telegram):
    return Receiver(database, telegram)


def received(*updates):
    return Updates(RECEIVED, list(updates))


def private(update_id, text, chat=TY):
    return {"update_id": update_id, "message": {"message_id": 1, "chat": chat, "text": text}}


def member(update_id, chat, status):
    change = {"chat": chat, "old_chat_member": {"status": "member"}}
    return {
        "update_id": update_id,
        "my_chat_member": change | {"new_chat_member": {"status": status}},
    }


def work(receiver):
    return asyncio.run(receiver.work())


def replies_of(telegram):
    return [(chat_id, message["text"]) for chat_id, message in telegram.sent]


def messages_of(caplog, level=logging.WARNING):
    return [record.getMessage() for record in caplog.records if record.levelno == level]


async def wait_for(condition, timeout=5):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)


def test_code_is_stored_as_sha256_hash():
    assert code_hash(CODE) == hashlib.sha256(CODE.encode()).digest()


@pytest.mark.parametrize(
    ("text", "command"),
    [
        (f"/start {CODE}", ("/start", CODE)),
        ("/start", ("/start", "")),
        (f"/start@saigonos_bot {CODE}", ("/start", CODE)),
        ("  /STOP  ", ("/stop", "")),
        ("/start  hai  phan ", ("/start", "hai  phan")),
        ("", ("", "")),
    ],
    ids=["co-ma", "khong-ma", "co-ten-bot", "chu-hoa", "nhieu-khoang-trang", "rong"],
)
def test_command_and_argument_come_from_text(text, command):
    assert command_of(text) == command


@pytest.mark.parametrize(
    ("chat", "name"),
    [
        (TY, "Ty Nguyễn (@tynnp)"),
        ({"first_name": " Ty ", "last_name": 7}, "Ty"),
        ({"username": "tynnp"}, "@tynnp"),
        ({"first_name": "A" * 400}, "A" * 300),
        ({}, str(CHAT)),
    ],
    ids=["ho-ten-va-username", "chi-co-ten", "chi-co-username", "ten-qua-dai", "khong-co-ten"],
)
def test_telegram_name_comes_from_names_of_chat(chat, name):
    assert name_of(chat, CHAT) == name


def test_start_with_code_links_chat_to_account_of_code(database, telegram, receiver):
    database.add_code()
    telegram.polls.append(received(private(7, f"/start {CODE}")))

    wait = work(receiver)

    assert wait == 0
    assert database.links == {SUB: {"chat_id": CHAT, "telegram_name": "Ty Nguyễn (@tynnp)"}}
    assert database.codes == {}
    assert database.audit == [(SUB, "INSERT", SUB)]
    assert replies_of(telegram) == [(CHAT, LINKED)]
    assert telegram.sent[0][1] == {"text": LINKED}
    assert receiver.offset == 8
    assert database.receiver == {"next_offset": 8, "status": "ok", "error": None, "checks": 1}


def test_code_links_only_once(database, telegram, receiver):
    database.add_code()
    telegram.polls.append(received(private(7, f"/start {CODE}"), private(8, f"/start {CODE}", AN)))

    work(receiver)

    assert database.links == {SUB: {"chat_id": CHAT, "telegram_name": "Ty Nguyễn (@tynnp)"}}
    assert replies_of(telegram) == [(CHAT, LINKED), (OTHER_CHAT, WRONG_CODE)]


def test_linking_ends_other_unused_codes_of_account(database, telegram, receiver):
    database.add_code()
    database.add_code("Ma-thu-hai-cua-tai-khoan")
    database.add_code("Ma-cua-nguoi-khac", OTHER)
    telegram.polls.append(
        received(private(7, f"/start {CODE}"), private(8, "/start Ma-thu-hai-cua-tai-khoan", AN))
    )

    work(receiver)

    assert database.links == {SUB: {"chat_id": CHAT, "telegram_name": "Ty Nguyễn (@tynnp)"}}
    assert list(database.codes) == [code_hash("Ma-cua-nguoi-khac")]
    assert replies_of(telegram) == [(CHAT, LINKED), (OTHER_CHAT, WRONG_CODE)]


def test_expired_code_is_refused_and_removed(database, telegram, receiver):
    database.add_code(valid=False)
    database.add_code("Ma-khac-con-han", OTHER)
    telegram.polls.append(received(private(7, f"/start {CODE}")))

    work(receiver)

    assert database.links == {}
    assert list(database.codes) == [code_hash("Ma-khac-con-han")]
    assert replies_of(telegram) == [(CHAT, WRONG_CODE)]


@pytest.mark.parametrize(
    "code", ["../khong-hop-le", "A" * 65, "mã-có-dấu"], ids=["dau-cham", "qua-dai", "co-dau"]
)
def test_code_with_other_characters_is_refused_without_lookup(database, telegram, receiver, code):
    telegram.polls.append(received(private(7, f"/start {code}")))

    work(receiver)

    assert replies_of(telegram) == [(CHAT, WRONG_CODE)]
    assert EXPIRE not in database.queries
    assert CLAIM not in database.queries


def test_start_without_code_tells_how_to_link_or_that_chat_is_linked(database, telegram, receiver):
    database.add_link(OTHER, OTHER_CHAT, "An")
    telegram.polls.append(received(private(7, "/start"), private(8, "/start", AN)))

    work(receiver)

    assert replies_of(telegram) == [(CHAT, HOW_TO_LINK), (OTHER_CHAT, ALREADY_LINKED)]
    assert database.audit == []


def test_chat_linked_to_other_account_moves_to_account_of_code(database, telegram, receiver):
    database.add_link(OTHER, CHAT, "Ty")
    database.add_code()
    telegram.polls.append(received(private(7, f"/start {CODE}")))

    work(receiver)

    assert database.links == {SUB: {"chat_id": CHAT, "telegram_name": "Ty Nguyễn (@tynnp)"}}
    assert database.audit == [(SUB, "DELETE", OTHER), (SUB, "INSERT", SUB)]


def test_account_linked_to_other_chat_moves_to_new_chat(database, telegram, receiver):
    database.add_link(SUB, OTHER_CHAT, "An")
    database.add_code()
    telegram.polls.append(received(private(7, f"/start {CODE}")))

    work(receiver)

    assert database.links == {SUB: {"chat_id": CHAT, "telegram_name": "Ty Nguyễn (@tynnp)"}}
    assert database.audit == [(SUB, "UPDATE", SUB)]


def test_stop_unlinks_chat(database, telegram, receiver):
    database.add_link()
    database.add_link(OTHER, OTHER_CHAT, "An")
    telegram.polls.append(received(private(7, "/stop")))

    work(receiver)

    assert database.links == {OTHER: {"chat_id": OTHER_CHAT, "telegram_name": "An"}}
    assert database.audit == [(SUB, "DELETE", SUB)]
    assert replies_of(telegram) == [(CHAT, UNLINKED)]


def test_stop_without_link_says_chat_is_not_linked(database, telegram, receiver):
    telegram.polls.append(received(private(7, "/stop@saigonos_bot")))

    work(receiver)

    assert replies_of(telegram) == [(CHAT, NOT_LINKED)]
    assert database.audit == []


def test_blocking_bot_unlinks_chat_without_reply(database, telegram, receiver):
    database.add_link()
    telegram.polls.append(received(member(7, TY, "kicked")))

    work(receiver)

    assert database.links == {}
    assert database.audit == [(SUB, "DELETE", SUB)]
    assert telegram.sent == []
    assert receiver.offset == 8


def test_unblocking_bot_changes_nothing(database, telegram, receiver):
    database.add_link()
    telegram.polls.append(received(member(7, TY, "member")))

    work(receiver)

    assert SUB in database.links
    assert (database.audit, telegram.sent, receiver.offset) == ([], [], 8)


def test_other_private_messages_get_no_reply(database, telegram, receiver):
    sticker = {"update_id": 9, "message": {"chat": TY, "sticker": {"file_id": "abc"}}}
    telegram.polls.append(received(private(7, "Xin chào"), private(8, "/help"), sticker))

    work(receiver)

    assert telegram.sent == []
    assert (receiver.offset, database.receiver["next_offset"]) == (10, 10)


def test_group_commands_are_not_handled_and_each_group_is_logged_once(
    database, telegram, receiver, caplog
):
    database.add_code()
    in_topic = {"chat": GROUP, "text": "/start", "is_topic_message": True, "message_thread_id": 7}
    added = member(13, {"id": -100999, "type": "group", "title": "Nhóm mới"}, "member")
    telegram.polls.append(
        received(
            {"update_id": 10, "message": {"chat": GROUP, "text": f"/start@saigonos_bot {CODE}"}},
            {"update_id": 11, "message": in_topic},
            {"update_id": 12, "message": {"chat": GROUP, "text": "/stop", "message_thread_id": 9}},
            added,
        )
    )

    work(receiver)

    assert (database.links, list(database.codes), telegram.sent) == ({}, [code_hash(CODE)], [])
    assert messages_of(caplog) == [
        'Bot Telegram nhận tin từ nhóm "Phòng Kỹ thuật". Mã nhóm là -1001234567890',
        'Bot Telegram nhận tin từ nhóm "Phòng Kỹ thuật". Mã nhóm là -1001234567890, mã chủ đề là 7',
        'Bot Telegram nhận tin từ nhóm "Nhóm mới". Mã nhóm là -100999',
    ]
    assert receiver.offset == 14


def test_updates_without_chat_or_number_change_nothing(database, telegram, receiver):
    telegram.polls.append(
        received({"update_id": "7", "message": {"chat": TY}}, {"update_id": 8, "message": {}})
    )

    work(receiver)

    assert (telegram.sent, receiver.offset, database.receiver["next_offset"]) == ([], 9, 9)


def test_offset_is_kept_until_telegram_confirms_updates(database, telegram, receiver):
    telegram.polls += [received(private(7, "a"), private(8, "b")), received(), received()]

    for _ in range(3):
        work(receiver)

    assert telegram.offsets == [0, 9, 0]
    assert database.receiver["next_offset"] == 0
    assert database.queries.count(STORED) == 1


def test_first_reading_after_start_does_not_wait_so_state_is_recorded_at_once(
    database, telegram, receiver
):
    telegram.polls += [received(), received()]

    work(receiver)
    checks = database.receiver["checks"]
    work(receiver)

    assert (telegram.waits, checks) == ([0, 50], 1)


def test_stored_offset_is_used_after_restart(database, telegram):
    database.receiver["next_offset"] = 42
    telegram.polls.append(received())

    work(Receiver(database, telegram))

    assert telegram.offsets == [42]


def test_conflict_is_recorded_and_logged_once_then_read_again_after_a_minute(
    database, telegram, receiver, caplog
):
    telegram.polls += [Updates(CONFLICT, [], CONFLICT_DETAIL)] * 2

    waits = [work(receiver), work(receiver)]
    recorded = dict(database.receiver)
    telegram.polls.append(received())
    waits.append(work(receiver))

    assert waits == [60, 60, 0]
    assert recorded == {
        "next_offset": 0,
        "status": "conflict",
        "error": CONFLICT_DETAIL,
        "checks": 2,
    }
    assert (database.receiver["status"], database.receiver["error"]) == ("ok", None)
    assert messages_of(caplog) == [
        f"{CONFLICT_DETAIL}. Có nơi khác đang đọc tin của bot này hoặc bot đang có webhook. "
        "Service core sẽ thử lại việc đọc tin của bot sau 60 giây",
        "Service core đã đọc được tin của bot Telegram trở lại",
    ]


def test_connection_errors_wait_longer_each_time_up_to_ten_minutes(
    database, telegram, receiver, caplog
):
    detail = "Không nhận được tin từ Telegram: timed out"
    telegram.polls += [Updates(RETRY, [], detail)] * 6

    waits = [work(receiver) for _ in range(6)]

    assert waits == [5, 30, 120, 600, 600, 600]
    assert (database.receiver["status"], database.receiver["error"]) == ("error", detail)
    assert messages_of(caplog) == [
        f"{detail}. Service core sẽ thử lại việc đọc tin của bot sau 5 giây"
    ]


def test_reading_again_after_errors_starts_waits_from_five_seconds(telegram, receiver):
    error = Updates(RETRY, [], "Không nhận được tin từ Telegram: timed out")
    telegram.polls += [error, error, received(), error]

    assert [work(receiver) for _ in range(4)] == [5, 30, 0, 5]


def test_refused_reading_is_logged_as_error_and_tried_again_after_ten_minutes(
    database, telegram, receiver, caplog
):
    detail = "Telegram trả về mã 401: Unauthorized"
    telegram.polls.append(Updates(FAILED, [], detail))

    assert work(receiver) == 600
    assert messages_of(caplog, logging.ERROR) == [
        f"{detail}. Service core sẽ thử lại việc đọc tin của bot sau 600 giây"
    ]
    assert (database.receiver["status"], database.receiver["error"]) == ("error", detail)


def test_wait_asked_by_telegram_is_kept(telegram, receiver, caplog):
    detail = "Telegram trả về mã 429: Too Many Requests: retry after 3"
    telegram.polls.append(Updates(WAIT, [], detail, 3))

    assert work(receiver) == 3
    assert messages_of(caplog) == [
        f"{detail}. Service core sẽ thử lại việc đọc tin của bot sau 3 giây"
    ]


def test_reply_to_blocked_chat_unlinks_it(database, telegram, receiver):
    database.add_code()
    telegram.outcomes.append(
        Outcome(BLOCKED, "Telegram trả về mã 403: Forbidden: bot was blocked by the user")
    )
    telegram.polls.append(received(private(7, f"/start {CODE}")))

    work(receiver)

    assert database.links == {}
    assert database.audit == [(SUB, "INSERT", SUB), (SUB, "DELETE", SUB)]


def test_failed_reply_is_logged_and_reading_goes_on(database, telegram, receiver, caplog):
    telegram.outcomes.append(Outcome(RETRY, "Không gửi được lời gọi tới Telegram: timed out"))
    telegram.polls.append(received(private(7, "/stop"), private(8, "/stop")))

    assert work(receiver) == 0
    assert replies_of(telegram) == [(CHAT, NOT_LINKED)] * 2
    assert messages_of(caplog) == [
        f"Không trả lời được tin trong chat {CHAT} của bot Telegram: "
        "Không gửi được lời gọi tới Telegram: timed out"
    ]


@pytest.mark.parametrize(
    "error",
    [
        asyncpg.CheckViolationError("vi phạm ràng buộc"),
        asyncpg.StringDataRightTruncationError("dài"),
    ],
    ids=["rang-buoc", "du-lieu"],
)
def test_update_breaking_rules_of_table_is_skipped(database, telegram, receiver, caplog, error):
    database.add_code()
    database.failures[LINK] = error
    telegram.polls.append(received(private(7, f"/start {CODE}"), private(8, "/stop")))

    work(receiver)

    assert (database.links, list(database.codes), database.audit) == ({}, [code_hash(CODE)], [])
    assert replies_of(telegram) == [(CHAT, NOT_LINKED)]
    assert (receiver.offset, database.receiver["next_offset"]) == (9, 9)
    assert messages_of(caplog) == [
        f"Không xử lý được tin 7 của bot Telegram nên bỏ qua tin này: {error}"
    ]


def test_database_error_keeps_update_for_next_reading(database, telegram, receiver):
    database.add_code()
    database.failures[CLAIM] = ConnectionResetError("mất kết nối")
    telegram.polls.append(received(private(7, f"/start {CODE}")))

    with pytest.raises(ConnectionResetError):
        work(receiver)

    assert (database.links, list(database.codes)) == ({}, [code_hash(CODE)])
    assert database.receiver["next_offset"] == 0
    assert telegram.sent == []


def test_errors_are_logged_and_offset_is_read_again(database, telegram, monkeypatch, caplog):
    monkeypatch.setattr(telegram_receiver, "RETRY_DELAYS", (0.01,))
    database.receiver["next_offset"] = 42
    database.failures[RECORD] = ConnectionResetError("mất kết nối")
    telegram.polls.append(received(private(42, "Xin chào")))
    receiver = Receiver(database, telegram)

    async def scenario():
        task = asyncio.create_task(receiver.run())
        try:
            await wait_for(telegram.waiting.is_set)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())

    assert telegram.offsets == [42, 43]
    assert messages_of(caplog, logging.ERROR) == [
        "Đọc tin của bot Telegram bị lỗi. Service sẽ thử lại sau 0.01 giây"
    ]


def test_stopping_ends_waiting_long_poll_at_once(telegram, receiver):
    telegram.polls.append(received())

    async def scenario():
        task = asyncio.create_task(receiver.run())
        await wait_for(telegram.waiting.is_set)
        started = time.monotonic()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        return time.monotonic() - started

    assert asyncio.run(scenario()) < 2
    assert telegram.aborted
    assert telegram.offsets == [0, 0]
