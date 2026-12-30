# SPDX-License-Identifier: Apache-2.0
import asyncio
from collections.abc import Iterator
from typing import Any, NamedTuple
from urllib.parse import urlencode

import asyncpg

from saigonos_core.app_keycloak import AdminApi, segment

PAGE = 200
UNIT = "unit"
ROLES = """
SELECT DISTINCT role ->> 'name' AS name
FROM core.apps, jsonb_array_elements(apps.manifest -> 'roles') AS role ORDER BY 1
"""
SAVE_PEOPLE = """
INSERT INTO core.people (id, username, full_name, unit, active, email)
SELECT * FROM unnest($1::text[], $2::text[], $3::text[], $4::text[], $5::boolean[], $6::text[])
ON CONFLICT (id) DO UPDATE
SET username = excluded.username, full_name = excluded.full_name, unit = excluded.unit,
    active = excluded.active, email = excluded.email
WHERE (people.username, people.full_name, people.unit, people.active, people.email)
    IS DISTINCT FROM (
        excluded.username, excluded.full_name, excluded.unit, excluded.active, excluded.email
    )
"""
LEFT = "UPDATE core.people SET active = false WHERE active AND id <> ALL ($1::text[])"
SAVE_ROLES = """
INSERT INTO core.people_roles (role, person)
SELECT held.role, held.person FROM unnest($1::text[], $2::text[]) AS held (role, person)
JOIN core.people ON people.id = held.person
ON CONFLICT DO NOTHING
"""
DROP_ROLES = """
DELETE FROM core.people_roles
WHERE (role, person) NOT IN (SELECT * FROM unnest($1::text[], $2::text[]))
"""


class Person(NamedTuple):
    id: str
    username: str
    full_name: str
    unit: str | None
    active: bool
    email: str | None


class Directory(NamedTuple):
    people: list[Person]
    held: list[tuple[str, str]]


def pages(keycloak: AdminApi, path: str, **query: str) -> Iterator[dict[str, Any]]:
    first = 0
    while True:
        found = keycloak.call("GET", f"{path}?{urlencode({**query, 'first': first, 'max': PAGE})}")
        yield from found or []
        if len(found or []) < PAGE:
            return
        first += PAGE


def person_of(item: dict[str, Any]) -> Person:
    names = [str(item.get(key) or "").strip() for key in ("lastName", "firstName")]
    units = (item.get("attributes") or {}).get(UNIT) or []
    unit = str(units[0]).strip() if units else ""
    name = " ".join(filter(None, names)) or item["username"]
    email = str(item.get("email") or "").strip() or None
    return Person(
        item["id"], item["username"], name, unit or None, bool(item.get("enabled")), email
    )


def containers(keycloak: AdminApi) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for role in pages(keycloak, "/roles", briefRepresentation="true"):
        if role.get("composite"):
            path = f"/roles/{segment(role['name'])}/composites/realm"
            for child in keycloak.call("GET", path) or []:
                found.setdefault(child["name"], set()).add(role["name"])
    return found


def members(keycloak: AdminApi, groups: list[str]) -> set[str]:
    found: set[str] = set()
    waiting = list(groups)
    while waiting:
        path = f"/groups/{segment(waiting.pop())}"
        brief = {"briefRepresentation": "true"}
        found |= {item["id"] for item in pages(keycloak, f"{path}/members", **brief)}
        waiting += [child["id"] for child in pages(keycloak, f"{path}/children", **brief)]
    return found


def holders(keycloak: AdminApi, role: str, inside: dict[str, set[str]]) -> set[str]:
    found: set[str] = set()
    waiting, seen = [role], set()
    while waiting:
        name = waiting.pop()
        if name in seen:
            continue
        seen.add(name)
        waiting += inside.get(name, ())
        path = f"/roles/{segment(name)}"
        found |= {item["id"] for item in pages(keycloak, f"{path}/users")}
        found |= members(keycloak, [group["id"] for group in pages(keycloak, f"{path}/groups")])
    return found


def directory_of(keycloak: AdminApi, roles: list[str]) -> Directory:
    people = [person_of(item) for item in pages(keycloak, "/users", briefRepresentation="false")]
    known = {person.id for person in people}
    inside = containers(keycloak) if roles else {}
    held = [
        (role, person)
        for role in roles
        for person in sorted(holders(keycloak, role, inside) & known)
    ]
    return Directory(people, held)


async def save(connection: asyncpg.Connection, found: Directory) -> None:
    columns = [list(column) for column in zip(*found.people, strict=True)] or [[]] * 6
    pairs = [[pair[side] for pair in found.held] for side in (0, 1)]
    async with connection.transaction():
        await connection.execute(SAVE_PEOPLE, *columns)
        await connection.execute(LEFT, columns[0])
        await connection.execute(DROP_ROLES, *pairs)
        await connection.execute(SAVE_ROLES, *pairs)


async def app_roles(connection: asyncpg.Connection) -> list[str]:
    return [row["name"] for row in await connection.fetch(ROLES)]


async def refresh(connection: asyncpg.Connection, keycloak: AdminApi) -> None:
    roles = await app_roles(connection)
    await save(connection, await asyncio.to_thread(directory_of, keycloak, roles))
