# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import h11
import pytest

from saigonos_core import service_calls as module
from saigonos_core.external import FINISH, LOCK, RECENT, START
from saigonos_core.openbao import OpenBaoUnavailableError
from saigonos_core.outbound import OutboundError
from saigonos_core.service_calls import ServiceCalls

APP = "gop-y"
KEY = "GOP_Y_AI_KEY"
CALL = {
    "kind": "call",
    "service": "ai",
    "method": "POST",
    "path": "/chat",
    "json": {"hoi": "{noi_dung}"},
    "results": [{"field": "tom_tat", "path": "kq"}],
}
MANIFEST = {
    "services": [
        {
            "name": "ai",
            "url": "https://ai.example.com/v1",
            "key": KEY,
            "header": "Authorization",
            "prefix": "Bearer ",
            "calls": [{"method": "POST", "path": "/chat"}, {"method": "GET", "path": "/tra/*"}],
        }
    ],
    "entities": [
        {
            "name": "y_kien",
            "title": "Ý kiến",
            "fields": [
                {"name": "noi_dung", "title": "Nội dung"},
                {"name": "tom_tat", "title": "Tóm tắt"},
            ],
            "access": [{"roles": ["gop-y.quan-ly"], "allow": ["read"]}],
            "automations": [
                {"name": "viec", "title": "Việc", "on": {"event": "create"}, "do": [CALL]}
            ],
        }
    ],
}


class FakeDatabase:
    def __init__(self):
        self.manifest = json.loads(json.dumps(MANIFEST))
        self.waiting = []
        self.cut = []
        self.done = []
        self.calls = []
        self.recent = {"calls": 0, "wait": None}
        self.heard = []

    def add(self, failures=0, step=1):
        row = {"id": 7, "app": APP, "table_name": "y_kien", "automation": "viec", "title": "Việc"}
        given = json.dumps({"noi_dung": {"value": "Máy mờ", "text": "Máy mờ"}})
        self.waiting.append(row | {"step": step, "given": given, "failures": failures})

    async def listen(self, channel, callback):
        self.heard.append(channel)
        return SimpleNamespace(is_closed=lambda: False, terminate=lambda: None)

    @asynccontextmanager
    async def transaction(self):
        yield self

    async def fetchrow(self, query, *values):
        if query == RECENT:
            return self.recent
        assert query == module.TAKE
        return self.waiting.pop(0) if self.waiting else None

    async def fetchval(self, query, *values):
        if query == module.DUE:
            return None
        if query == module.MANIFEST:
            return json.dumps(self.manifest)
        assert query == START
        self.calls.append(list(values))
        return len(self.calls)

    async def fetch(self, query):
        assert query == module.CUT
        return self.cut

    async def execute(self, query, *values):
        if query in (LOCK, module.WAKE, module.REST):
            return
        if query == FINISH:
            self.calls[values[0] - 1] += values[1:]
            return
        names = {module.ANSWER: "answer", module.LATER: "later", module.FAIL: "fail"}
        if query != module.RESUME:
            self.done.append((names[query], *values))


class FakeExchange:
    def __init__(self, outbound):
        self.outbound = outbound

    async def send(self, method, path, headers, body):
        self.outbound.sent.append((method, path, dict(headers), body))

    async def reply(self):
        if isinstance(self.outbound.answer, Exception):
            raise self.outbound.answer
        status, headers, _ = self.outbound.answer
        return SimpleNamespace(status_code=status, headers=headers)

    async def chunks(self):
        for chunk in self.outbound.answer[2]:
            yield chunk

    def close(self, complete):
        self.outbound.closed.append(complete)


class FakeOutbound:
    timeout = 240

    def __init__(self):
        self.answer = (200, [], [b'{"kq": "Mo', b'"}'])
        self.refusal = None
        self.sent = []
        self.closed = []

    async def open(self, target):
        if self.refusal is not None:
            raise self.refusal
        return FakeExchange(self)


@pytest.fixture
def database():
    return FakeDatabase()


@pytest.fixture
def outbound():
    return FakeOutbound()


@pytest.fixture
def calls(database, keys, vault, outbound):
    vault.write(f"apps/{APP}/{KEY}", {"value": "sk-1"})
    return ServiceCalls(database, keys, outbound)


def work(calls):
    async def once():
        await calls.work()
        while calls.working:
            await asyncio.gather(*calls.working)
            await asyncio.sleep(0)

    asyncio.run(once())


def test_answer_is_kept_for_next_step(calls, database, outbound):
    database.add()

    work(calls)

    assert database.done == [("answer", 7, 1, json.dumps({"tom_tat": "Mo"}))]
    [(method, path, headers, body)] = outbound.sent
    assert (method, path) == ("POST", "/v1/chat")
    assert json.loads(body) == {"hoi": "Máy mờ"}
    assert (headers["Authorization"], headers["host"]) == ("Bearer sk-1", "ai.example.com")
    size = len(body)
    assert database.calls == [
        [APP, "ai", "automation", "POST", "/chat", size, 200, 12, "completed"]
    ]
    assert (outbound.closed, database.heard) == ([True], ["automation_calls"])


@pytest.mark.parametrize(
    ("answer", "wait"),
    [
        ((500, [], [b"loi"]), 5),
        ((503, [(b"retry-after", b"7")], []), 7),
        ((429, [(b"retry-after", b"9999")], []), 600),
        ((429, [(b"retry-after", b"Wed, 21 Oct 2026 07:28:00 GMT")], []), 5),
    ],
    ids=["loi-may-chu", "hen-gio", "hen-qua-lau", "hen-theo-ngay"],
)
def test_busy_service_is_called_again_later(calls, database, outbound, answer, wait):
    database.add()
    outbound.answer = answer

    work(calls)

    assert database.done == [("later", 7, 1, 1, wait)]


def test_service_that_keeps_failing_ends_the_run(calls, database, outbound):
    outbound.answer = (500, [], [b"  dang   bao tri  "])
    for failures in range(4):
        database.add(failures)

    work(calls)

    assert [item[:4] for item in database.done[:3]] == [
        ("later", 7, 1, failures) for failures in (1, 2, 3)
    ]
    assert [item[4] for item in database.done[:3]] == [5, 30, 120]
    assert database.done[3] == ("fail", 7, 1, "Service ai trả về mã 500: dang bao tri")


def test_service_that_cannot_be_reached_is_called_again(calls, database, outbound):
    database.add()
    outbound.refusal = OutboundError(502, "Không kết nối được tới ai.example.com")

    work(calls)

    assert database.done == [("later", 7, 1, 1, 5)]
    assert database.calls[0][-3:] == [None, 0, "failed"]


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (TimeoutError(), "Service ai không trả lời sau 240 giây"),
        (ConnectionResetError("bị ngắt"), "Mất kết nối tới service ai: bị ngắt"),
        (h11.RemoteProtocolError("sai"), "Mất kết nối tới service ai: sai"),
    ],
    ids=["qua-lau", "bi-ngat", "sai-dang"],
)
def test_lost_post_is_not_sent_twice_but_lost_get_is(calls, database, outbound, error, said):
    database.add()
    outbound.answer = error

    work(calls)

    assert database.done == [("fail", 7, 1, said)]
    step = database.manifest["entities"][0]["automations"][0]["do"][0]
    del step["json"]
    step |= {"method": "GET", "path": "/tra/{noi_dung}"}
    database.add()

    work(calls)

    assert database.done[1] == ("later", 7, 1, 1, 5)
    assert outbound.sent[1][1] == "/v1/tra/M%C3%A1y%20m%E1%BB%9D"


def test_answer_over_one_megabyte_is_refused(calls, database, outbound):
    database.add()
    outbound.answer = (200, [], [b"x" * 1048576, b"x"])

    work(calls)

    assert database.done == [("fail", 7, 1, "Service ai trả về nội dung lớn hơn 1 MB")]
    assert outbound.closed == [False]


def test_limit_of_service_delays_call_without_counting_a_failure(calls, database, outbound):
    database.add(failures=2)
    database.recent = {"calls": 20, "wait": 12}

    work(calls)

    assert database.done == [("later", 7, 1, 2, 12.0)]
    assert outbound.sent == []


def test_call_waits_while_openbao_is_down(calls, database, vault):
    database.add()
    vault.problem = OpenBaoUnavailableError("Không gọi được OpenBao")

    work(calls)

    assert database.done == [("later", 7, 1, 1, 5)]


def test_missing_key_and_refused_key_are_told(calls, database, vault, outbound):
    database.add()
    outbound.answer = (403, [], [])
    work(calls)
    vault.delete(f"apps/{APP}/{KEY}")
    calls.keys.expire()
    database.add()

    work(calls)

    assert [item[3] for item in database.done] == [
        f"Service ai từ chối khóa {KEY}",
        f"Service ai chưa có khóa {KEY}. Khóa được nhập trên console",
    ]


@pytest.mark.parametrize("change", ["automations", "services", "do"])
def test_automation_changed_meanwhile_is_told(calls, database, outbound, change):
    database.add()
    entity = database.manifest["entities"][0]
    if change == "do":
        entity["automations"][0]["do"] = [{"kind": "notify", "group": True, "title": "Việc"}]
    elif change == "automations":
        entity["automations"] = []
    else:
        database.manifest["services"] = []

    work(calls)

    assert database.done == [("fail", 7, 1, module.CHANGED)]
    assert outbound.sent == []


def test_call_cut_by_restart_is_told_once(calls, database):
    database.cut = [{"run_id": 7, "step": 1}]

    work(calls)
    work(calls)

    assert database.done == [("fail", 7, 1, module.STOPPED)]


def test_unexpected_error_ends_the_run_with_its_reason(calls, database, outbound, caplog):
    database.add()
    outbound.refusal = RuntimeError("hỏng bất ngờ")

    work(calls)

    assert database.done == [("fail", 7, 1, "Lỗi của service core: hỏng bất ngờ")]
    assert "Lần chạy 7 của việc tự động Việc bị lỗi" in caplog.text


def test_at_most_four_calls_run_together(calls, database, outbound, monkeypatch):
    together = []

    async def slow(job):
        together.append(len(calls.working))
        await asyncio.sleep(0.01)
        return {}

    monkeypatch.setattr(calls, "ask", slow)
    for _ in range(6):
        database.add()

    async def scenario():
        running = asyncio.create_task(calls.run())
        while len(database.done) < 6:
            await asyncio.sleep(0.005)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running

    asyncio.run(scenario())

    assert max(together) <= 4
    assert len(database.done) == 6
