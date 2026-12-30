# SPDX-License-Identifier: Apache-2.0
import asyncio
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

import asyncpg
from starlette.concurrency import run_in_threadpool

from saigonos_core.database import Database
from saigonos_core.flow_bpmn import TARGET, element_of, process_key
from saigonos_core.operaton import Operaton, OperatonError, OperatonUnavailableError
from saigonos_core.workflows import Workflow

CHANNEL = "row_moves"
POLL = 10
CHECK = 300
PAGE = 500
RETRY_DELAYS = (5, 30, 120, 600)
NEVER = datetime(2999, 12, 31, tzinfo=UTC)
NEXT = """
SELECT app, table_name, row_id, version, failures FROM core.row_moves
WHERE next_at <= now() ORDER BY next_at, row_id LIMIT 1
"""
WAIT = "SELECT extract(epoch FROM min(next_at) - now())::float8 FROM core.row_moves"
DONE = """
DELETE FROM core.row_moves
WHERE app = $1 AND table_name = $2 AND row_id = $3 AND version = $4
"""
FAILED = """
UPDATE core.row_moves
SET failures = failures + 1, next_at = now() + make_interval(secs => $4), error = $5
WHERE app = $1 AND table_name = $2 AND row_id = $3
"""
APPS = """
SELECT apps.name, entity ->> 'name' AS table_name, entity -> 'workflow' AS workflow
FROM core.apps, jsonb_array_elements(apps.manifest -> 'entities') AS entity
WHERE apps.removed_at IS NULL AND entity -> 'workflow' IS NOT NULL
"""
ROW = "SELECT state, state_at, due_at FROM core.flow_row($1, $2, $3)"
FLOW = """
SELECT instance_id, definition_id, state, state_at, due_at FROM core.row_flows
WHERE app = $1 AND table_name = $2 AND row_id = $3
"""
KEEP = """
INSERT INTO core.row_flows
    (app, table_name, row_id, instance_id, definition_id, state, state_at, due_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
ON CONFLICT (app, table_name, row_id) DO UPDATE
SET instance_id = excluded.instance_id, definition_id = excluded.definition_id,
    state = excluded.state, state_at = excluded.state_at, due_at = excluded.due_at
"""
FORGET = "DELETE FROM core.row_flows WHERE app = $1 AND table_name = $2 AND row_id = $3"
DRIFT = """
INSERT INTO core.row_moves (app, table_name, row_id)
SELECT $1, $2, found FROM core.flow_drift($1, $2, $3) AS found
ON CONFLICT DO NOTHING
"""
LEFT = """
INSERT INTO core.row_moves (app, table_name, row_id)
SELECT flows.app, flows.table_name, flows.row_id FROM core.row_flows AS flows
JOIN core.apps ON apps.name = flows.app AND apps.removed_at IS NULL
WHERE (flows.app, flows.table_name) NOT IN (SELECT * FROM unnest($1::text[], $2::text[]))
ON CONFLICT DO NOTHING
"""
KNOWN = """
SELECT row_id, instance_id, definition_id, state FROM core.row_flows
WHERE app = $1 AND table_name = $2
"""
AGAIN = """
INSERT INTO core.row_moves (app, table_name, row_id) VALUES ($1, $2, $3) ON CONFLICT DO NOTHING
"""
NO_DEFINITION = "Operaton chưa có quy trình {key} của ứng dụng {app}"
UNKNOWN_STATE = "Trạng thái {state} không có trong quy trình đang dùng"

logger = logging.getLogger(__name__)


class NotReadyError(Exception):
    pass


class Place(NamedTuple):
    app: str
    table: str
    row: int

    @property
    def key(self) -> str:
        return process_key(self.app.replace("-", "_"), self.table)

    @property
    def business_key(self) -> str:
        return f"{self.table}:{self.row}"


def date_variable(moment: datetime) -> dict[str, Any]:
    text = moment.astimezone(UTC).isoformat(timespec="milliseconds")
    return {"value": text.removesuffix("+00:00") + "+0000", "type": "Date"}


def step_key(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y%m%d%H%M%S%f")


def variables_of(place: Place, flow: Workflow, row: Any) -> dict[str, dict[str, Any]]:
    state = flow.state(row["state"])
    deadline = state.deadline if state else None
    due = row["due_at"] or NEVER
    remind = NEVER
    if deadline is not None and deadline.remind is not None and row["due_at"] is not None:
        wanted = row["due_at"] - timedelta(hours=deadline.remind)
        remind = wanted if wanted > row["state_at"] else NEVER
    return {
        "row": {"value": place.row, "type": "Long"},
        "step": {"value": step_key(row["state_at"]), "type": "String"},
        TARGET: {"value": row["state"], "type": "String"},
        "due_at": date_variable(due),
        "remind_at": date_variable(remind),
    }


class Flows:
    def __init__(
        self,
        database: Database,
        operaton: Operaton,
        poll: float = POLL,
        check: float = CHECK,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.database = database
        self.operaton = operaton
        self.poll = poll
        self.every = check
        self.clock = clock
        self.check_at = 0.0
        self.checked: dict[tuple[str, str], Workflow] = {}
        self.wake = asyncio.Event()
        self.listener: asyncpg.Connection | None = None
        self.trouble: str | None = None

    async def run(self) -> None:
        try:
            while True:
                self.wake.clear()
                try:
                    wait = await self.work()
                    self.trouble = None
                except OperatonUnavailableError as error:
                    if str(error) != self.trouble:
                        logger.warning("Quy trình trên Operaton chưa theo kịp dữ liệu: %s", error)
                    self.trouble, wait = str(error), self.poll
                except Exception:
                    logger.exception(
                        "Đưa quy trình tới đúng bước bị lỗi. Service sẽ thử lại sau %s giây",
                        self.poll,
                    )
                    wait = self.poll
                with suppress(TimeoutError):
                    async with asyncio.timeout(wait):
                        await self.wake.wait()
        finally:
            if self.listener is not None:
                self.listener.terminate()

    async def work(self) -> float:
        if self.listener is None or self.listener.is_closed():
            self.listener = await self.database.listen(CHANNEL, self.wake.set)
        flows = await self.known_flows()
        if self.clock() >= self.check_at or flows != self.checked:
            await self.check(flows)
            self.check_at = self.clock() + self.every
            self.checked = flows
        while True:
            async with self.database.transaction() as connection:
                move = await connection.fetchrow(NEXT)
                wait = await connection.fetchval(WAIT) if move is None else 0
            if move is None:
                return self.poll if wait is None else min(max(wait, 0.1), self.poll)
            await self.follow(move, flows)

    async def known_flows(self) -> dict[tuple[str, str], Workflow]:
        async with self.database.transaction() as connection:
            rows = await connection.fetch(APPS)
        return {
            (row["name"], row["table_name"]): Workflow.model_validate_json(row["workflow"])
            for row in rows
        }

    async def follow(self, move: Any, flows: dict[tuple[str, str], Workflow]) -> None:
        place = Place(move["app"], move["table_name"], move["row_id"])
        try:
            await self.put(place, flows.get((place.app, place.table)))
        except (OperatonError, NotReadyError) as error:
            delay = RETRY_DELAYS[min(move["failures"], len(RETRY_DELAYS) - 1)]
            logger.warning(
                "Chưa đưa được quy trình của dòng %s trong bảng %s của ứng dụng %s tới đúng bước, "
                "sẽ thử lại sau %s giây: %s",
                place.row,
                place.table,
                place.app,
                delay,
                error,
            )
            async with self.database.transaction() as connection:
                await connection.execute(FAILED, *place, delay, str(error)[:500])
            return
        async with self.database.transaction() as connection:
            await connection.execute(DONE, *place, move["version"])

    async def put(self, place: Place, flow: Workflow | None) -> None:
        async with self.database.transaction() as connection:
            row = await connection.fetchrow(ROW, *place) if flow else None
            kept = await connection.fetchrow(FLOW, *place)
        if flow is None or row is None:
            if kept is not None:
                await self.drop(place, kept["instance_id"])
            return
        state = flow.state(row["state"])
        if state is None:
            raise NotReadyError(UNKNOWN_STATE.format(state=row["state"]))
        ended = flow.ends(state)
        definition = await run_in_threadpool(self.operaton.latest_definition, place.key, place.app)
        if definition is None:
            raise NotReadyError(NO_DEFINITION.format(key=place.key, app=place.app))
        variables = variables_of(place, flow, row)
        if kept is not None and kept["definition_id"] != definition["id"]:
            await self.drop(place, kept["instance_id"])
            kept = None
        if kept is not None and await self.move(kept, row, flow, variables):
            instance = kept["instance_id"]
        elif ended:
            await self.forget(place)
            return
        else:
            first = None if state is flow.first else element_of(state.name)
            instance = await run_in_threadpool(
                self.operaton.start_at, definition["id"], place.business_key, variables, first
            )
        if ended:
            await self.forget(place)
            return
        values = (instance, definition["id"], row["state"], row["state_at"], row["due_at"])
        async with self.database.transaction() as connection:
            await connection.execute(KEEP, *place, *values)

    async def move(
        self, kept: Any, row: Any, flow: Workflow, variables: dict[str, dict[str, Any]]
    ) -> bool:
        if (kept["state_at"], kept["due_at"]) == (row["state_at"], row["due_at"]):
            return True
        instance = kept["instance_id"]
        wanted = {"processInstanceId": instance}
        tasks = await run_in_threadpool(self.operaton.tasks, wanted, 0, PAGE)
        here = [task for task in tasks if task["taskDefinitionKey"] == element_of(kept["state"])]
        linked = any(
            kept["state"] in action.start and action.to == row["state"] for action in flow.actions
        )
        try:
            if here and linked and kept["state_at"] != row["state_at"]:
                await run_in_threadpool(self.operaton.complete_task, here[0]["id"], variables)
            else:
                target = element_of(row["state"])
                await run_in_threadpool(self.operaton.move_instance, instance, variables, target)
        except OperatonError as error:
            logger.warning("Quy trình %s được bắt đầu lại: %s", instance, error)
            await run_in_threadpool(self.operaton.delete_instance, instance)
            return False
        return True

    async def drop(self, place: Place, instance: str) -> None:
        await run_in_threadpool(self.operaton.delete_instance, instance)
        await self.forget(place)

    async def forget(self, place: Place) -> None:
        async with self.database.transaction() as connection:
            await connection.execute(FORGET, *place)

    async def check(self, flows: dict[tuple[str, str], Workflow]) -> None:
        names = [[key[side] for key in flows] for side in (0, 1)]
        async with self.database.transaction() as connection:
            await connection.execute(LEFT, *names)
            for (app, table), flow in flows.items():
                ended = [state.name for state in flow.states if flow.ends(state)]
                await connection.execute(DRIFT, app, table, ended)
        for app, table in flows:
            await self.compare(app, table)

    async def compare(self, app: str, table: str) -> None:
        key = Place(app, table, 0).key
        latest = await run_in_threadpool(self.operaton.latest_definition, key, app)
        live: dict[str, set[str]] = {}
        for task in await run_in_threadpool(lambda: list(self.live_tasks(app, key))):
            live.setdefault(task["processInstanceId"], set()).add(task["taskDefinitionKey"])
        async with self.database.transaction() as connection:
            kept = {row["instance_id"]: row for row in await connection.fetch(KNOWN, app, table)}
        for instance, row in kept.items():
            old = latest is not None and row["definition_id"] != latest["id"]
            if old or element_of(row["state"]) not in live.get(instance, ()):
                place = Place(app, table, row["row_id"])
                await self.drop(place, instance)
                async with self.database.transaction() as connection:
                    await connection.execute(AGAIN, *place)
        for instance in live.keys() - kept.keys():
            await run_in_threadpool(self.operaton.delete_instance, instance)

    def live_tasks(self, app: str, key: str) -> Iterator[dict[str, Any]]:
        query = {"processDefinitionKey": key, "tenantIdIn": [app]}
        query |= {"sorting": [{"sortBy": "id", "sortOrder": "asc"}]}
        offset = 0
        while True:
            found = self.operaton.tasks(query, offset, PAGE)
            yield from found
            if len(found) < PAGE:
                return
            offset += PAGE
