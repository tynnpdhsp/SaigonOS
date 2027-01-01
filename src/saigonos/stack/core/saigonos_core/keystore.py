# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import logging
import re
import sys
import time
from collections.abc import Callable
from typing import Any, NamedTuple

import asyncpg
from starlette.concurrency import run_in_threadpool

from saigonos_core import smtp, telegram
from saigonos_core.openbao import (
    OpenBao,
    OpenBaoError,
    OpenBaoUnavailableError,
    Stored,
    from_environment,
)

REFRESH = 60
VALUE = "value"
APPS = "apps"
TELEGRAM = "channels/telegram"
EMAIL = "channels/email"
SET = "set"
REUSE = "reuse"
DELETE = "delete"
IMPORT = "import"
COMMAND = "Lệnh saigonos"
LONGEST = 4096
PRINTABLE = re.compile(r"[!-~](?:[ -~]*[!-~])?")
NOT_PRINTABLE = "Khóa chỉ gồm chữ không dấu, chữ số và ký hiệu, không có khoảng trắng ở hai đầu"
TOO_LONG = f"Khóa dài tối đa {LONGEST} ký tự"
LOCK = "SELECT pg_advisory_xact_lock('core.key_changes'::regclass::oid::integer, hashtext($1))"
RECORD = """
INSERT INTO core.key_changes (path, version, action, changed_by, changed_name)
VALUES ($1, $2, $3, $4, $5)
"""
SETTINGS = {
    TELEGRAM: {
        "TELEGRAM_BOT_TOKEN": "bot_token",
        "TELEGRAM_CHAT_ID": "chat_id",
        "TELEGRAM_TOPIC_ID": "topic_id",
        "TELEGRAM_RECEIVE": "receive",
    },
    EMAIL: {
        "SMTP_HOST": "host",
        "SMTP_PORT": "port",
        "SMTP_SECURITY": "security",
        "SMTP_USERNAME": "username",
        "SMTP_PASSWORD": "password",
        "SMTP_FROM": "sender",
        "SMTP_FROM_NAME": "name",
    },
}
CHECKS: dict[str, Callable[[dict[str, str]], Any]] = {
    TELEGRAM: telegram.checked,
    EMAIL: smtp.checked,
}

logger = logging.getLogger(__name__)


class Known(NamedTuple):
    stored: Stored | None
    until: float


class Actor(NamedTuple):
    sub: str | None
    name: str | None


def key_path(app: str, key: str) -> str:
    return f"{APPS}/{app}/{key}"


def value_problem(value: str) -> str | None:
    if len(value) > LONGEST:
        return TOO_LONG
    return None if PRINTABLE.fullmatch(value) else NOT_PRINTABLE


class KeyStore:
    def __init__(
        self,
        vault: OpenBao,
        refresh: float = REFRESH,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.vault = vault
        self.refresh = refresh
        self.clock = clock
        self.known: dict[str, Known] = {}
        self.changes = 0

    def expire(self) -> None:
        self.changes += 1
        self.known = {path: Known(known.stored, 0) for path, known in self.known.items()}

    async def read(self, path: str) -> Stored | None:
        known = self.known.get(path)
        if known is not None and self.clock() < known.until:
            return known.stored
        changes = self.changes
        try:
            stored = await run_in_threadpool(self.vault.read, path)
        except OpenBaoUnavailableError as error:
            if known is None:
                raise
            logger.warning("%s. Service core dùng tiếp giá trị đã đọc trước đó", error)
            return known.stored
        until = self.clock() + self.refresh if changes == self.changes else 0
        self.known[path] = Known(stored, until)
        return stored

    async def app_key(self, app: str, key: str) -> str:
        stored = await self.read(key_path(app, key))
        return stored.data.get(VALUE, "") if stored else ""

    # Ghi OpenBao trước vì audit log khóa chung cho tới hết transaction
    async def save(
        self,
        connection: asyncpg.Connection,
        path: str,
        data: dict[str, str],
        action: str,
        actor: Actor,
    ) -> int:
        await connection.execute(LOCK, path)
        version = await run_in_threadpool(self.vault.write, path, data)
        await connection.execute(RECORD, path, version, action, *actor)
        self.expire()
        return version

    async def remove(self, connection: asyncpg.Connection, path: str, actor: Actor) -> bool:
        await connection.execute(LOCK, path)
        stored = await run_in_threadpool(self.vault.read, path)
        if stored is None:
            return False
        await run_in_threadpool(self.vault.delete, path)
        await connection.execute(RECORD, path, stored.version, DELETE, *actor)
        self.expire()
        return True


async def put(
    store: KeyStore, connection: asyncpg.Connection, path: str, data: dict[str, str]
) -> None:
    current = await store.read(path)
    if current is None or current.data != data:
        async with connection.transaction():
            await store.save(connection, path, data, IMPORT, Actor(None, COMMAND))


async def bring_in(
    store: KeyStore, connection: asyncpg.Connection, given: dict[str, Any]
) -> dict[str, list[str]]:
    saved: list[str] = []
    problems: list[str] = []
    for item in given.get("keys", []):
        name = item["key"]
        problem = value_problem(item["value"])
        if problem is not None:
            problems.append(f"{name}: {problem}")
            continue
        await put(store, connection, key_path(item["app"], name), {VALUE: item["value"]})
        saved.append(name)
    settings = given.get("settings", {})
    for path, fields in SETTINGS.items():
        named = {name: field for name, field in fields.items() if name in settings}
        if not named:
            continue
        current = await store.read(path)
        changed = {field: settings[name] for name, field in named.items()}
        data = (current.data if current else {}) | changed
        try:
            CHECKS[path](data)
        except (telegram.TelegramSettingsError, smtp.SmtpSettingsError) as error:
            problems.append(f"{', '.join(named)}: {error}")
            continue
        await put(store, connection, path, data)
        saved += named
    return {"saved": saved, "problems": problems}


async def overview(store: KeyStore) -> dict[str, Any]:
    vault = store.vault
    apps = {}
    for folder in await run_in_threadpool(vault.names, APPS):
        app = folder.rstrip("/")
        names = await run_in_threadpool(vault.names, f"{APPS}/{app}")
        apps[app] = [name for name in names if await store.app_key(app, name)]
    channels = {}
    for path, check in CHECKS.items():
        stored = await store.read(path)
        data = stored.data if stored else {}
        try:
            ready, problem = check(data) is not None, None
        except (telegram.TelegramSettingsError, smtp.SmtpSettingsError) as error:
            ready, problem = False, str(error)
        channels[path] = {"ready": ready, "problem": problem}
        if path == TELEGRAM:
            channels[path]["receive"] = ready and telegram.receive_of(data.get("receive", ""))
    return {"apps": apps, "channels": channels}


async def forget(store: KeyStore, connection: asyncpg.Connection, app: str) -> list[str]:
    names = await run_in_threadpool(store.vault.names, f"{APPS}/{app}")
    for name in names:
        path = key_path(app, name)
        async with connection.transaction():
            await store.remove(connection, path, Actor(None, None))
        await run_in_threadpool(store.vault.forget, path)
    return names


async def run(arguments: list[str]) -> Any:
    store = KeyStore(from_environment())
    if arguments == ["status"]:
        return await overview(store)
    connection = await asyncpg.connect(timeout=10, statement_cache_size=0)
    try:
        if arguments == ["import"]:
            return await bring_in(store, connection, json.load(sys.stdin))
        return await forget(store, connection, arguments[1])
    finally:
        await connection.close()


def main(arguments: list[str]) -> int:
    forgets = len(arguments) == 2 and arguments[0] == "forget"
    if arguments not in (["status"], ["import"]) and not forgets:
        print("Cách dùng: status | import | forget ỨNG_DỤNG", file=sys.stderr)
        return 2
    try:
        answer = asyncio.run(run(arguments))
    except (OpenBaoError, asyncpg.PostgresError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(answer, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
