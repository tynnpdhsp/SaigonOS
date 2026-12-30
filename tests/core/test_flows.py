# SPDX-License-Identifier: Apache-2.0
import asyncio
import copy
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from test_workflows import FLOW

from saigonos_core import flows
from saigonos_core.flows import Flows
from saigonos_core.operaton import OperatonError, OperatonUnavailableError

NOW = datetime(2026, 12, 30, 8, 0, tzinfo=UTC)
APP, TABLE = "nghi", "don"
KEY = "nghi.flow_don"


class FakeEngine:
    def __init__(self):
        self.version = 1
        self.instances = {}
        self.calls = []
        self.failure = None

    def latest_definition(self, key, tenant):
        if self.failure:
            raise self.failure
        assert (key, tenant) == (KEY, APP)
        return {"id": f"{key}:{self.version}"} if self.version else None

    def start_at(self, definition, business_key, variables, activity):
        name = f"i{len(self.calls)}"
        self.calls.append(("start", business_key, activity))
        state = variables["target"]["value"]
        self.instances[name] = {"state": state, "variables": variables}
        return name

    def tasks(self, query, offset, limit):
        found = [
            {"id": name, "processInstanceId": name, "taskDefinitionKey": f"s_{item['state']}"}
            for name, item in self.instances.items()
            if query.get("processInstanceId") in (None, name)
        ]
        return found[offset : offset + limit]

    def settle(self, kind, name, variables):
        self.calls.append((kind, name, variables["target"]["value"]))
        if name not in self.instances:
            raise OperatonError(404, "không có quy trình")
        self.instances[name] = {"state": variables["target"]["value"], "variables": variables}
        if self.instances[name]["state"] in ("dong_y", "tu_choi"):
            del self.instances[name]

    def complete_task(self, name, variables):
        self.settle("complete", name, variables)

    def move_instance(self, name, variables, activity):
        self.settle("move", name, variables)

    def delete_instance(self, name):
        self.calls.append(("delete", name))
        self.instances.pop(name, None)


class FakeStore:
    def __init__(self):
        self.flow = copy.deepcopy(FLOW)
        self.rows = {}
        self.moves = {}
        self.kept = {}
        self.callback = None

    def set(self, row, state, minutes=0, due=None):
        at = NOW + timedelta(minutes=minutes)
        self.rows[row] = {"state": state, "state_at": at, "due_at": due}
        self.touch(row)

    def touch(self, row):
        version = self.moves.get(row, {"version": 0})["version"] + 1
        self.moves[row] = {"version": version, "failures": 0, "ready": True}

    async def listen(self, channel, callback):
        assert channel == flows.CHANNEL
        self.callback = callback
        return type(
            "Listener", (), {"is_closed": lambda self: False, "terminate": lambda self: 0}
        )()

    @asynccontextmanager
    async def transaction(self):
        yield self

    async def fetch(self, query, *values):
        if query == flows.APPS:
            if self.flow is None:
                return []
            return [{"name": APP, "table_name": TABLE, "workflow": json.dumps(self.flow)}]
        assert query == flows.KNOWN
        return [{"row_id": row, **item} for row, item in self.kept.items()]

    async def fetchval(self, query):
        assert query == flows.WAIT

    async def fetchrow(self, query, *values):
        if query == flows.NEXT:
            for row, move in self.moves.items():
                if move["ready"]:
                    return {"app": APP, "table_name": TABLE, "row_id": row, **move}
            return None
        found = self.rows if query == flows.ROW else self.kept
        assert query in (flows.ROW, flows.FLOW)
        return found.get(values[2])

    async def execute(self, query, *values):
        if query == flows.DONE:
            if self.moves[values[2]]["version"] == values[3]:
                del self.moves[values[2]]
        elif query == flows.FAILED:
            move = self.moves[values[2]]
            move |= {"failures": move["failures"] + 1, "ready": False, "error": values[4]}
        elif query == flows.KEEP:
            names = ("instance_id", "definition_id", "state", "state_at", "due_at")
            self.kept[values[2]] = dict(zip(names, values[3:], strict=True))
        elif query == flows.FORGET:
            self.kept.pop(values[2], None)
        elif query == flows.DRIFT:
            assert values[2] == ["dong_y", "tu_choi"]
            for row in self.rows.keys() | self.kept.keys():
                item, kept = self.rows.get(row), self.kept.get(row)
                if item and item["state"] in values[2]:
                    item = None
                if item is None and kept is None:
                    continue
                if not (item and kept and all(item[name] == kept[name] for name in item)):
                    self.moves.setdefault(row, {"version": 1, "failures": 0, "ready": True})
        elif query == flows.LEFT:
            for row in self.kept if self.flow is None else ():
                self.touch(row)
        else:
            assert query == flows.AGAIN
            self.touch(values[2])


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def engine():
    return FakeEngine()


@pytest.fixture
def worker(store, engine):
    return Flows(store, engine)


def work(worker):
    return asyncio.run(worker.work())


def states(engine):
    return sorted(item["state"] for item in engine.instances.values())


def test_new_row_starts_and_follows_its_actions(worker, store, engine):
    store.set(7, "soan")
    work(worker)
    store.set(7, "cho_duyet", 5, NOW + timedelta(days=2))
    work(worker)

    assert engine.calls == [("start", "don:7", None), ("complete", "i0", "cho_duyet")]
    variables = engine.instances["i0"]["variables"]
    assert variables["due_at"] == {"value": "2027-01-01T08:00:00.000+0000", "type": "Date"}
    assert variables["remind_at"]["value"] == "2027-01-01T04:00:00.000+0000"
    assert variables["step"]["value"] == "20261230080500000000"
    assert (store.moves, store.kept[7]["state"]) == ({}, "cho_duyet")


def test_finished_row_leaves_nothing_running(worker, store, engine):
    store.set(7, "cho_duyet")
    work(worker)
    store.set(7, "dong_y", 5)
    work(worker)

    assert (engine.instances, store.kept) == ({}, {})
    store.set(8, "dong_y")
    work(worker)
    assert engine.calls[-1] == ("complete", "i0", "dong_y")


def test_state_without_an_action_between_is_reached_by_moving(worker, store, engine):
    store.set(7, "soan")
    work(worker)
    store.set(7, "tu_choi", 5)
    work(worker)

    assert engine.calls[-1] == ("move", "i0", "tu_choi")


def test_new_deadline_replaces_the_timer_in_the_same_state(worker, store, engine):
    store.set(7, "cho_duyet", due=NOW + timedelta(days=2))
    work(worker)
    store.set(7, "cho_duyet", due=NOW + timedelta(days=9))
    work(worker)

    assert engine.calls[-1] == ("move", "i0", "cho_duyet")
    assert store.kept[7]["due_at"] == NOW + timedelta(days=9)


def test_reminder_before_the_state_began_is_not_sent(worker, store, engine):
    store.set(7, "cho_duyet", due=NOW + timedelta(hours=2))
    work(worker)

    assert engine.instances["i0"]["variables"]["remind_at"]["value"].startswith("2999-")


def test_deleted_row_and_dropped_workflow_end_their_processes(worker, store, engine):
    store.set(7, "cho_duyet")
    store.set(8, "cho_duyet")
    work(worker)
    del store.rows[7]
    store.touch(7)
    work(worker)
    assert (states(engine), list(store.kept)) == (["cho_duyet"], [8])

    store.flow = None
    work(worker)
    assert (engine.instances, store.kept) == ({}, {})


def test_new_definition_restarts_running_rows_where_they_are(worker, store, engine):
    store.set(7, "cho_duyet")
    work(worker)
    engine.version = 2
    store.flow["states"][1]["title"] = "Chờ cấp trên"
    work(worker)

    assert engine.calls[-2:] == [("delete", "i0"), ("start", "don:7", "s_cho_duyet")]
    assert store.kept[7]["definition_id"] == f"{KEY}:2"


def test_check_repairs_lost_and_stray_processes(worker, store, engine):
    store.set(7, "cho_duyet")
    work(worker)
    engine.instances = {"la": {"state": "soan", "variables": {}}}
    worker.check_at = 0
    work(worker)

    assert ("delete", "la") in engine.calls
    assert states(engine) == ["cho_duyet"]


def test_process_gone_from_the_engine_is_started_again(worker, store, engine):
    store.set(7, "soan")
    work(worker)
    engine.instances.clear()
    store.set(7, "cho_duyet", 5)
    work(worker)

    assert engine.calls[-1] == ("start", "don:7", "s_cho_duyet")
    assert states(engine) == ["cho_duyet"]


def test_row_waits_for_its_definition(worker, store, engine, caplog):
    engine.version = 0
    store.set(7, "soan")
    work(worker)

    assert store.moves[7]["error"] == "Operaton chưa có quy trình nghi.flow_don của ứng dụng nghi"
    assert "Chưa đưa được quy trình của dòng 7 trong bảng don" in caplog.text


def test_stopped_engine_keeps_the_queue_and_warns_once(store, engine, caplog):
    store.set(7, "soan")
    engine.failure = OperatonUnavailableError("Không kết nối được Operaton")
    worker = Flows(store, engine, poll=0.01)

    async def run():
        task = asyncio.create_task(worker.run())
        await asyncio.sleep(0.1)
        engine.failure = None
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert caplog.text.count("Quy trình trên Operaton chưa theo kịp dữ liệu") == 1
    assert (states(engine), store.moves) == (["soan"], {})


def test_change_during_the_call_is_followed_again(worker, store, engine):
    store.set(7, "soan")
    start = engine.start_at

    def slow(*values):
        store.set(7, "cho_duyet", 5)
        engine.start_at = start
        return start(*values)

    engine.start_at = slow
    work(worker)

    assert states(engine) == ["cho_duyet"]
    assert store.moves == {}
