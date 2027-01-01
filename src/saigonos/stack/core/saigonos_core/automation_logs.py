# SPDX-License-Identifier: Apache-2.0
import json
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from saigonos_core.console import Admin
from saigonos_core.manifest import NAME_LENGTH, NAME_PATTERN
from saigonos_core.patterns import SQL_NAME_PATTERN

PAGE = 50
ENTITIES = "SELECT manifest -> 'entities' FROM core.apps WHERE name = $1 AND applied_at IS NOT NULL"
SUMMARY = """
SELECT table_name, automation, max(created_at) AS last_at,
    count(*) FILTER (WHERE status = 'failed') AS failed
FROM core.automation_runs WHERE app = $1 GROUP BY table_name, automation
"""
OFF = "SELECT table_name, automation FROM core.automation_switches WHERE app = $1"
TURN_OFF = """
INSERT INTO core.automation_switches (app, table_name, automation) VALUES ($1, $2, $3)
ON CONFLICT DO NOTHING
"""
TURN_ON = """
DELETE FROM core.automation_switches WHERE app = $1 AND table_name = $2 AND automation = $3
"""
RUNS = """
SELECT id, table_name AS table, automation, title, row_id AS row, status, code, error, created_at
FROM core.automation_runs
WHERE app = $1 AND ($2::text IS NULL OR status = $2) AND ($3::bigint IS NULL OR id < $3)
ORDER BY id DESC LIMIT $4
"""
AGAIN = """
UPDATE core.automation_runs AS runs
SET code = NULL, error = NULL, finished_at = NULL,
    status = CASE WHEN EXISTS (
        SELECT FROM core.automation_calls AS calls
        WHERE calls.run_id = runs.id AND calls.step = runs.step AND calls.answer IS NULL
    ) THEN 'calling' ELSE 'waiting' END
WHERE runs.app = $1 AND runs.status = 'failed' AND ($2::bigint IS NULL OR runs.id = $2)
    AND (runs.table_name, runs.automation) IN (SELECT * FROM unnest($3::text[], $4::text[]))
RETURNING runs.id
"""
ASK_AGAIN = """
UPDATE core.automation_calls SET failures = 0, next_attempt_at = now(), sending = false
WHERE run_id = ANY ($1) AND answer IS NULL
"""
WAKE = "SELECT pg_notify('automation_runs', ''), pg_notify('automation_calls', '')"
NO_AUTOMATION = "Không tìm thấy việc tự động này"
NO_RUN = "Không còn lần chạy bị lỗi nào chạy lại được"

router = APIRouter(prefix="/console/api", include_in_schema=False)

AppName = Annotated[str, Path(pattern=NAME_PATTERN, max_length=NAME_LENGTH)]
SqlName = Annotated[str, Path(pattern=SQL_NAME_PATTERN, max_length=63)]
Status = Literal["waiting", "calling", "done", "failed", "stopped"]


class AutomationState(BaseModel):
    table: str
    name: str
    off: bool
    last_at: datetime | None
    failed: int


class Automations(BaseModel):
    entities: list[dict[str, Any]]
    automations: list[AutomationState]


class Switch(BaseModel):
    off: bool


class Run(BaseModel):
    id: int
    table: str
    automation: str
    title: str
    row: int | None
    status: Status
    code: str | None
    error: str | None
    created_at: datetime


class Retry(BaseModel):
    run: Annotated[int, Field(ge=1)] | None = None


async def entities_of(connection: Any, name: str) -> list[dict[str, Any]]:
    return json.loads(await connection.fetchval(ENTITIES, name) or "[]")


def named(entities: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [
        (entity["name"], item["name"])
        for entity in entities
        for item in entity.get("automations", [])
    ]


@router.get("/apps/{name}/automations")
async def list_automations(name: AppName, request: Request, admin: Admin) -> Automations:
    async with request.app.state.database.service_session(admin) as connection:
        entities = await entities_of(connection, name)
        found = await connection.fetch(SUMMARY, name)
        off = {tuple(row) for row in await connection.fetch(OFF, name)}
    seen = {(row["table_name"], row["automation"]): row for row in found}
    states = []
    for key in named(entities):
        row = seen.get(key)
        last_at, failed = (row["last_at"], row["failed"]) if row else (None, 0)
        states.append(
            AutomationState(
                table=key[0], name=key[1], off=key in off, last_at=last_at, failed=failed
            )
        )
    return Automations(entities=entities, automations=states)


@router.put("/apps/{name}/automations/{table}/{automation}", status_code=204)
async def switch_automation(
    name: AppName,
    table: SqlName,
    automation: SqlName,
    switch: Switch,
    request: Request,
    admin: Admin,
) -> None:
    async with request.app.state.database.service_session(admin) as connection:
        if (table, automation) not in named(await entities_of(connection, name)):
            raise HTTPException(404, NO_AUTOMATION)
        await connection.execute(TURN_OFF if switch.off else TURN_ON, name, table, automation)


@router.get("/apps/{name}/automation-runs")
async def list_runs(
    name: AppName,
    request: Request,
    admin: Admin,
    status: Annotated[Status | None, Query()] = None,
    before: Annotated[int | None, Query(ge=1)] = None,
) -> list[Run]:
    async with request.app.state.database.service_session(admin) as connection:
        rows = await connection.fetch(RUNS, name, status, before, PAGE)
    return [Run(**row) for row in rows]


@router.post("/apps/{name}/automation-runs/retry", status_code=202)
async def retry_runs(name: AppName, retry: Retry, request: Request, admin: Admin) -> list[int]:
    async with request.app.state.database.service_session(admin) as connection:
        known = named(await entities_of(connection, name))
        tables, automations = [key[0] for key in known], [key[1] for key in known]
        rows = await connection.fetch(AGAIN, name, retry.run, tables, automations)
        if not rows:
            raise HTTPException(404, NO_RUN)
        await connection.execute(ASK_AGAIN, [row["id"] for row in rows])
        await connection.execute(WAKE)
    return [row["id"] for row in rows]
