# SPDX-License-Identifier: Apache-2.0
import io
import json
import re
import zipfile
import zlib
from contextlib import suppress
from datetime import datetime
from pathlib import Path as Folder
from typing import Annotated, Any, Literal

from asyncpg import Connection, Record, UniqueViolationError
from fastapi import APIRouter, HTTPException, Request
from fastapi import Path as PathParam
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError

from saigonos_core import logos, ui
from saigonos_core.app_templates import TEMPLATES
from saigonos_core.callers import Caller
from saigonos_core.console import (
    ADD_PACKAGE,
    ADD_PART,
    PART_SIZE,
    Admin,
    Package,
    content_of,
    declarative,
    name_of,
)
from saigonos_core.downloads import attachment
from saigonos_core.entities import Entity
from saigonos_core.expressions import FormulaError
from saigonos_core.manifest import (
    LOGO_SIZE,
    MANIFEST,
    NAME_LENGTH,
    NAME_PATTERN,
    RESERVED_NAMES,
    RESERVED_PREFIX,
    WRITTEN,
    Manifest,
    message,
    without_rule_kind,
)
from saigonos_core.model_sql import STORED
from saigonos_core.modeling import Model, described, described_pages
from saigonos_core.naming import app_name, renamed
from saigonos_core.patterns import TEXT_PATTERN, TITLE_LENGTH
from saigonos_core.plans import version_key
from saigonos_core.starting import LARGEST

SCHEMA_URL = (
    "https://raw.githubusercontent.com/tynnpdhsp/SaigonOS/main/schemas/saigonos-app.schema.json"
)
FIRST_VERSION = "1.0.0"
FIRST_ROLES = (("quan-ly", "Quản lý"), ("nhan-vien", "Nhân viên"))
DRAFTS = """
SELECT drafts.id, drafts.app, drafts.manifest ->> 'title' AS title, drafts.updated_at,
    drafts.updated_name, apps.version AS installed
FROM core.app_drafts AS drafts LEFT JOIN core.apps ON apps.name = drafts.app
ORDER BY drafts.updated_at DESC, drafts.id DESC
"""
FIND = """
SELECT id, app, manifest, template, revision, updated_at, updated_name
FROM core.app_drafts WHERE id = $1
"""
OF_APP = "SELECT id FROM core.app_drafts WHERE app = $1"
ADD = """
INSERT INTO core.app_drafts (app, manifest, updated_by, updated_name, template)
VALUES ($1, $2::jsonb, $3, $4, $5) RETURNING id
"""
SAVE = """
UPDATE core.app_drafts
SET app = $3, manifest = $4::jsonb, revision = revision + 1, updated_at = now(),
    updated_by = $5, updated_name = $6
WHERE id = $1 AND revision = $2
RETURNING revision, updated_at
"""
REPLACE = """
UPDATE core.app_drafts
SET manifest = $2::jsonb, revision = revision + 1, updated_at = now(), updated_by = $3,
    updated_name = $4
WHERE id = $1
"""
DELETE = "DELETE FROM core.app_drafts WHERE id = $1"
TAKEN = "SELECT name FROM core.apps UNION SELECT app FROM core.app_drafts"
INSTALLED = """
SELECT version, manifest, removed_at IS NOT NULL AS removed FROM core.apps
WHERE name = $1 AND manifest IS NOT NULL
"""
MODEL = "SELECT entities FROM core.app_models WHERE app = $1"
VERSIONS = """
SELECT id, version, installed_at, installed_name FROM core.app_versions
WHERE app = $1 ORDER BY id DESC
"""
VERSION = "SELECT manifest FROM core.app_versions WHERE id = $1 AND app = $2"

KEEP_FILE = """
INSERT INTO core.app_draft_files (draft, name, content) VALUES ($1, $2, $3)
ON CONFLICT (draft, name) DO UPDATE SET content = excluded.content, updated_at = now()
"""
FILE = "SELECT content FROM core.app_draft_files WHERE draft = $1 AND name = $2"
LOGO_FILE = "logo/{}"
FROM_SHEET = "rows_from"
DATA_FOLDER = "data/"
NO_ROWS = b"[]"
GZIP = 31

NO_DRAFT = "Không tìm thấy bản nháp. Bản nháp đã được phát hành hoặc đã bị xóa"
NO_APP = "Không tìm thấy ứng dụng"
NO_VERSION = "Không tìm thấy phiên bản này của ứng dụng"
NO_TEMPLATE = "Không tìm thấy mẫu ứng dụng"
HAS_CODE = "Ứng dụng có phần viết tay nên chỉ cập nhật được bằng gói"
HAS_DRAFT = "Ứng dụng đang có một bản nháp"
CHANGED = "{name} vừa sửa bản nháp này ở nơi khác"
SOMEONE = "Một quản trị viên khác"
NAME_FIXED = "Ứng dụng đã phát hành nên không đổi được địa chỉ"
NAME_TAKEN = "Địa chỉ này đã được dùng. Hãy chọn địa chỉ khác"
NOT_READY = "Bản nháp còn chỗ chưa đúng nên chưa phát hành được"
NOT_VALID = "Bản nháp còn chỗ chưa đúng nên chưa xem thử được"
NEEDS_TITLE = "Hãy đặt tên cho ứng dụng"
NO_ENTITIES = "Ứng dụng chưa có bảng nào."
NO_FILE = "Không tìm thấy dữ liệu từ Excel của bản nháp"
NOT_GZIP = "Dữ liệu gửi lên không phải là nội dung nén gzip"
FILE_TOO_LARGE = "File Excel có quá nhiều dữ liệu. Hãy chia thành nhiều phần"
LOGO_TOO_LARGE = f"Logo có tối đa {LOGO_SIZE // 1024} KB"
NOT_LOGO = "Logo phải là ảnh PNG, JPG, WebP hoặc SVG"
NO_LOGO = "Không tìm thấy logo của bản nháp. Hãy chọn lại file logo"
NOT_PACKED = "Dữ liệu từ Excel của bảng {title} chưa sẵn sàng. Hãy mở lại mục Phát hành"

Title = Annotated[str, Field(pattern=TEXT_PATTERN, max_length=TITLE_LENGTH)]
AppName = Annotated[str, Field(pattern=NAME_PATTERN, max_length=NAME_LENGTH)]
Path = list[str | int]
FileKind = Literal["sheet", "data"]
FileName = Annotated[str, PathParam(pattern="^[a-z0-9_-]{1,40}$")]
LogoName = Annotated[str, PathParam(pattern=r"^logo-[0-9a-f]{12}\.(png|jpg|webp|svg)$")]


class NewDraft(BaseModel):
    title: Title | None = None
    template: str | None = None
    app: AppName | None = None
    version: int | None = None
    replace: bool = False


class DraftRef(BaseModel):
    id: int


class DraftInfo(DraftRef):
    app: str
    title: str | None
    updated_at: datetime
    updated_name: str | None
    installed: str | None


class DraftProblem(BaseModel):
    path: Path
    message: str


class Hidden(BaseModel):
    entities: list[dict[str, Any]]
    fields: dict[str, list[dict[str, Any]]]


class Published(BaseModel):
    version: str
    removed: bool
    manifest: dict[str, Any]
    hidden: Hidden


class Draft(DraftRef):
    revision: int
    manifest: dict[str, Any]
    template: str | None
    problems: list[DraftProblem]
    kinds: dict[str, str]
    updated_at: datetime
    updated_name: str | None
    published: Published | None


class Change(BaseModel):
    revision: int
    manifest: dict[str, Any]


class Saved(BaseModel):
    revision: int
    updated_at: datetime
    problems: list[DraftProblem]
    kinds: dict[str, str]


class NewName(BaseModel):
    name: AppName


class Version(BaseModel):
    id: int
    version: str
    installed_at: datetime
    installed_name: str | None


class DraftModel(BaseModel):
    name: str
    title: str
    roles: list[dict[str, str]]
    entities: list[dict[str, Any]]
    home: list[dict[str, Any]]
    menu: list[dict[str, Any]]
    color: str
    logo: str | None


class Logo(BaseModel):
    logo: str


class TemplateInfo(BaseModel):
    name: str
    title: str
    description: str
    tables: list[str]
    samples: dict[str, list[dict[str, Any]]]


router = APIRouter(prefix="/console/api", include_in_schema=False)


def blank(name: str, title: str) -> dict[str, Any]:
    roles = [{"name": f"{name}.{role}", "description": text} for role, text in FIRST_ROLES]
    return {"name": name, "title": title, "version": FIRST_VERSION, "roles": roles, "entities": []}


def cleaned(manifest: dict[str, Any]) -> dict[str, Any]:
    entities = manifest.get("entities")
    if not isinstance(entities, list):
        return manifest
    kept = [
        {key: value for key, value in entity.items() if key != FROM_SHEET}
        if isinstance(entity, dict)
        else entity
        for entity in entities
    ]
    return manifest | {"entities": kept}


def problems_of(manifest: dict[str, Any]) -> list[DraftProblem]:
    problems = [
        DraftProblem(path=[key], message=f"{HAS_CODE}.") for key in WRITTEN if key in manifest
    ]
    if manifest.get("entities") == []:
        problems.append(DraftProblem(path=["entities"], message=NO_ENTITIES))
    try:
        Manifest.model_validate(cleaned(manifest))
    except ValidationError as error:
        problems += [
            DraftProblem(path=list(without_rule_kind(detail["loc"])), message=message(detail))
            for detail in error.errors()
        ]
    return problems


def kinds_of(manifest: dict[str, Any]) -> dict[str, str]:
    entities = []
    for entity in cleaned(manifest).get("entities", []):
        with suppress(ValidationError):
            entities.append(Entity.model_validate(entity))
    model = Model(entities)
    found = {}
    for entity in entities:
        for field in entity.fields:
            with suppress(FormulaError):
                if field.type in ("formula", "rollup"):
                    found[f"{entity.name}.{field.name}"] = model.kind(entity, field)
    return found


def next_version(installed: str | None) -> str:
    if installed is None:
        return FIRST_VERSION
    major, minor, _ = version_key(installed)
    return f"{major}.{minor + 1}.0"


def package_of(
    manifest: dict[str, Any],
    version: str,
    files: dict[str, bytes] | None = None,
    logo: bytes | None = None,
) -> bytes:
    data = DATA_FOLDER if files else None
    named = cleaned(manifest) | {"version": version, "$schema": SCHEMA_URL, "data": data}
    checked = Manifest.model_validate(named)
    content = checked.model_dump(mode="json", by_alias=True, exclude_defaults=True)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(MANIFEST, json.dumps(content, ensure_ascii=False, indent=2) + "\n")
        for name, rows in (files or {}).items():
            archive.writestr(f"{DATA_FOLDER}{name}.json", rows)
        if logo is not None:
            archive.writestr(checked.logo, logo)
    return output.getvalue()


def package_reply(name: str, version: str, content: bytes) -> Response:
    headers = {"Content-Disposition": attachment(f"{name}-{version}.zip")}
    return Response(content, media_type="application/zip", headers=headers)


async def installed_of(connection: Connection, app: str) -> Record | None:
    return await connection.fetchrow(INSTALLED, app)


async def published_of(connection: Connection, app: str) -> Published | None:
    row = await installed_of(connection, app)
    if row is None:
        return None
    stored = STORED.validate_json(await connection.fetchval(MODEL, app) or "[]")
    fields = {
        item.entity.name: [field.model_dump(exclude_none=True) for field in item.hidden_fields]
        for item in stored
        if item.hidden_fields
    }
    entities = [item.entity.model_dump(exclude_none=True) for item in stored if item.hidden]
    return Published(
        version=row["version"],
        removed=row["removed"],
        manifest=json.loads(row["manifest"]),
        hidden=Hidden(entities=entities, fields=fields),
    )


async def taken_names(connection: Connection) -> set[str]:
    return {row["name"] for row in await connection.fetch(TAKEN)}


async def draft_of(connection: Connection, draft_id: int) -> Record:
    row = await connection.fetchrow(FIND, draft_id)
    if row is None:
        raise HTTPException(404, NO_DRAFT)
    return row


async def app_manifest(connection: Connection, app: str) -> dict[str, Any]:
    row = await installed_of(connection, app)
    if row is None:
        raise HTTPException(404, NO_APP)
    manifest = json.loads(row["manifest"])
    if not declarative(manifest):
        raise HTTPException(409, HAS_CODE)
    return manifest


async def keep_logo_file(connection: Connection, draft_id: int, logo: bytes | None) -> None:
    if logo is not None and (name := logos.name_of(logo)):
        await connection.execute(KEEP_FILE, draft_id, LOGO_FILE.format(name), logo)


async def add(
    connection: Connection,
    manifest: dict[str, Any],
    admin: Caller,
    template: str | None = None,
    logo: bytes | None = None,
) -> DraftRef:
    content = json.dumps(logos.with_logo(manifest, logo))
    values = (manifest["name"], content, admin.claims["sub"], name_of(admin.claims), template)
    draft_id = await connection.fetchval(ADD, *values)
    await keep_logo_file(connection, draft_id, logo)
    return DraftRef(id=draft_id)


async def edit(
    connection: Connection, wanted: NewDraft, app: str, admin: Caller, folder: Folder
) -> DraftRef:
    manifest = await app_manifest(connection, app)
    logo = logos.installed_logo(folder, app, manifest.get(logos.KEY))
    if wanted.version is not None:
        old = await connection.fetchval(VERSION, wanted.version, app)
        if old is None:
            raise HTTPException(404, NO_VERSION)
        manifest = json.loads(old)
        if not declarative(manifest):
            raise HTTPException(409, HAS_CODE)
        logo = logo if logos.KEY in manifest else None
    found = await connection.fetchval(OF_APP, app)
    if found is None:
        return await add(connection, manifest, admin, logo=logo)
    if wanted.version is None:
        return DraftRef(id=found)
    if not wanted.replace:
        raise HTTPException(409, HAS_DRAFT)
    content = json.dumps(logos.with_logo(manifest, logo))
    values = (content, admin.claims["sub"], name_of(admin.claims))
    await connection.execute(REPLACE, found, *values)
    await keep_logo_file(connection, found, logo)
    return DraftRef(id=found)


@router.get("/templates")
async def list_templates(admin: Admin) -> list[TemplateInfo]:
    return [
        TemplateInfo(
            name=name,
            title=template.title,
            description=template.description,
            tables=[entity["title"] for entity in template.manifest["entities"]],
            samples=template.samples,
        )
        for name, template in TEMPLATES.items()
    ]


@router.get("/drafts")
async def list_drafts(request: Request, admin: Admin) -> list[DraftInfo]:
    async with request.app.state.database.service_session(admin) as connection:
        return [DraftInfo(**row) for row in await connection.fetch(DRAFTS)]


@router.post("/drafts", status_code=201)
async def add_draft(wanted: NewDraft, request: Request, admin: Admin) -> DraftRef:
    folder = request.app.state.apps_folder
    async with request.app.state.database.service_session(admin) as connection:
        if wanted.app is not None and wanted.title is None:
            return await edit(connection, wanted, wanted.app, admin, folder)
        source = logo = None
        title = wanted.title
        if wanted.app is not None:
            source = await app_manifest(connection, wanted.app)
            logo = logos.installed_logo(folder, wanted.app, source.get(logos.KEY))
        elif wanted.template is not None:
            template = TEMPLATES.get(wanted.template)
            if template is None:
                raise HTTPException(404, NO_TEMPLATE)
            source, title = template.manifest, title or template.title
        if title is None:
            raise HTTPException(422, NEEDS_TITLE)
        name = app_name(title, await taken_names(connection))
        manifest = blank(name, title) if source is None else renamed(source, name)
        fresh = manifest | {"title": title, "version": FIRST_VERSION}
        return await add(connection, fresh, admin, wanted.template, logo)


@router.get("/drafts/{draft_id}")
async def get_draft(draft_id: int, request: Request, admin: Admin) -> Draft:
    async with request.app.state.database.service_session(admin) as connection:
        row = await draft_of(connection, draft_id)
        published = await published_of(connection, row["app"])
    manifest = json.loads(row["manifest"])
    return Draft(
        id=row["id"],
        revision=row["revision"],
        manifest=manifest,
        template=row["template"],
        problems=problems_of(manifest),
        kinds=kinds_of(manifest),
        updated_at=row["updated_at"],
        updated_name=row["updated_name"],
        published=published,
    )


@router.get("/drafts/{draft_id}/model")
async def get_model(draft_id: int, request: Request, admin: Admin) -> DraftModel:
    async with request.app.state.database.service_session(admin) as connection:
        row = await draft_of(connection, draft_id)
    manifest = json.loads(row["manifest"])
    if problems_of(manifest):
        raise HTTPException(409, NOT_VALID)
    checked = Manifest.model_validate(cleaned(manifest))
    return DraftModel(
        name=checked.name,
        title=checked.title,
        roles=manifest["roles"],
        entities=described(checked.entities, preview=True),
        color=checked.color,
        logo=checked.logo,
        **described_pages(checked.home, checked.menu),
    )


async def store(
    connection: Connection, row: Record, revision: int, manifest: dict[str, Any], admin: Caller
) -> Saved:
    content = json.dumps(manifest)
    claims = admin.claims
    values = (row["id"], revision, manifest["name"], content, claims["sub"], name_of(claims))
    try:
        saved = await connection.fetchrow(SAVE, *values)
    except UniqueViolationError:
        raise HTTPException(409, NAME_TAKEN) from None
    if saved is None:
        raise HTTPException(409, CHANGED.format(name=row["updated_name"] or SOMEONE))
    return Saved(**saved, problems=problems_of(manifest), kinds=kinds_of(manifest))


@router.put("/drafts/{draft_id}")
async def save_draft(draft_id: int, change: Change, request: Request, admin: Admin) -> Saved:
    async with request.app.state.database.service_session(admin) as connection:
        row = await draft_of(connection, draft_id)
        manifest = change.manifest | {"name": row["app"]}
        return await store(connection, row, change.revision, manifest, admin)


@router.delete("/drafts/{draft_id}", status_code=204)
async def delete_draft(draft_id: int, request: Request, admin: Admin) -> None:
    async with request.app.state.database.service_session(admin) as connection:
        await connection.execute(DELETE, draft_id)


@router.post("/drafts/{draft_id}/name")
async def rename_draft(draft_id: int, wanted: NewName, request: Request, admin: Admin) -> DraftRef:
    async with request.app.state.database.service_session(admin) as connection:
        row = await draft_of(connection, draft_id)
        if await installed_of(connection, row["app"]) is not None:
            raise HTTPException(409, NAME_FIXED)
        if wanted.name != row["app"]:
            taken = await taken_names(connection)
            reserved = wanted.name in RESERVED_NAMES or wanted.name.startswith(RESERVED_PREFIX)
            if reserved or wanted.name in taken:
                raise HTTPException(409, NAME_TAKEN)
            manifest = renamed(json.loads(row["manifest"]), wanted.name)
            await store(connection, row, row["revision"], manifest, admin)
    return DraftRef(id=draft_id)


def unpacked(content: bytes) -> bytes:
    reader = zlib.decompressobj(wbits=GZIP)
    try:
        found = reader.decompress(content, LARGEST + 1)
    except zlib.error:
        raise HTTPException(422, NOT_GZIP) from None
    if len(found) > LARGEST:
        raise HTTPException(413, FILE_TOO_LARGE)
    if not reader.eof:
        raise HTTPException(422, NOT_GZIP)
    return found


@router.put("/drafts/{draft_id}/files/{kind}/{name}", status_code=204)
async def keep_file(
    draft_id: int, kind: FileKind, name: FileName, request: Request, admin: Admin
) -> None:
    content = await content_of(request, FILE_TOO_LARGE)
    unpacked(content)
    async with request.app.state.database.service_session(admin) as connection:
        await draft_of(connection, draft_id)
        await connection.execute(KEEP_FILE, draft_id, f"{kind}/{name}", content)


@router.get("/drafts/{draft_id}/files/{kind}/{name}")
async def get_file(
    draft_id: int, kind: FileKind, name: FileName, request: Request, admin: Admin
) -> Response:
    async with request.app.state.database.service_session(admin) as connection:
        content = await connection.fetchval(FILE, draft_id, f"{kind}/{name}")
    if content is None:
        raise HTTPException(404, NO_FILE)
    return Response(unpacked(content), media_type="application/json")


@router.put("/drafts/{draft_id}/logo")
async def keep_logo(draft_id: int, request: Request, admin: Admin) -> Logo:
    content = await content_of(request, LOGO_TOO_LARGE)
    if len(content) > LOGO_SIZE:
        raise HTTPException(413, LOGO_TOO_LARGE)
    name = logos.name_of(content)
    if name is None:
        raise HTTPException(422, NOT_LOGO)
    async with request.app.state.database.service_session(admin) as connection:
        await draft_of(connection, draft_id)
        await keep_logo_file(connection, draft_id, content)
    return Logo(logo=name)


@router.get("/drafts/{draft_id}/logo/{name}")
async def get_logo(draft_id: int, name: LogoName, request: Request, admin: Admin) -> Response:
    async with request.app.state.database.service_session(admin) as connection:
        content = await connection.fetchval(FILE, draft_id, LOGO_FILE.format(name))
    if content is None:
        raise HTTPException(404, NO_LOGO)
    return Response(content, media_type=ui.type_of(name), headers=ui.STRICT)


async def starting_files(
    connection: Connection, draft_id: int, manifest: dict[str, Any]
) -> dict[str, bytes]:
    found = {}
    for entity in manifest["entities"]:
        if FROM_SHEET in entity:
            content = await connection.fetchval(FILE, draft_id, f"data/{entity['name']}")
            if content is None:
                raise HTTPException(409, NOT_PACKED.format(title=entity["title"]))
            rows = unpacked(content)
            if rows != NO_ROWS:
                found[entity["name"]] = rows
    return found


async def packed(connection: Connection, draft_id: int) -> tuple[str, str, bytes]:
    row = await draft_of(connection, draft_id)
    manifest = json.loads(row["manifest"])
    installed = await installed_of(connection, row["app"])
    if problems_of(manifest):
        raise HTTPException(409, NOT_READY)
    version = next_version(installed["version"] if installed else None)
    files = await starting_files(connection, draft_id, manifest)
    logo = None
    if logos.KEY in manifest:
        logo = await connection.fetchval(FILE, draft_id, LOGO_FILE.format(manifest[logos.KEY]))
        if logo is None:
            raise HTTPException(409, NO_LOGO)
    return row["app"], version, package_of(manifest, version, files, logo)


@router.post("/drafts/{draft_id}/package", status_code=201)
async def pack_draft(draft_id: int, request: Request, admin: Admin) -> Package:
    async with request.app.state.database.service_session(admin) as connection:
        name, version, content = await packed(connection, draft_id)
        sub = admin.claims["sub"]
        file = f"{name}-{version}.zip"
        package_id = await connection.fetchval(ADD_PACKAGE, file, len(content), sub)
        for part, at in enumerate(range(0, len(content), PART_SIZE)):
            piece = content[at : at + PART_SIZE]
            await connection.execute(ADD_PART, package_id, part, piece, PART_SIZE)
    return Package(id=package_id, part_size=PART_SIZE)


@router.get("/drafts/{draft_id}/package")
async def export_draft(draft_id: int, request: Request, admin: Admin) -> Response:
    async with request.app.state.database.service_session(admin) as connection:
        return package_reply(*await packed(connection, draft_id))


def checked_app(name: str) -> str:
    if not re.fullmatch(NAME_PATTERN, name):
        raise HTTPException(404, NO_APP)
    return name


@router.get("/apps/{name}/package")
async def export_app(name: str, request: Request, admin: Admin) -> Response:
    async with request.app.state.database.service_session(admin) as connection:
        manifest = await app_manifest(connection, checked_app(name))
    version = manifest["version"]
    logo = logos.installed_logo(request.app.state.apps_folder, name, manifest.get(logos.KEY))
    content = package_of(logos.with_logo(manifest, logo), version, logo=logo)
    return package_reply(name, version, content)


@router.get("/apps/{name}/versions")
async def list_versions(name: str, request: Request, admin: Admin) -> list[Version]:
    async with request.app.state.database.service_session(admin) as connection:
        rows = await connection.fetch(VERSIONS, checked_app(name))
    return [Version(**row) for row in rows]
