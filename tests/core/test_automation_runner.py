# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import date

import pytest

from saigonos_core import automation_runner as runner
from saigonos_core.automation_runner import AutomationRunner, due_now, falls_on
from saigonos_core.automations import Moment
from saigonos_core.database import SEAL_CLAIMS, SET_CALLER

THURSDAY = date(2026, 12, 31)
NOTIFY = {"kind": "notify", "to": [{"roles": ["muon-do.quan-ly"]}], "title": "Có việc"}


def item(name, **on):
    return {"name": name, "title": f"Việc {name}", "on": on, "do": [NOTIFY]}


ITEMS = [
    item("nhac", event="day", field="han_tra", days=-1, at="08:00"),
    item("tong_hop", event="schedule", every="day", at="09:30", once=True),
    item("da_nhan", event="create"),
]


class FakeDatabase:
    def __init__(self, *items):
        self.items = items
        self.clock = "08:00"
        self.waiting = []
        self.problems = {}
        self.queued = []
        self.executed = []
        self.listeners = []
        self.failures = 0

    @asynccontextmanager
    async def transaction(self):
        if self.failures:
            self.failures -= 1
            raise OSError("mất kết nối")
        yield self

    async def listen(self, channel, callback):
        assert channel == "automation_runs"
        self.listeners.append(callback)
        return self

    def is_closed(self):
        return False

    def terminate(self):
        self.listeners.clear()

    async def fetchrow(self, query):
        if query == runner.NOW:
            return {"day": THURSDAY, "clock": self.clock, "last_day": 31}
        assert query == runner.NEXT
        return self.waiting[0] if self.waiting else None

    async def fetch(self, query):
        assert query == runner.APPS
        automations = json.dumps(list(self.items))
        return [{"name": "muon-do", "table_name": "phieu", "automations": automations}]

    async def fetchval(self, query, run):
        assert query == runner.PERFORM
        self.waiting.pop(0)
        return self.problems.get(run)

    async def execute(self, query, *values):
        if query == runner.QUEUE:
            self.queued.append(values)
        else:
            self.executed.append((query, *values))


def run_of(number):
    return {
        "id": number,
        "app": "muon-do",
        "table_name": "phieu",
        "title": f"Việc {number}",
        "row_id": 7,
    }


@pytest.mark.parametrize(
    ("moment", "day", "last_day", "expected"),
    [
        ({"every": "day"}, THURSDAY, 31, True),
        ({"every": "week", "on_day": 4}, THURSDAY, 31, True),
        ({"every": "week", "on_day": 5}, THURSDAY, 31, False),
        ({"every": "month", "on_day": 31}, THURSDAY, 31, True),
        ({"every": "month", "on_day": 31}, date(2027, 2, 28), 28, True),
        ({"every": "month", "on_day": 31}, date(2027, 2, 27), 28, False),
        ({"every": "month", "on_day": 15}, date(2027, 2, 15), 28, True),
    ],
)
def test_schedule_falls_on_its_days(moment, day, last_day, expected):
    assert falls_on(Moment(event="schedule", **moment), day, last_day) is expected


def test_only_timed_automations_become_due_after_their_hour():
    rows = [{"name": "muon-do", "table_name": "phieu", "automations": json.dumps(ITEMS)}]
    early = list(due_now(rows, THURSDAY, "07:59", 31))
    middle = [due.automation.name for due in due_now(rows, THURSDAY, "08:00", 31)]
    late = [(due.key, due.scheduled) for due in due_now(rows, THURSDAY, "23:59", 31)]
    assert (early, middle) == ([], ["nhac"])
    assert late == [("day.2026-12-31", False), ("schedule.2026-12-31", True)]


def test_due_rows_are_queued_then_performed_as_the_system():
    database = FakeDatabase(*ITEMS)
    database.clock = "10:00"
    database.waiting = [run_of(1), run_of(2)]
    asyncio.run(AutomationRunner(database).work())
    assert database.queued == [
        ("muon-do", "phieu", "nhac", "Việc nhac", "day.2026-12-31", THURSDAY, False, False),
        (
            "muon-do",
            "phieu",
            "tong_hop",
            "Việc tong_hop",
            "schedule.2026-12-31",
            THURSDAY,
            True,
            True,
        ),
    ]
    callers = [values for query, *values in database.executed if query == SET_CALLER]
    assert callers == [["workflow", '{"role": "workflow", "azp": "muon-do"}']] * 2
    assert database.executed.count((SEAL_CLAIMS,)) == 2
    assert database.waiting == []


def test_failed_run_is_told_and_the_next_one_still_runs(caplog):
    database = FakeDatabase()
    database.waiting = [run_of(1), run_of(2)]
    database.problems = {1: "thiếu giá trị"}
    asyncio.run(AutomationRunner(database).work())
    assert database.waiting == []
    [record] = caplog.records
    assert record.getMessage() == (
        "Việc tự động Việc 1 của bảng phieu trong ứng dụng muon-do bị lỗi: thiếu giá trị"
    )


def test_old_runs_are_removed_once_an_hour():
    now = [100.0]
    database = FakeDatabase()
    worker = AutomationRunner(database, clock=lambda: now[0])

    async def rounds():
        for seconds in (0, 60, runner.CLEAN):
            now[0] += seconds
            await worker.work()

    asyncio.run(rounds())
    assert database.executed == [(runner.OLD_RUNS, 90), (runner.OLD_TOUCHES,)] * 2


def test_worker_wakes_on_notice_and_survives_lost_connections(caplog):
    database = FakeDatabase()
    database.failures = 1
    worker = AutomationRunner(database, poll=0.01)

    async def scene():
        task = asyncio.create_task(worker.run())
        while "Chạy việc tự động bị lỗi" not in caplog.text:
            await asyncio.sleep(0.001)
        worker.poll = 60
        database.waiting = [run_of(1)]
        while not database.listeners:
            await asyncio.sleep(0.001)
        database.listeners[0]()
        while database.waiting:
            await asyncio.sleep(0.001)
            database.listeners[0]()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(asyncio.wait_for(scene(), 5))
    assert database.listeners == []
