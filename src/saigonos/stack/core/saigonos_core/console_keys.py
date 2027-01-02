# SPDX-License-Identifier: Apache-2.0
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Any, Literal, NamedTuple

from asyncpg import Connection, Record
from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from saigonos_core import smtp, telegram
from saigonos_core.callers import Caller
from saigonos_core.console import Admin, name_of
from saigonos_core.keystore import (
    CHECKS,
    EMAIL,
    REUSE,
    SET,
    TELEGRAM,
    VALUE,
    Actor,
    KeyStore,
    key_path,
    value_problem,
)
from saigonos_core.manifest import NAME_LENGTH, NAME_PATTERN
from saigonos_core.openbao import OpenBao, OpenBaoError, Stored
from saigonos_core.outcome import SENT, Outcome
from saigonos_core.rotation import KEYS
from saigonos_core.rotation import SERVICES as PASSWORDS

SERVICES = """
SELECT apps.name AS app, apps.title, item ->> 'name' AS service, item ->> 'url' AS url,
    item ->> 'key' AS key, calls.status, calls.outcome, calls.started_at
FROM core.apps
CROSS JOIN LATERAL jsonb_array_elements(apps.manifest -> 'services') AS item
LEFT JOIN LATERAL (
    SELECT status, outcome, started_at FROM core.external_calls
    WHERE app = apps.name AND service = item ->> 'name' AND finished_at IS NOT NULL
    ORDER BY id DESC LIMIT 1
) AS calls ON true
WHERE apps.applied_at IS NOT NULL AND item ->> 'key' IS NOT NULL
ORDER BY apps.title, apps.name, item ->> 'name'
"""
DECLARED = """
SELECT EXISTS (
    SELECT FROM core.apps, jsonb_array_elements(apps.manifest -> 'services') AS item
    WHERE apps.name = $1 AND apps.applied_at IS NOT NULL AND item ->> 'key' = $2
)
"""
LATEST = """
SELECT DISTINCT ON (path) path, action, changed_name, changed_at
FROM core.key_changes ORDER BY path, id DESC
"""
AUTHORS = """
SELECT DISTINCT ON (version) version, action, changed_name
FROM core.key_changes WHERE path = $1 AND action <> 'delete' ORDER BY version, id DESC
"""
ROTATION = """
SELECT every_days, rotated_at, last.id AS failed_job, last.finished_at AS failed_at
FROM core.key_rotation
LEFT JOIN LATERAL (
    SELECT id, status, finished_at FROM core.app_jobs
    WHERE action = 'rotate' AND finished_at IS NOT NULL ORDER BY id DESC LIMIT 1
) AS last ON last.status = 'failed'
"""
SET_SCHEDULE = """
UPDATE core.key_rotation
SET every_days = $1::integer,
    rotated_at = CASE WHEN every_days IS NULL THEN now() ELSE rotated_at END
"""
PATH_PATTERN = r"^(?:apps/[a-z][a-z0-9-]*/[A-Z][A-Z0-9_]*|channels/(?:telegram|email))$"
NO_STORE = "OpenBao chưa sẵn sàng nên chưa đọc hay đổi được khóa. Hãy thử lại sau ít phút"
NO_KEY = "Ứng dụng {app} không khai báo khóa {key}"
NOTHING = "Chưa có khóa nào để xóa"
NO_VERSION = "Không còn bản số {version} của khóa này"
NO_BOT = "Chưa có token của bot nên chưa gửi thử được"
NO_MAIL = "Chưa cấu hình máy chủ SMTP nên chưa gửi thử được"
NO_ADDRESS = "Địa chỉ nhận không phải là một địa chỉ email"
TEST_TITLE = "Tin thử từ SaigonOS"
TEST_BODY = "Quản trị viên {name} gửi tin này từ console để kiểm tra cấu hình."
WRONG = "Cấu hình chưa đúng: {problem}"

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/console/api/keys", include_in_schema=False)

Text = Annotated[str, Field(max_length=255)]
StoredPath = Annotated[str, Path(pattern=PATH_PATTERN, max_length=120)]


class Change(BaseModel):
    changed_at: datetime | None = None
    changed_name: str | None = None


class ServiceKey(Change):
    app: str
    title: str
    service: str
    url: str
    key: str
    ready: bool
    last_status: int | None
    last_outcome: str | None
    last_call_at: datetime | None


class Group(BaseModel):
    title: str
    chat_id: str
    topic_id: str


class TelegramSettings(Change):
    ready: bool
    problem: str | None
    has_token: bool
    chat_id: str
    topic_id: str
    receive: bool
    groups: list[Group]


class EmailSettings(Change):
    ready: bool
    problem: str | None
    host: str
    port: str
    security: str
    username: str
    has_password: bool
    sender: str
    name: str


class Password(Change):
    name: str
    purpose: str
    used_by: list[str]


class Schedule(BaseModel):
    every_days: Literal[30, 90, 180, 365] | None


class Rotation(Schedule):
    rotated_at: datetime
    failed_job: int | None
    failed_at: datetime | None


class KeyList(BaseModel):
    passwords: list[Password]
    rotation: Rotation
    services: list[ServiceKey]
    telegram: TelegramSettings
    email: EmailSettings


class NewKey(BaseModel):
    value: str = Field(min_length=1, max_length=4096)


class NewTelegram(BaseModel):
    bot_token: Text | None = None
    chat_id: Text = ""
    topic_id: Text = ""
    receive: bool = True


class NewEmail(BaseModel):
    host: Text = ""
    port: Text = ""
    security: Text = ""
    username: Text = ""
    password: Text | None = None
    sender: Text = ""
    name: Text = ""


class KeyVersion(Change):
    version: int
    usable: bool
    current: bool
    action: str | None


class Reuse(BaseModel):
    version: int = Field(ge=1)


class Receiver(BaseModel):
    address: Text = ""


class Tested(BaseModel):
    ok: bool
    detail: str


class Session(NamedTuple):
    connection: Connection
    keys: KeyStore
    actor: Actor


@asynccontextmanager
async def opened(request: Request, admin: Caller) -> AsyncIterator[Session]:
    actor = Actor(admin.claims["sub"], name_of(admin.claims))
    try:
        async with request.app.state.database.service_session(admin) as connection:
            yield Session(connection, request.app.state.keys, actor)
    except OpenBaoError as error:
        logger.error("Console không dùng được OpenBao: %s", error)
        raise HTTPException(503, NO_STORE) from None


def state_of(path: str, stored: Stored | None) -> tuple[bool, str | None]:
    try:
        return CHECKS[path](stored.data if stored else {}) is not None, None
    except (telegram.TelegramSettingsError, smtp.SmtpSettingsError) as error:
        return False, WRONG.format(problem=error)


def change_of(latest: dict[str, Record], path: str) -> dict[str, Any]:
    row = latest.get(path)
    return {"changed_at": row["changed_at"], "changed_name": row["changed_name"]} if row else {}


def groups_of(request: Request) -> list[Group]:
    receiver = request.app.state.channels.receiver
    found = receiver.groups.items() if receiver is not None else ()
    return [
        Group(title=title, chat_id=str(chat), topic_id="" if topic is None else str(topic))
        for (chat, topic), title in found
    ]


def made_at(vault: OpenBao) -> dict[str, datetime]:
    found = {name: vault.versions(f"{PASSWORDS}/{name}") for name in KEYS}
    return {name: versions[0].created_at for name, versions in found.items() if versions}


def passwords_of(made: dict[str, datetime], latest: dict[str, Record]) -> list[Password]:
    return [
        Password(
            name=name,
            purpose=key.purpose,
            used_by=list(key.used_by),
            changed_at=made.get(name),
            changed_name=change_of(latest, f"{PASSWORDS}/{name}").get("changed_name"),
        )
        for name, key in KEYS.items()
    ]


@router.get("")
async def list_keys(request: Request, admin: Admin) -> KeyList:
    async with opened(request, admin) as (connection, keys, _):
        latest = {row["path"]: row for row in await connection.fetch(LATEST)}
        services = [
            ServiceKey(
                app=row["app"],
                title=row["title"],
                service=row["service"],
                url=row["url"],
                key=row["key"],
                ready=bool(await keys.app_key(row["app"], row["key"])),
                last_status=row["status"],
                last_outcome=row["outcome"],
                last_call_at=row["started_at"],
                **change_of(latest, key_path(row["app"], row["key"])),
            )
            for row in await connection.fetch(SERVICES)
        ]
        bot, mail = await keys.read(TELEGRAM), await keys.read(EMAIL)
        rotation = Rotation(**await connection.fetchrow(ROTATION))
        passwords = passwords_of(await run_in_threadpool(made_at, keys.vault), latest)
    given = bot.data if bot else {}
    ready, problem = state_of(TELEGRAM, bot)
    telegram_settings = TelegramSettings(
        ready=ready,
        problem=problem,
        has_token=bool(given.get("bot_token")),
        chat_id=given.get("chat_id", ""),
        topic_id=given.get("topic_id", ""),
        receive=given.get("receive", "").lower() != "false",
        groups=groups_of(request),
        **change_of(latest, TELEGRAM),
    )
    given = mail.data if mail else {}
    ready, problem = state_of(EMAIL, mail)
    shown = ("host", "port", "security", "username", "sender", "name")
    email_settings = EmailSettings(
        ready=ready,
        problem=problem,
        has_password=bool(given.get("password")),
        **{name: given.get(name, "") for name in shown},
        **change_of(latest, EMAIL),
    )
    return KeyList(
        passwords=passwords,
        rotation=rotation,
        services=services,
        telegram=telegram_settings,
        email=email_settings,
    )


@router.put("/rotation", status_code=204)
async def set_rotation(new: Schedule, request: Request, admin: Admin) -> None:
    async with request.app.state.database.service_session(admin) as connection:
        await connection.execute(SET_SCHEDULE, new.every_days)


@router.put("/apps/{app}/{key}", status_code=204)
async def set_app_key(
    app: Annotated[str, Path(pattern=NAME_PATTERN, max_length=NAME_LENGTH)],
    key: Annotated[str, Path(max_length=80)],
    new: NewKey,
    request: Request,
    admin: Admin,
) -> None:
    value = new.value.strip()
    problem = value_problem(value)
    if problem is not None:
        raise HTTPException(422, problem)
    async with opened(request, admin) as (connection, keys, actor):
        if not await connection.fetchval(DECLARED, app, key):
            raise HTTPException(404, NO_KEY.format(app=app, key=key))
        await keys.save(connection, key_path(app, key), {VALUE: value}, SET, actor)


async def save_channel(
    request: Request, admin: Caller, path: str, secret: str, given: dict[str, str | None]
) -> None:
    async with opened(request, admin) as (connection, keys, actor):
        stored = await keys.read(path)
        data = {name: (value or "").strip() for name, value in given.items()}
        if given[secret] is None and stored is not None:
            data[secret] = stored.data.get(secret, "")
        data = {name: value for name, value in data.items() if value}
        problem = state_of(path, Stored(data, 0))[1]
        if problem is not None:
            raise HTTPException(422, problem)
        await keys.save(connection, path, data, SET, actor)


@router.put("/telegram", status_code=204)
async def set_telegram(new: NewTelegram, request: Request, admin: Admin) -> None:
    if not new.bot_token and new.bot_token is not None:
        new.bot_token = None
    given = new.model_dump(exclude={"receive"}) | {"receive": "" if new.receive else "false"}
    await save_channel(request, admin, TELEGRAM, "bot_token", given)


@router.put("/email", status_code=204)
async def set_email(new: NewEmail, request: Request, admin: Admin) -> None:
    if not new.username.strip():
        new.password = ""
    elif not new.password:
        new.password = None
    await save_channel(request, admin, EMAIL, "password", new.model_dump())


def tested(outcome: Outcome, success: str) -> Tested:
    return Tested(
        ok=outcome.result == SENT, detail=success if outcome.result == SENT else outcome.detail
    )


@router.post("/telegram/test")
async def test_telegram(request: Request, admin: Admin) -> Tested:
    async with opened(request, admin) as (_, keys, actor):
        stored = await keys.read(TELEGRAM)
    settings = request.app.state.settings
    bot = telegram.checked(stored.data, settings.telegram_api_url) if stored else None
    if bot is None:
        raise HTTPException(409, NO_BOT)
    try:
        name = await run_in_threadpool(bot.bot_name)
    except telegram.TelegramError as error:
        return Tested(ok=False, detail=str(error))
    if bot.chat_id is None:
        return Tested(ok=True, detail=f"Token đúng, bot là @{name}. Chưa có mã nhóm để gửi tin")
    body = TEST_BODY.format(name=actor.name)
    message = telegram.message_of(TEST_TITLE, body, None, settings.site_url)
    outcome = await run_in_threadpool(bot.send, message)
    return tested(outcome, f"Bot @{name} đã gửi tin thử vào nhóm")


@router.post("/email/test")
async def test_email(new: Receiver, request: Request, admin: Admin) -> Tested:
    address = new.address.strip() or str(admin.claims.get("email") or "")
    if not smtp.is_address(address):
        raise HTTPException(422, NO_ADDRESS)
    async with opened(request, admin) as (_, keys, actor):
        stored = await keys.read(EMAIL)
    mailer = smtp.checked(stored.data) if stored else None
    if mailer is None:
        raise HTTPException(409, NO_MAIL)
    body = TEST_BODY.format(name=actor.name)
    message = smtp.message_of(address, TEST_TITLE, body, None, request.app.state.settings.site_url)
    outcome = await run_in_threadpool(mailer.send, message)
    return tested(outcome, f"Máy chủ SMTP đã nhận email thử gửi tới {address}")


@router.get("/history/{path:path}")
async def list_versions(path: StoredPath, request: Request, admin: Admin) -> list[KeyVersion]:
    async with opened(request, admin) as (connection, keys, _):
        versions = await run_in_threadpool(keys.vault.versions, path)
        authors = {row["version"]: row for row in await connection.fetch(AUTHORS, path)}
    newest = versions[0].number if versions else 0
    return [
        KeyVersion(
            version=item.number,
            usable=item.usable,
            current=item.usable and item.number == newest,
            action=authors[item.number]["action"] if item.number in authors else None,
            changed_name=authors[item.number]["changed_name"] if item.number in authors else None,
            changed_at=item.created_at,
        )
        for item in versions
    ]


@router.post("/reuse/{path:path}", status_code=204)
async def reuse_version(path: StoredPath, old: Reuse, request: Request, admin: Admin) -> None:
    async with opened(request, admin) as (connection, keys, actor):
        stored = await run_in_threadpool(keys.vault.read, path, old.version)
        if stored is None:
            raise HTTPException(404, NO_VERSION.format(version=old.version))
        await keys.save(connection, path, stored.data, REUSE, actor)


@router.delete("/{path:path}", status_code=204)
async def remove_key(path: StoredPath, request: Request, admin: Admin) -> None:
    async with opened(request, admin) as (connection, keys, actor):
        if not await keys.remove(connection, path, actor):
            raise HTTPException(404, NOTHING)
