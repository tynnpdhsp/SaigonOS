# SPDX-License-Identifier: Apache-2.0
import copy
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from saigonos_core import automation_logs as logs
from saigonos_core.main import create_app

LOANS = json.loads(Path(__file__).parents[1].joinpath("automations.json").read_text("utf-8"))
APPS = "/console/api/apps/muon-do"
ADMIN = {
    "azp": "console",
    "amr": ["pwd", "otp"],
    "realm_access": {"roles": ["authenticated", "admin"]},
}
AT = datetime(2026, 12, 30, 1, 0, tzinfo=UTC)


def run(number, table="phieu", automation="da_nhan", status="done", **more):
    known = {"title": "Việc", "row": 1, "code": None, "error": None, "created_at": AT}
    return known | {"id": number, "table": table, "automation": automation, "status": status} | more


class FakeRuns:
    def __init__(self):
        self.entities = copy.deepcopy(LOANS["entities"])
        self.off = set()
        self.runs = [
            run(1),
            run(2, status="failed", code="23514", error="sai"),
            run(3, "do_dung", "bao_hong", status="failed", code="PT422", error="Thiếu giá."),
            run(4, automation="da_bo", status="failed", code="42883", error="không có hàm"),
        ]
        self.woken = 0
        self.asked = []

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def service_session(self, caller):
        yield self

    async def fetchval(self, query, name):
        assert query == logs.ENTITIES
        return json.dumps(self.entities) if name == "muon-do" else None

    async def fetch(self, query, *values):
        if query == logs.OFF:
            return sorted(self.off)
        if query == logs.SUMMARY:
            found = {}
            for item in self.runs:
                key = (item["table"], item["automation"])
                row = found.setdefault(key, {"last_at": AT, "failed": 0})
                row |= {"table_name": key[0], "automation": key[1]}
                row["failed"] += item["status"] == "failed"
            return list(found.values())
        if query == logs.RUNS:
            _, status, before, limit = values
            wanted = [
                item
                for item in reversed(self.runs)
                if status in (None, item["status"]) and (before is None or item["id"] < before)
            ]
            return wanted[:limit]
        assert query == logs.AGAIN
        _, number, tables, automations = values
        known = set(zip(tables, automations, strict=True))
        again = [
            item
            for item in self.runs
            if item["status"] == "failed"
            and number in (None, item["id"])
            and (item["table"], item["automation"]) in known
        ]
        for item in again:
            item["status"] = "waiting"
        return [{"id": item["id"]} for item in again]

    async def execute(self, query, *values):
        if query == logs.WAKE:
            self.woken += 1
        elif query == logs.ASK_AGAIN:
            self.asked += values[0]
        elif query == logs.TURN_OFF:
            self.off.add(values[1:])
        else:
            assert query == logs.TURN_ON
            self.off.discard(values[1:])


@pytest.fixture
def runs():
    return FakeRuns()


@pytest.fixture
def client(settings, runs, scans, steps, deliveries):
    app = create_app(settings, runs, scans=scans, steps=steps, deliveries=deliveries)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def admin(realm):
    return {"Authorization": f"Bearer {realm.token(**ADMIN)}"}


def test_list_has_state_of_every_automation(client, admin):
    found = client.get(f"{APPS}/automations", headers=admin).json()
    titles = ["Đồ dùng", "Phiếu mượn", "Nhật ký", "Biên bản"]
    assert [entity["title"] for entity in found["entities"]] == titles
    states = {(item["table"], item["name"]): item for item in found["automations"]}
    assert len(states) == 11
    assert states["phieu", "da_nhan"]["failed"] == 1
    assert states["phieu", "da_nhan"]["last_at"] == "2026-12-30T01:00:00Z"
    assert states["phieu", "nhac"] == {
        "table": "phieu",
        "name": "nhac",
        "off": False,
        "last_at": None,
        "failed": 0,
    }


def test_automation_is_turned_off_and_on(client, admin, runs):
    path = f"{APPS}/automations/phieu/nhac"
    assert client.put(path, json={"off": True}, headers=admin).status_code == 204
    assert runs.off == {("phieu", "nhac")}
    assert client.put(path, json={"off": False}, headers=admin).status_code == 204
    assert runs.off == set()


def test_unknown_automation_or_app_is_refused(client, admin):
    for path in (f"{APPS}/automations/phieu/la", "/console/api/apps/khac/automations/phieu/nhac"):
        reply = client.put(path, json={"off": True}, headers=admin)
        assert (reply.status_code, reply.json()["detail"]) == (404, logs.NO_AUTOMATION)


def test_log_is_filtered_and_paged(client, admin):
    def shown(query):
        found = client.get(f"{APPS}/automation-runs{query}", headers=admin).json()
        return [item["id"] for item in found]

    assert shown("") == [4, 3, 2, 1]
    assert shown("?status=failed&before=4") == [3, 2]
    reply = client.get(f"{APPS}/automation-runs?status=la", headers=admin)
    assert reply.status_code == 422


def test_failed_runs_are_tried_again_unless_the_automation_is_gone(client, admin, runs):
    def retry(number):
        return client.post(f"{APPS}/automation-runs/retry", json={"run": number}, headers=admin)

    assert (retry(3).status_code, retry(3).status_code) == (202, 404)
    assert retry(None).json() == [2]
    reply = retry(4)
    assert (reply.status_code, reply.json()["detail"]) == (404, logs.NO_RUN)
    assert (runs.woken, runs.asked) == (2, [3, 2])
    assert [item["status"] for item in runs.runs] == ["done", "waiting", "waiting", "failed"]


@pytest.mark.parametrize(
    "changes",
    [{}, {**ADMIN, "amr": ["pwd"]}, {**ADMIN, "azp": "muon-do"}],
    ids=["khong-phai-quan-tri", "chua-nhap-otp", "token-cua-ung-dung"],
)
def test_only_admins_with_otp_read_the_log(client, realm, changes):
    headers = {"Authorization": f"Bearer {realm.token(**changes)}"}
    for path in ("automations", "automation-runs"):
        assert client.get(f"{APPS}/{path}", headers=headers).status_code == 403
