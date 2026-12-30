# SPDX-License-Identifier: Apache-2.0
import asyncio
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from saigonos_core import people
from saigonos_core.app_database import ApplyError
from saigonos_core.people import DROP_ROLES, LEFT, SAVE_PEOPLE, SAVE_ROLES, directory_of, save


def user(name, **changes):
    fields = {"id": f"id-{name}", "username": name, "enabled": True}
    return fields | {"lastName": "Trần", "firstName": name.capitalize()} | changes


class FakeKeycloak:
    def __init__(self, users, holders=None, groups=None, members=None, composites=None):
        self.users = users
        self.holders = holders or {}
        self.groups = groups or {}
        self.members = members or {}
        self.composites = composites or {}
        self.calls = []

    def call(self, method, path, body=None, missing_ok=False):
        parts = urlsplit(path)
        query = {key: value[0] for key, value in parse_qs(parts.query).items()}
        self.calls.append((method, parts.path))
        found = self.answer([unquote(part) for part in parts.path.strip("/").split("/")])
        first = int(query.get("first", 0))
        return found[first : first + int(query.get("max", len(found) or 1))]

    def answer(self, parts):
        match parts:
            case ["users"]:
                return self.users
            case ["roles"]:
                roles = {*self.holders, *self.groups, *self.composites}
                return [{"name": role, "composite": role in self.composites} for role in roles]
            case ["roles", role, "composites", "realm"]:
                return [{"name": name} for name in self.composites[role]]
            case ["roles", role, "users"]:
                return [{"id": f"id-{name}"} for name in self.holders.get(role, [])]
            case ["roles", role, "groups"]:
                return [{"id": group} for group in self.groups.get(role, [])]
            case ["groups", group, "members"]:
                return [{"id": f"id-{name}"} for name in self.members.get(group, [])]
            case ["groups", group, "children"]:
                return [{"id": name} for name in self.members if name.startswith(f"{group}/")]


def test_name_unit_and_state_come_from_account():
    users = [
        user("anh", attributes={"unit": ["Phòng Kế toán"]}, email=" anh@example.com "),
        user("dat", lastName=None, firstName=" ", enabled=False, attributes={"unit": [" "]}),
    ]

    found, held = directory_of(FakeKeycloak(users), [])

    assert found == [
        ("id-anh", "anh", "Trần Anh", "Phòng Kế toán", True, "anh@example.com"),
        ("id-dat", "dat", "dat", None, False, None),
    ]
    assert held == []


def test_roles_given_directly_by_group_and_by_wider_role_all_count():
    names = ["anh", "ban", "chi", "dung", "em"]
    keycloak = FakeKeycloak(
        [user(name) for name in names],
        holders={"don.duyet": ["anh"], "giam-doc": ["ban"], "tong": ["em"], "khac": ["dung"]},
        groups={"don.duyet": ["phong"]},
        members={"phong": ["chi"], "phong/to": ["dung"], "khac": ["em"]},
        composites={"giam-doc": ["don.duyet"], "tong": ["giam-doc"]},
    )

    _, held = directory_of(keycloak, ["don.duyet", "don.xem"])

    assert held == [("don.duyet", f"id-{name}") for name in names]


def test_long_lists_are_read_page_by_page(monkeypatch):
    monkeypatch.setattr(people, "PAGE", 2)
    names = ["anh", "ban", "chi", "dung", "em"]
    keycloak = FakeKeycloak([user(name) for name in names], holders={"don.duyet": names})

    found, held = directory_of(keycloak, ["don.duyet"])

    assert [person.username for person in found] == names
    assert len(held) == 5
    assert keycloak.calls.count(("GET", "/users")) == 3


def test_account_that_vanished_between_calls_is_left_out():
    keycloak = FakeKeycloak([user("anh")], holders={"don.duyet": ["anh", "da-xoa"]})

    assert directory_of(keycloak, ["don.duyet"]).held == [("don.duyet", "id-anh")]


class FakeConnection:
    def __init__(self):
        self.done = []

    def transaction(self):
        return self

    async def __aenter__(self):
        self.done.append("begin")

    async def __aexit__(self, *details):
        self.done.append("commit")

    async def execute(self, query, *arguments):
        self.done.append((query, *arguments))


def test_everything_is_written_in_one_transaction():
    connection = FakeConnection()
    keycloak = FakeKeycloak([user("anh")], holders={"don.duyet": ["anh"]})

    asyncio.run(save(connection, directory_of(keycloak, ["don.duyet"])))

    assert connection.done == [
        "begin",
        (SAVE_PEOPLE, ["id-anh"], ["anh"], ["Trần Anh"], [None], [True], [None]),
        (LEFT, ["id-anh"]),
        (DROP_ROLES, ["don.duyet"], ["id-anh"]),
        (SAVE_ROLES, ["don.duyet"], ["id-anh"]),
        "commit",
    ]


def test_empty_directory_is_written_too():
    connection = FakeConnection()

    asyncio.run(save(connection, directory_of(FakeKeycloak([]), [])))

    assert connection.done[1] == (SAVE_PEOPLE, [], [], [], [], [], [])


def test_unreachable_keycloak_is_told():
    class Down:
        def call(self, *arguments, **options):
            raise ApplyError("Không kết nối được Keycloak.")

    with pytest.raises(ApplyError):
        directory_of(Down(), [])
