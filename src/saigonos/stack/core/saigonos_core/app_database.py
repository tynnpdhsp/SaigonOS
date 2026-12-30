# SPDX-License-Identifier: Apache-2.0
import hashlib
import json
import secrets
import string
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, NamedTuple

import asyncpg

from saigonos_core.manifest import Manifest
from saigonos_core.model_sql import STORED, Change, Stored, model_change
from saigonos_core.starting import Start, fresh_starts

LOCK = "SELECT pg_advisory_lock('core.apps'::regclass::oid::bigint)"
PREPARE = "SELECT core.prepare_app($1)"
APPLIED = "SELECT name, checksum FROM core.migrations WHERE scope = $1"
OPEN_LOGIN = "SELECT core.open_app_login($1, $2)"
CLOSE_LOGIN = "SELECT core.close_app_login($1)"
RUN = "SELECT core.run_app_sql($1)"
SECURE = "SELECT core.secure_app()"
RECORD = "SELECT core.record_migration($1, $2)"
MODEL = "SELECT entities FROM core.app_models WHERE app = $1"
RECORD_MODEL = "SELECT core.record_model($1::jsonb)"
FINISH = "SELECT core.finish_app($1, $2, $3, $4::jsonb, $5)"
SEARCH = "SELECT core.apply_search($1, $2::jsonb)"
LAKE = "SELECT core.apply_lake($1, $2::jsonb, $3::jsonb)"
WAS_REMOVED = "SELECT removed_at IS NOT NULL FROM core.apps WHERE name = $1"
INSTALLED = "SELECT name FROM core.apps WHERE applied_at IS NOT NULL ORDER BY name"
KNOWN = "SELECT EXISTS (SELECT FROM core.apps WHERE name = $1)"
STATE = "SELECT version, manifest, removed_at IS NOT NULL AS removed FROM core.apps WHERE name = $1"
REMOVE = "SELECT core.remove_app($1)"
PURGE = "SELECT core.purge_app($1)"
CONNECT_TIMEOUT = 10
PASSWORD_ALPHABET = string.ascii_letters + string.digits
PASSWORD_LENGTH = 32
APPLICATION = "saigonos-apps"
UNREACHABLE = (OSError, TimeoutError, asyncpg.CannotConnectNowError)
TRANSACTION_COMMANDS = "transaction commands"
CREATED = "Đã tạo schema {schema}, role {schema} và role {schema}_user của ứng dụng."
RAN = "Đã chạy file {name}."
LEFT_API = "Đã bỏ schema {schema} khỏi API."
DROPPED = "Đã xóa schema {schema}, role {schema} và role {schema}_user của ứng dụng."
NOT_READY = (
    "Cơ sở dữ liệu chưa có các hàm để cài đặt ứng dụng. "
    "Hãy chạy lệnh saigonos up để cập nhật cơ sở dữ liệu rồi chạy lại."
)


class ApplyError(Exception):
    pass


class UnreachableError(ApplyError):
    pass


class SqlFile(NamedTuple):
    name: str
    checksum: str
    text: str


class Counted(NamedTuple):
    lines: list[str]
    warnings: list[str]
    problems: list[str]


class AppState(NamedTuple):
    version: str | None
    removed: bool
    roles: frozenset[str]
    keys: frozenset[str]
    applied: dict[str, str]
    model: list[Stored]
    counted: Counted = Counted([], [], [])


def schema_of(app: str) -> str:
    return app.replace("-", "_")


def sql_files(folder: Path, manifest: Manifest) -> list[SqlFile]:
    if manifest.database is None:
        return []
    files = []
    for entry in sorted((folder / manifest.database).iterdir()):
        if not entry.is_file() or not fnmatchcase(entry.name, "*.sql"):
            continue
        content = entry.read_bytes()
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ApplyError(f"File {entry.name} phải được lưu bằng bảng mã UTF-8.") from None
        files.append(SqlFile(entry.name, hashlib.sha256(content).hexdigest(), text))
    return files


async def stored_model(admin: asyncpg.Connection, app: str) -> list[Stored]:
    return STORED.validate_json(await admin.fetchval(MODEL, app) or "[]")


def change_of(manifest: Manifest, stored: list[Stored]) -> Change | None:
    change = model_change(schema_of(manifest.name), stored, manifest.entities)
    return None if change.state == stored and not change.problems else change


async def counted(admin: asyncpg.Connection, change: Change | None) -> Counted:
    found = Counted([], [], [])
    places = {"line": found.lines, "warning": found.warnings, "problem": found.problems}
    for count in change.counts if change and not change.problems else []:
        number = await admin.fetchval(count.query)
        if number:
            places[count.kind].append(count.text.format(count=f"{number:,}".replace(",", ".")))
    return found


NOT_ADDED = (
    "Dòng {number}{name} không thêm được vào bảng {title}: {reason} "
    "Mọi thay đổi của mô hình đã được hủy."
)


def changed_file(name: str) -> str:
    return (
        f"File {name} đã được chạy trước đó nhưng nội dung đã thay đổi. "
        "Mỗi thay đổi của cơ sở dữ liệu cần được viết thành một file SQL mới."
    )


def new_password() -> str:
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(PASSWORD_LENGTH))


def explained(error: asyncpg.PostgresError) -> str:
    text = error.message.rstrip(".")
    if error.hint:
        text += f". {error.hint.rstrip('.')}"
    return f"{text}."


def line_of(file: SqlFile, error: asyncpg.PostgresError) -> int | None:
    position = getattr(error, "internal_position", None)
    if not position or getattr(error, "internal_query", None) != file.text:
        return None
    return file.text.count("\n", 0, int(position) - 1) + 1


def file_failure(file: SqlFile, error: asyncpg.PostgresError) -> str:
    line = line_of(file, error)
    where = f" ở dòng {line}" if line else ""
    if isinstance(error, asyncpg.FeatureNotSupportedError) and (
        TRANSACTION_COMMANDS in error.message
    ):
        reason = "file SQL của ứng dụng không được dùng BEGIN, COMMIT, ROLLBACK hay SAVEPOINT."
    else:
        reason = explained(error)
    return (
        f"Không chạy được file {file.name}{where}: {reason} Mọi thay đổi của file này đã được hủy."
    )


async def connect(
    user: str | None = None, password: str | None = None, search_path: str | None = None
) -> asyncpg.Connection:
    settings = {"application_name": APPLICATION}
    if search_path is not None:
        settings["search_path"] = search_path
    try:
        return await asyncpg.connect(
            user=user,
            password=password,
            timeout=CONNECT_TIMEOUT,
            statement_cache_size=0,
            server_settings=settings,
        )
    except UNREACHABLE as error:
        raise UnreachableError(
            f"Không kết nối được PostgreSQL: {error}. "
            "Hãy khởi động hệ thống bằng lệnh saigonos up rồi chạy lại."
        ) from error
    except asyncpg.PostgresError as error:
        raise ApplyError(f"PostgreSQL từ chối kết nối: {explained(error)}") from error


async def run_file(connection: asyncpg.Connection, file: SqlFile) -> None:
    try:
        async with connection.transaction():
            await connection.execute(RUN, file.text)
            await connection.execute(SECURE)
            await connection.execute(RECORD, file.name, file.checksum)
    except asyncpg.PostgresError as error:
        raise ApplyError(file_failure(file, error)) from error


def model_failure(error: asyncpg.PostgresError) -> str:
    rule = getattr(error, "constraint_name", None)
    reason = (
        f"dữ liệu đang có trong bảng {error.table_name} không đạt quy tắc {rule}."
        if rule and isinstance(error, asyncpg.IntegrityConstraintViolationError)
        else explained(error)
    )
    return f"Không đổi được mô hình dữ liệu: {reason} Mọi thay đổi của mô hình đã được hủy."


async def add_rows(connection: asyncpg.Connection, start: Start) -> None:
    with suppress(asyncpg.PostgresError):
        async with connection.transaction():
            await connection.execute(start.query, json.dumps(start.rows))
        return
    for number, row in enumerate(start.rows, 1):
        try:
            async with connection.transaction():
                await connection.execute(start.query, json.dumps([row]))
        except asyncpg.PostgresError as error:
            place = {"number": number, "name": start.name_of(row), "title": start.entity.title}
            raise ApplyError(NOT_ADDED.format(**place, reason=explained(error))) from error


async def run_model(connection: asyncpg.Connection, change: Change, starts: list[Start]) -> None:
    state = STORED.dump_json(change.state, exclude_defaults=True).decode()
    try:
        async with connection.transaction():
            if change.statements:
                await connection.execute(RUN, ";\n".join(change.statements) + ";")
            await connection.execute(SECURE)
            for start in starts:
                await add_rows(connection, start)
            await connection.execute(RECORD_MODEL, state)
    except asyncpg.PostgresError as error:
        raise ApplyError(model_failure(error)) from error


async def run_as_app(
    admin: asyncpg.Connection,
    app: str,
    change: Change | None,
    starts: list[Start],
    lines: list[str],
    files: list[SqlFile],
    say: Callable[[str], None],
) -> None:
    password = new_password()
    await admin.execute(OPEN_LOGIN, app, password)
    try:
        connection = await connect(schema_of(app), password, schema_of(app))
        try:
            if change is not None:
                await run_model(connection, change, starts)
                for line in [*change.lines, *lines, *(start.line for start in starts)]:
                    say(line)
            for file in files:
                await run_file(connection, file)
                say(RAN.format(name=file.name))
        finally:
            await connection.close()
    finally:
        await admin.execute(CLOSE_LOGIN, app)


@asynccontextmanager
async def admin_connection() -> AsyncIterator[asyncpg.Connection]:
    admin = await connect()
    try:
        yield admin
    except asyncpg.UndefinedFunctionError as error:
        raise ApplyError(NOT_READY) from error
    except (asyncpg.UndefinedColumnError, asyncpg.UndefinedTableError) as error:
        raise ApplyError(NOT_READY) from error
    except asyncpg.PostgresError as error:
        raise ApplyError(explained(error)) from error
    finally:
        await admin.close()


async def apply_database(
    manifest: Manifest,
    folder: Path,
    say: Callable[[str], None],
    before_finish: Callable[[bool], object] | None = None,
) -> bool:
    app = manifest.name
    files = sql_files(folder, manifest)
    async with admin_connection() as admin:
        await admin.execute(LOCK)
        removed = bool(await admin.fetchval(WAS_REMOVED, app))
        if await admin.fetchval(PREPARE, app):
            say(CREATED.format(schema=schema_of(app)))
        applied = dict(await admin.fetch(APPLIED, app))
        for file in files:
            if applied.get(file.name, file.checksum) != file.checksum:
                raise ApplyError(changed_file(file.name))
        pending = [file for file in files if file.name not in applied]
        stored = await stored_model(admin, app)
        change = change_of(manifest, stored)
        known = {item.entity.name for item in stored}
        starts = fresh_starts(folder, manifest.data, manifest.entities, known)
        found = await counted(admin, change)
        problems = [*(change.problems if change else []), *found.problems]
        if problems:
            raise ApplyError(" ".join(problems))
        for line in found.warnings:
            say(line)
        if pending or change is not None:
            await run_as_app(admin, app, change, starts, found.lines, pending, say)
        wanted = json.dumps([table.model_dump() for table in manifest.search])
        searched = await admin.fetchval(SEARCH, app, wanted) or []
        for line in searched:
            say(line)
        archive = json.dumps([entry.model_dump(mode="json") for entry in manifest.archive])
        snapshots = json.dumps([entry.model_dump(mode="json") for entry in manifest.snapshots])
        lake = await admin.fetchval(LAKE, app, archive, snapshots) or []
        for line in lake:
            say(line)
        if before_finish is not None:
            before_finish(removed)
        content = json.dumps(manifest.model_dump(mode="json", by_alias=True, exclude_defaults=True))
        changed = bool(pending or change or searched or lake)
        return await admin.fetchval(FINISH, app, manifest.title, manifest.version, content, changed)


async def installed_apps() -> list[str]:
    async with admin_connection() as admin:
        return [row["name"] for row in await admin.fetch(INSTALLED)]


def declared(manifest: dict[str, Any], field: str, key: str) -> frozenset[str]:
    items = manifest.get(field) or []
    return frozenset(item[key] for item in items if item.get(key) is not None)


async def app_state(manifest: Manifest) -> AppState | None:
    async with admin_connection() as admin:
        row = await admin.fetchrow(STATE, manifest.name)
        if row is None:
            return None
        applied = dict(await admin.fetch(APPLIED, manifest.name))
        model = await stored_model(admin, manifest.name)
        found = await counted(admin, change_of(manifest, model))
    installed = json.loads(row["manifest"] or "{}")
    return AppState(
        row["version"],
        row["removed"],
        declared(installed, "roles", "name"),
        declared(installed, "services", "key"),
        applied,
        model,
        found,
    )


async def known_app(app: str) -> bool:
    async with admin_connection() as admin:
        return await admin.fetchval(KNOWN, app)


async def remove_database(app: str, purge: bool, say: Callable[[str], None]) -> bool:
    async with admin_connection() as admin:
        await admin.execute(LOCK)
        changed = await admin.fetchval(PURGE if purge else REMOVE, app)
    if changed:
        say((DROPPED if purge else LEFT_API).format(schema=schema_of(app)))
    return changed
