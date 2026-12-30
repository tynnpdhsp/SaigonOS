# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from datetime import date
from typing import Any, NamedTuple

import asyncpg
from pydantic import TypeAdapter

from saigonos_core.automations import LAST_DAY, Automation, Moment
from saigonos_core.database import SEAL_CLAIMS, SET_CALLER, Database

POLL = 30
CLEAN = 3600
KEEP_DAYS = 90
ROLE = "workflow"
CHANNEL = "automation_runs"
NOW = """
SELECT core.today() AS day,
    to_char(now() AT TIME ZONE core.system_timezone(), 'HH24:MI') AS clock,
    extract(day FROM date_trunc('month', core.today()) + interval '1 month - 1 day')::integer
        AS last_day
"""
APPS = """
SELECT apps.name, entity ->> 'name' AS table_name, entity -> 'automations' AS automations
FROM core.apps, jsonb_array_elements(apps.manifest -> 'entities') AS entity
WHERE apps.removed_at IS NULL AND jsonb_array_length(entity -> 'automations') > 0
"""
QUEUE = "SELECT core.queue_timed($1, $2, $3, $4, $5, $6, $7, $8)"
NEXT = """
SELECT runs.id, runs.app, runs.table_name, runs.title, runs.row_id
FROM core.automation_runs AS runs JOIN core.apps ON apps.name = runs.app
WHERE runs.status = 'waiting' AND apps.removed_at IS NULL ORDER BY runs.id LIMIT 1
"""
PERFORM = "SELECT core.perform_run($1)"
OLD_RUNS = "DELETE FROM core.automation_runs WHERE created_at < now() - make_interval(days => $1)"
OLD_TOUCHES = "DELETE FROM core.automation_touches WHERE made_at < now() - interval '1 hour'"
AUTOMATIONS = TypeAdapter(list[Automation])

logger = logging.getLogger(__name__)


class Due(NamedTuple):
    app: str
    table: str
    automation: Automation
    key: str

    @property
    def scheduled(self) -> bool:
        return self.automation.on.event == "schedule"


def falls_on(moment: Moment, day: date, last_day: int) -> bool:
    if moment.every == "week":
        return day.isoweekday() == moment.on_day
    if moment.every == "month":
        return day.day == min(moment.on_day or LAST_DAY, last_day)
    return True


def due_now(rows: list[Any], day: date, clock: str, last_day: int) -> Iterator[Due]:
    for row in rows:
        for automation in AUTOMATIONS.validate_json(row["automations"]):
            moment = automation.on
            if automation.timed and clock >= moment.at and falls_on(moment, day, last_day):
                key = f"{moment.event}.{day.isoformat()}"
                yield Due(row["name"], row["table_name"], automation, key)


class AutomationRunner:
    def __init__(
        self,
        database: Database,
        poll: float = POLL,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.database = database
        self.poll = poll
        self.clock = clock
        self.clean_at = 0.0
        self.wake = asyncio.Event()
        self.listener: asyncpg.Connection | None = None

    async def run(self) -> None:
        try:
            while True:
                self.wake.clear()
                try:
                    await self.work()
                except Exception:
                    logger.exception(
                        "Chạy việc tự động bị lỗi. Service sẽ thử lại sau %s giây", self.poll
                    )
                with suppress(TimeoutError):
                    async with asyncio.timeout(self.poll):
                        await self.wake.wait()
        finally:
            if self.listener is not None:
                self.listener.terminate()

    async def work(self) -> None:
        if self.listener is None or self.listener.is_closed():
            self.listener = await self.database.listen(CHANNEL, self.wake.set)
        await self.queue()
        while await self.perform_next():
            pass
        if self.clock() >= self.clean_at:
            async with self.database.transaction() as connection:
                await connection.execute(OLD_RUNS, KEEP_DAYS)
                await connection.execute(OLD_TOUCHES)
            self.clean_at = self.clock() + CLEAN

    async def queue(self) -> None:
        async with self.database.transaction() as connection:
            now = await connection.fetchrow(NOW)
            rows = await connection.fetch(APPS)
        for due in due_now(rows, now["day"], now["clock"], now["last_day"]):
            automation = due.automation
            async with self.database.transaction() as connection:
                await connection.execute(
                    QUEUE,
                    due.app,
                    due.table,
                    automation.name,
                    automation.title,
                    due.key,
                    now["day"],
                    due.scheduled,
                    automation.on.once,
                )

    async def perform_next(self) -> bool:
        async with self.database.transaction() as connection:
            found = await connection.fetchrow(NEXT)
            if found is None:
                return False
            claims = {"role": ROLE, "azp": found["app"]}
            await connection.execute(SET_CALLER, ROLE, json.dumps(claims))
            await connection.execute(SEAL_CLAIMS)
            problem = await connection.fetchval(PERFORM, found["id"])
        if problem is not None:
            logger.warning(
                "Việc tự động %s của bảng %s trong ứng dụng %s bị lỗi: %s",
                found["title"],
                found["table_name"],
                found["app"],
                problem,
            )
        return True
