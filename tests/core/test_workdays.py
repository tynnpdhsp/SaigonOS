# SPDX-License-Identifier: Apache-2.0
from contextlib import asynccontextmanager
from datetime import date

import pytest
from fastapi.testclient import TestClient

from saigonos_core.main import create_app
from saigonos_core.workdays import (
    ADD_DAYS,
    ALL_OFF,
    DAYS,
    DROP_DAYS,
    SET_WEEKLY,
    TWICE,
    WEEKLY,
)

PATH = "/console/api/workdays"
ADMIN = {
    "azp": "console",
    "amr": ["pwd", "otp"],
    "realm_access": {"roles": ["authenticated", "admin"]},
}
NATIONAL = {"day": "2027-09-02", "title": "Quốc khánh"}
NEW_YEAR = {"day": "2027-01-01", "title": "Tết Dương lịch"}


class FakeCalendar:
    def __init__(self):
        self.weekly = []
        self.days = {}

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def service_session(self, caller):
        yield self

    async def fetchval(self, query):
        assert query == WEEKLY
        return self.weekly

    async def fetch(self, query):
        assert query == DAYS
        return [{"day": day, "title": title} for day, title in sorted(self.days.items())]

    async def execute(self, query, *values):
        if query == SET_WEEKLY:
            [self.weekly] = values
            return
        wanted = dict(zip(*values, strict=True))
        if query == DROP_DAYS:
            self.days = {day: title for day, title in self.days.items() if wanted.get(day) == title}
        else:
            assert query == ADD_DAYS
            self.days = wanted | self.days


@pytest.fixture
def calendar():
    return FakeCalendar()


@pytest.fixture
def client(settings, calendar, scans, steps, deliveries):
    app = create_app(settings, calendar, scans=scans, steps=steps, deliveries=deliveries)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def admin(realm):
    return {"Authorization": f"Bearer {realm.token(**ADMIN)}"}


def test_calendar_starts_without_any_day_off(client, admin):
    assert client.get(PATH, headers=admin).json() == {"weekly_off": [], "days": []}


def test_days_are_kept_in_order_and_replaced_as_a_whole(client, calendar, admin):
    calendar.days = {date(2027, 4, 30): "Ngày Chiến thắng"}
    wanted = {"weekly_off": [7, 6, 7], "days": [NATIONAL, NEW_YEAR]}

    reply = client.put(PATH, json=wanted, headers=admin)

    assert reply.json() == {"weekly_off": [6, 7], "days": [NEW_YEAR, NATIONAL]}
    assert client.get(PATH, headers=admin).json() == reply.json()


@pytest.mark.parametrize(
    ("wanted", "text"),
    [
        ({"weekly_off": [1, 2, 3, 4, 5, 6, 7], "days": []}, ALL_OFF),
        ({"weekly_off": [], "days": [NATIONAL, NATIONAL]}, TWICE),
    ],
    ids=["nghi-ca-tuan", "trung-ngay"],
)
def test_calendar_that_cannot_work_is_refused(client, admin, wanted, text):
    reply = client.put(PATH, json=wanted, headers=admin)

    assert (reply.status_code, reply.json()["detail"]) == (422, text)


@pytest.mark.parametrize(
    "changes",
    [{}, {**ADMIN, "amr": ["pwd"]}, {**ADMIN, "azp": "nghi-phep"}],
    ids=["khong-phai-quan-tri", "chua-nhap-otp", "token-cua-ung-dung"],
)
def test_only_admins_with_otp_use_the_calendar(client, realm, changes):
    headers = {"Authorization": f"Bearer {realm.token(**changes)}"}

    assert client.get(PATH, headers=headers).status_code == 403
