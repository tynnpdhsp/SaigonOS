# SPDX-License-Identifier: Apache-2.0
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from saigonos_core.console import Admin
from saigonos_core.patterns import Title

MOST_DAYS = 1000
WEEKLY = "SELECT weekly_off FROM core.work_calendar"
DAYS = "SELECT day, title FROM core.days_off ORDER BY day"
SET_WEEKLY = """
UPDATE core.work_calendar SET weekly_off = $1::smallint[] WHERE weekly_off IS DISTINCT FROM $1
"""
DROP_DAYS = """
DELETE FROM core.days_off
WHERE (day, title) NOT IN (SELECT * FROM unnest($1::date[], $2::text[]))
"""
ADD_DAYS = """
INSERT INTO core.days_off (day, title) SELECT * FROM unnest($1::date[], $2::text[])
ON CONFLICT DO NOTHING
"""
ALL_OFF = "Mỗi tuần phải còn ít nhất một ngày làm việc"
TWICE = "Mỗi ngày nghỉ chỉ được nhập một lần"

router = APIRouter(prefix="/console/api", include_in_schema=False)


class DayOff(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date
    title: Title


class Workdays(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekly_off: list[Annotated[int, Field(ge=1, le=7)]] = Field(max_length=7)
    days: list[DayOff] = Field(max_length=MOST_DAYS)


@router.get("/workdays")
async def get_workdays(request: Request, admin: Admin) -> Workdays:
    async with request.app.state.database.service_session(admin) as connection:
        weekly = await connection.fetchval(WEEKLY)
        days = await connection.fetch(DAYS)
    return Workdays(weekly_off=weekly, days=[DayOff(**row) for row in days])


@router.put("/workdays")
async def set_workdays(wanted: Workdays, request: Request, admin: Admin) -> Workdays:
    weekly = sorted(set(wanted.weekly_off))
    if len(weekly) == 7:
        raise HTTPException(422, ALL_OFF)
    days = [item.day for item in wanted.days]
    if len(set(days)) < len(days):
        raise HTTPException(422, TWICE)
    values = (days, [item.title for item in wanted.days])
    async with request.app.state.database.service_session(admin) as connection:
        await connection.execute(SET_WEEKLY, weekly)
        await connection.execute(DROP_DAYS, *values)
        await connection.execute(ADD_DAYS, *values)
    return Workdays(weekly_off=weekly, days=sorted(wanted.days, key=lambda item: item.day))
