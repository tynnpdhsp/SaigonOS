# SPDX-License-Identifier: Apache-2.0
import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from asyncpg import Connection, Record
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool

from saigonos_core import ui
from saigonos_core.api import User, bearer
from saigonos_core.bpmn import bpmn_files
from saigonos_core.callers import Caller, administers
from saigonos_core.clamav import ClamAVUnavailableError, ScanError
from saigonos_core.keystore import KeyStore
from saigonos_core.manifest import NAME_LENGTH, NAME_PATTERN, WRITTEN
from saigonos_core.openbao import OpenBaoError
from saigonos_core.processes import process_titles
from saigonos_core.rotation import KEYS
from saigonos_core.system import INSTALLER_SILENCE, STATE, System, system_of

UNITS = """
SELECT DISTINCT unit COLLATE "vi-x-icu" AS unit FROM core.people WHERE unit IS NOT NULL ORDER BY 1
"""
PART_SIZE = 1024 * 1024
PREVIEW = "xem-thu"
PREVIEW_INDEX = "preview.html"
FRAMING = f"{ui.STRICT_POLICY}'none'; frame-src 'self'"
FRAMED = f"{ui.STRICT_POLICY}'self'"
LARGEST_PACKAGE = 100 * PART_SIZE
JOBS_SHOWN = 20
APPS = """
SELECT name, title, version, manifest, applied_at, removed_at FROM core.apps ORDER BY title, name
"""
ADD_PACKAGE = """
INSERT INTO core.app_packages (name, size, uploaded_by) VALUES ($1, $2, $3) RETURNING id
"""
ADD_PART = """
INSERT INTO core.app_package_parts (package_id, part, content)
SELECT id, $2::integer, $3 FROM core.app_packages WHERE id = $1 AND $2::integer * $4::bigint < size
ON CONFLICT DO NOTHING
"""
FIND_PACKAGE = "SELECT id, size FROM core.app_packages WHERE id = $1"
PARTS = "SELECT part FROM core.app_package_parts WHERE package_id = $1 ORDER BY part"
PART = "SELECT content FROM core.app_package_parts WHERE package_id = $1 AND part = $2"
DROP_PACKAGE = "DELETE FROM core.app_packages WHERE id = $1"
CHECKED = """
SELECT EXISTS (
    SELECT FROM core.app_jobs
    WHERE package_id = $1 AND action = 'check' AND status = 'done' AND plan -> 'problems' = '[]'
)
"""
ADD_JOB = """
INSERT INTO core.app_jobs (action, app, package_id, requested_by, requested_name, keys)
VALUES ($1, $2, $3, $4, $5, $6) RETURNING id
"""
SIGN_JOB = "INSERT INTO core.app_job_tokens (job_id, token) VALUES ($1, $2)"
JOBS = """
SELECT id, action, app, status, requested_name, created_at, finished_at, keys
FROM core.app_jobs
WHERE action NOT IN ('check', 'rotate')
ORDER BY id DESC
LIMIT $1
"""
JOB = """
SELECT id, action, app, status, requested_name, created_at, finished_at, keys, lines, plan
FROM core.app_jobs
WHERE id = $1
"""

ADMIN_ONLY = "Console chỉ dành cho quản trị viên đã đăng nhập bằng mật khẩu và mã OTP"
NO_PACKAGE = "Không tìm thấy gói ứng dụng. Hãy tải gói lên lại"
PARTIAL = "Gói ứng dụng chưa được tải lên đủ"
MALWARE = "Gói ứng dụng có mã độc {name} nên bị từ chối"
NOT_SCANNED = "Chưa quét được mã độc vì ClamAV chưa sẵn sàng. Hãy thử lại sau ít phút"
NOT_CHECKED = "Hãy xem kế hoạch của gói trước khi cài đặt"
NO_INSTALLER = "Service installer chưa chạy nên chưa nhận được yêu cầu"
NO_JOB = "Không tìm thấy yêu cầu"
TOO_LARGE = "Mỗi phần của gói có tối đa 1 MB"

logger = logging.getLogger(__name__)


class AppRole(BaseModel):
    name: str
    description: str


class AppService(BaseModel):
    name: str
    url: str
    key: str | None
    ready: bool


class AppForm(BaseModel):
    title: str
    url: str


class AppInfo(BaseModel):
    name: str
    title: str
    version: str
    installed: bool
    applied_at: datetime | None
    removed_at: datetime | None
    ui: bool
    editable: bool
    forms: list[AppForm]
    roles: list[AppRole]
    processes: list[str]
    services: list[AppService]


class NewPackage(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=1, le=LARGEST_PACKAGE)


class Package(BaseModel):
    id: UUID
    part_size: int


class NewJob(BaseModel):
    action: Literal["check", "install", "remove", "rotate"]
    package_id: UUID | None = None
    app: str | None = Field(None, pattern=NAME_PATTERN, max_length=NAME_LENGTH)
    keys: list[Literal[*KEYS]] | None = Field(None, min_length=1, max_length=len(KEYS))

    @model_validator(mode="after")
    def has_target(self) -> Self:
        target = {"remove": "app", "rotate": "keys"}.get(self.action, "package_id")
        given = {name for name in ("app", "package_id", "keys") if getattr(self, name) is not None}
        if given != {target}:
            raise ValueError("yêu cầu gỡ cần app, đổi mật khẩu cần keys, còn lại cần package_id")
        return self


class JobRef(BaseModel):
    id: int


class JobInfo(BaseModel):
    id: int
    action: str
    app: str | None
    status: str
    requested_name: str | None
    created_at: datetime
    finished_at: datetime | None
    keys: list[str] | None


class Job(JobInfo):
    lines: list[str]
    plan: dict[str, Any] | None


def get_admin(caller: User) -> Caller:
    if not administers(caller.claims):
        raise HTTPException(403, ADMIN_ONLY)
    return caller


Admin = Annotated[Caller, Depends(get_admin)]
router = APIRouter(prefix="/console/api", include_in_schema=False)
pages = APIRouter(include_in_schema=False)


def name_of(claims: dict[str, Any]) -> str | None:
    parts = (claims.get("family_name"), claims.get("given_name"))
    return " ".join(part for part in parts if part) or claims.get("preferred_username")


def processes_of(base: Path, name: str, folder: str | None) -> list[str]:
    if folder is None:
        return []
    found = []
    try:
        for entry in bpmn_files(base / name / folder):
            found += process_titles(entry.read_text(encoding="utf-8-sig"))
    except (OSError, SyntaxError, UnicodeDecodeError) as error:
        logger.warning("Không đọc được quy trình của ứng dụng %s: %s", name, error)
    return found


def declarative(manifest: dict[str, Any]) -> bool:
    return bool(manifest.get("entities")) and not any(manifest.get(key) for key in WRITTEN)


# Trang biểu mẫu công khai chỉ có khi lõi sinh giao diện của ứng dụng
def forms_of(name: str, manifest: dict[str, Any]) -> list[AppForm]:
    return [
        AppForm(title=entity["public"]["title"], url=f"/apps/{name}/gui/{entity['name']}")
        for entity in manifest.get("entities", [])
        if entity.get("public") and not manifest.get("ui")
    ]


async def ready_keys(keys: KeyStore, rows: list[Record]) -> AsyncIterator[tuple[str, str]]:
    for row in rows:
        for service in json.loads(row["manifest"] or "{}").get("services", []):
            try:
                if service.get("key") and await keys.app_key(row["name"], service["key"]):
                    yield row["name"], service["key"]
            except OpenBaoError as error:
                logger.warning("Không đọc được khóa của các ứng dụng: %s", error)
                return


def app_info(row: Record, base: Path, keys: frozenset[tuple[str, str]]) -> AppInfo:
    manifest = json.loads(row["manifest"] or "{}")
    installed = row["applied_at"] is not None
    return AppInfo(
        name=row["name"],
        title=row["title"] or row["name"],
        version=row["version"] or "",
        installed=installed,
        applied_at=row["applied_at"],
        removed_at=row["removed_at"],
        ui=installed and bool(manifest.get("ui") or manifest.get("entities")),
        editable=declarative(manifest),
        forms=forms_of(row["name"], manifest) if installed else [],
        roles=[AppRole(**role) for role in manifest.get("roles", [])],
        processes=processes_of(base, row["name"], manifest.get("processes")) if installed else [],
        services=[
            AppService(
                name=service["name"],
                url=service["url"],
                key=service.get("key"),
                ready=service.get("key") is None or (row["name"], service["key"]) in keys,
            )
            for service in manifest.get("services", [])
        ],
    )


@router.get("/units")
async def list_units(request: Request, admin: Admin) -> list[str]:
    async with request.app.state.database.service_session(admin) as connection:
        return [row["unit"] for row in await connection.fetch(UNITS)]


@router.post("/people/sync", status_code=202)
async def sync_people(request: Request, admin: Admin) -> None:
    async with request.app.state.database.service_session(admin) as connection:
        await connection.execute("SELECT pg_notify('people', '')")


@router.get("/apps")
async def list_apps(request: Request, admin: Admin) -> list[AppInfo]:
    state = request.app.state
    async with state.database.service_session(admin) as connection:
        rows = await connection.fetch(APPS)
    keys = frozenset([item async for item in ready_keys(state.keys, rows)])
    return await run_in_threadpool(
        lambda: [app_info(row, state.apps_folder, keys) for row in rows if row["title"]]
    )


@router.post("/packages", status_code=201)
async def add_package(package: NewPackage, request: Request, admin: Admin) -> Package:
    async with request.app.state.database.service_session(admin) as connection:
        package_id = await connection.fetchval(
            ADD_PACKAGE, package.name, package.size, admin.claims["sub"]
        )
    return Package(id=package_id, part_size=PART_SIZE)


async def content_of(request: Request, problem: str) -> bytes:
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > PART_SIZE:
            raise HTTPException(413, problem)
    return bytes(content)


@router.put("/packages/{package_id}/parts/{part}", status_code=204)
async def add_part(package_id: UUID, part: int, request: Request, admin: Admin) -> None:
    content = await content_of(request, TOO_LARGE)
    if not content or not 0 <= part < LARGEST_PACKAGE // PART_SIZE:
        raise HTTPException(422, PARTIAL)
    async with request.app.state.database.service_session(admin) as connection:
        if await connection.fetchrow(FIND_PACKAGE, package_id) is None:
            raise HTTPException(404, NO_PACKAGE)
        await connection.execute(ADD_PART, package_id, part, content, PART_SIZE)


async def scan(request: Request, connection: Connection, package_id: UUID) -> str | None:
    package = await connection.fetchrow(FIND_PACKAGE, package_id)
    if package is None:
        raise HTTPException(404, NO_PACKAGE)
    with SpooledTemporaryFile(PART_SIZE) as spool:
        for row in await connection.fetch(PARTS, package_id):
            spool.write(await connection.fetchval(PART, package_id, row["part"]))
        if spool.tell() != package["size"]:
            raise HTTPException(409, PARTIAL)
        spool.seek(0)
        try:
            return await run_in_threadpool(request.app.state.clamav.scan, spool)
        except (ClamAVUnavailableError, ScanError) as error:
            logger.warning("Chưa quét được gói ứng dụng %s: %s", package_id, error)
            raise HTTPException(503, NOT_SCANNED) from None


async def check_job(request: Request, admin: Caller, job: NewJob) -> None:
    async with request.app.state.database.service_session(admin) as connection:
        state = await connection.fetchrow(STATE)
        seen = state["seen_at"] if state else None
        if seen is None or datetime.now(UTC) - seen > INSTALLER_SILENCE:
            raise HTTPException(503, NO_INSTALLER)
        if job.action == "install" and not await connection.fetchval(CHECKED, job.package_id):
            raise HTTPException(409, NOT_CHECKED)
        if job.action != "check":
            return
        malware = await scan(request, connection, job.package_id)
        if malware is not None:
            await connection.execute(DROP_PACKAGE, job.package_id)
    if malware is not None:
        raise HTTPException(422, MALWARE.format(name=malware))


@router.post("/jobs", status_code=202)
async def add_job(
    job: NewJob,
    request: Request,
    admin: Admin,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
) -> JobRef:
    await check_job(request, admin, job)
    claims = admin.claims
    async with request.app.state.database.service_session(admin) as connection:
        job_id = await connection.fetchval(
            ADD_JOB,
            job.action,
            job.app,
            job.package_id,
            claims["sub"],
            name_of(claims),
            job.keys,
        )
        await connection.execute(SIGN_JOB, job_id, credentials.credentials)
    return JobRef(id=job_id)


@router.get("/jobs")
async def list_jobs(request: Request, admin: Admin) -> list[JobInfo]:
    async with request.app.state.database.service_session(admin) as connection:
        rows = await connection.fetch(JOBS, JOBS_SHOWN)
    return [JobInfo(**row) for row in rows]


@router.get("/jobs/{job_id}")
async def get_job(job_id: int, request: Request, admin: Admin) -> Job:
    async with request.app.state.database.service_session(admin) as connection:
        row = await connection.fetchrow(JOB, job_id)
    if row is None:
        raise HTTPException(404, NO_JOB)
    return Job(**(dict(row) | {"plan": row["plan"] and json.loads(row["plan"])}))


@router.get("/system")
async def get_system(request: Request, admin: Admin) -> System:
    async with request.app.state.database.service_session(admin) as connection:
        row = await connection.fetchrow(STATE)
    return await system_of(request, row)


@pages.api_route("/console", methods=["GET", "HEAD"])
async def console_root() -> Response:
    return RedirectResponse("/console/", 308, ui.STRICT)


@pages.api_route("/console/{path:path}", methods=["GET", "HEAD"])
async def console_file(request: Request, path: str) -> Response:
    area, _, rest = path.partition("/")
    if area == PREVIEW:
        return ui.web_page(request, ui.MODEL, rest, index=PREVIEW_INDEX, policy=FRAMED)
    return ui.web_page(request, "console", path, policy=FRAMING)
