# SPDX-License-Identifier: Apache-2.0
import json
from contextlib import asynccontextmanager

import asyncpg
import pytest
from fastapi.testclient import TestClient

from saigonos_core.main import create_app
from saigonos_core.screen_settings import KEEP, MINE

PLACE = "/screens/don_nghi.cho_duyet"


class FakeDesk:
    def __init__(self):
        self.reply = "{}"
        self.calls = []

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def session(self, caller):
        assert caller.authenticated
        yield self

    async def execute(self, query, *arguments):
        self.calls.append((query, *arguments))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    fetchval = execute


@pytest.fixture
def desk():
    return FakeDesk()


@pytest.fixture
def client(settings, desk, scans, steps, deliveries):
    app = create_app(settings, desk, scans=scans, steps=steps, deliveries=deliveries)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def caller(realm):
    return {"Authorization": f"Bearer {realm.token()}"}


def test_settings_belong_to_a_signed_in_user(client, desk):
    assert client.get("/screens").status_code == 401
    assert client.put(PLACE, json={}).status_code == 401
    assert desk.calls == []


def test_only_what_was_chosen_is_kept(client, desk, caller):
    wanted = {"columns": ["loai"], "filters": [{"title": "Gấp", "query": "loc=nhan.eq.gap"}]}
    assert client.put(PLACE, json=wanted, headers=caller).status_code == 204
    assert client.put("/screens/don_nghi", json={"sort": []}, headers=caller).status_code == 204
    [(query, place, kept), last] = desk.calls
    assert (query, place, json.loads(kept)) == (KEEP, "don_nghi.cho_duyet", wanted)
    assert last == (KEEP, "don_nghi", "{}")


def test_kept_settings_are_listed_by_screen(client, desk, caller):
    desk.reply = '{"don_nghi": {"sort": ["-tu_ngay"]}}'
    assert client.get("/screens", headers=caller).json() == {"don_nghi": {"sort": ["-tu_ngay"]}}
    assert desk.calls == [(MINE,)]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/screens/Don", {}),
        ("/screens/don.cho.duyet", {}),
        (PLACE, {"color": "red"}),
        (PLACE, {"columns": ["x"] * 21}),
        (PLACE, {"filters": [{"title": "", "query": ""}]}),
    ],
    ids=["ten-bang", "ten-man-hinh", "truong-la", "nhieu-cot", "bo-loc-khong-ten"],
)
def test_other_shapes_are_refused(client, desk, caller, path, body):
    assert client.put(path, json=body, headers=caller).status_code == 422
    assert desk.calls == []


def test_refusal_of_the_database_is_passed_on(client, desk, caller):
    error = asyncpg.PostgresError("Chỉ người dùng của ứng dụng dùng được chức năng này")
    error.sqlstate = "PT403"
    desk.reply = error
    reply = client.get("/screens", headers=caller)
    assert (reply.status_code, reply.json()["detail"]) == (403, error.args[0])
