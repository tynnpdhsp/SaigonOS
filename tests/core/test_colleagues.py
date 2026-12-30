# SPDX-License-Identifier: Apache-2.0
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from uuid import uuid4

import asyncpg
import pytest
from fastapi.testclient import TestClient

from saigonos_core.colleagues import (
    COMMENT,
    COMMENTS,
    DELEGATE,
    DELEGATIONS,
    DROP,
    END,
    NO_COMMENT,
    NO_DELEGATION,
    PEOPLE,
    SHOWN,
)
from saigonos_core.main import create_app

NOW = datetime(2026, 12, 30, 8, 0, tzinfo=UTC)
WANTED = {"receiver": "dat", "from_day": "2026-12-30", "to_day": "2027-01-05"}
CALLS = [
    ("GET", "/people", None),
    ("GET", "/delegations", None),
    ("POST", "/delegations", WANTED),
    ("DELETE", "/delegations/3", None),
    ("GET", "/rows/don/7/comments", None),
    ("POST", "/rows/don/7/comments", {"body": "Nhờ xem giúp"}),
    ("DELETE", "/comments/4", None),
]


class FakeConnection:
    def __init__(self, replies, calls):
        self.replies = replies
        self.calls = calls

    async def answer(self, query, *arguments):
        self.calls.append((query, arguments))
        found = self.replies.get(query)
        if isinstance(found, Exception):
            raise found
        return found

    fetch = answer
    fetchval = answer


class FakeOffice:
    def __init__(self):
        self.replies = {}
        self.calls = []
        self.callers = []

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def session(self, caller):
        self.callers.append((caller.role, caller.claims["sub"]))
        yield FakeConnection(self.replies, self.calls)


def refusal(status, text):
    error = asyncpg.PostgresError(text)
    error.sqlstate = f"PT{status}"
    return error


@pytest.fixture
def office():
    return FakeOffice()


@pytest.fixture
def client(settings, office, scans, steps, deliveries):
    app = create_app(settings, office, scans=scans, steps=steps, deliveries=deliveries)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def caller(realm):
    return {"Authorization": f"Bearer {realm.token()}"}


@pytest.mark.parametrize(("method", "path", "body"), CALLS)
def test_every_call_needs_a_signed_in_user(client, office, method, path, body):
    assert client.request(method, path, json=body).status_code == 401
    assert office.callers == []


def test_people_are_searched_as_the_caller(client, office, caller, realm):
    found = [{"id": f"n{index}", "full_name": "Lê Đạt", "unit": None} for index in range(SHOWN + 1)]
    office.replies[PEOPLE] = found

    reply = client.get("/people", params={"q": "dat"}, headers=caller)

    assert reply.json() == found[:SHOWN]
    assert office.calls == [(PEOPLE, ("dat", SHOWN + 1))]
    assert office.callers == [("authenticated", realm.subject)]


def test_delegation_is_made_listed_and_ended(client, office, caller):
    row = {"id": 3, "giver": "anh", "giver_name": "Trần Anh", "receiver": "dat"}
    row |= {"receiver_name": "Lê Đạt", "from_day": date(2026, 12, 30), "to_day": date(2027, 1, 5)}
    row |= {"note": None, "given": True, "active": True}
    office.replies = {DELEGATE: 3, DELEGATIONS: [row], END: True}

    made = client.post("/delegations", json=WANTED, headers=caller)
    listed = client.get("/delegations", headers=caller).json()

    assert (made.status_code, made.json()) == (201, {"id": 3})
    assert office.calls[0][1] == ("dat", date(2026, 12, 30), date(2027, 1, 5), None)
    assert listed == [row | {"from_day": "2026-12-30", "to_day": "2027-01-05"}]
    assert client.delete("/delegations/3", headers=caller).status_code == 204
    office.replies[END] = False
    reply = client.delete("/delegations/3", headers=caller)
    assert (reply.status_code, reply.json()["detail"]) == (404, NO_DELEGATION)


def test_comment_keeps_people_and_files(client, office, caller):
    file = uuid4()
    row = {"id": 4, "author": "anh", "author_name": "Trần Anh", "mine": True, "body": "Nhờ xem"}
    row |= {"mentions": '[{"id": "dat", "full_name": "Lê Đạt"}]', "files": "[]", "created_at": NOW}
    office.replies = {COMMENT: 4, COMMENTS: [row], DROP: False}
    wanted = {"body": "Nhờ xem", "mentions": ["dat"], "files": [str(file)]}

    assert client.post("/rows/don/7/comments", json=wanted, headers=caller).json() == {"id": 4}
    assert office.calls == [(COMMENT, ("don", 7, "Nhờ xem", ["dat"], f'["{file}"]'))]
    [comment] = client.get("/rows/don/7/comments", headers=caller).json()
    assert (comment["mentions"], comment["files"]) == ([{"id": "dat", "full_name": "Lê Đạt"}], [])
    reply = client.delete("/comments/4", headers=caller)
    assert (reply.status_code, reply.json()["detail"]) == (404, NO_COMMENT)


def test_refusals_of_the_database_keep_status_and_words(client, office, caller):
    office.replies[COMMENTS] = refusal(404, "Không tìm thấy dữ liệu này")
    office.replies[DELEGATE] = refusal(409, "Bạn đã ủy quyền cho người này trong khoảng ngày trên")
    office.replies[DELEGATIONS] = asyncpg.UndefinedTableError("hỏng")

    lost = client.get("/rows/don/7/comments", headers=caller)
    twice = client.post("/delegations", json=WANTED, headers=caller)

    assert (lost.status_code, lost.json()["detail"]) == (404, "Không tìm thấy dữ liệu này")
    assert twice.status_code == 409
    assert client.get("/delegations", headers=caller).status_code == 500


def test_file_that_is_not_ready_is_refused(client, office, caller):
    office.replies[COMMENT] = asyncpg.ForeignKeyViolationError("File chưa tải lên xong")

    reply = client.post(
        "/rows/don/7/comments", json={"body": "x", "files": [str(uuid4())]}, headers=caller
    )

    assert (reply.status_code, reply.json()["detail"]) == (422, "File chưa tải lên xong")


@pytest.mark.parametrize("path", ["/rows/Don/7/comments", "/rows/don/0/comments"])
def test_paths_outside_the_model_are_refused(client, office, caller, path):
    assert client.get(path, headers=caller).status_code == 422
    assert office.calls == []
