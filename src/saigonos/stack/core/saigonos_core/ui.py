# SPDX-License-Identifier: Apache-2.0
import gzip
import html
import json
import os
import re
import stat
from collections import OrderedDict
from email.utils import formatdate
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from asyncpg import Record
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import TypeAdapter

from saigonos_core.database import UNAVAILABLE
from saigonos_core.entities import Entity
from saigonos_core.manifest import NAME_PATTERN
from saigonos_core.modeling import described, described_pages
from saigonos_core.screens import Block, MenuItem

APPS = Path("/apps")
WEB = Path(__file__).with_name("web")
FIND = """
SELECT title, manifest ->> 'ui' AS ui, manifest ? 'entities' AS modeled,
    manifest ->> 'color' AS color, manifest ->> 'logo' AS logo
FROM core.apps
WHERE name = $1 AND applied_at IS NOT NULL
"""
MANIFEST = "SELECT manifest FROM core.apps WHERE name = $1"
INDEX = "index.html"
API = "api"
ASSETS = "assets"
SHARED = "shared"
MODEL = "model"
MODEL_FILE = "model.json"
PUBLIC = "gui"
PUBLIC_INDEX = "public.html"
LOGO_FILE = "logo"
CORE_LOGO = "assets/shared/logo.svg"
COLOR = "green"
MODEL_ENTITIES = TypeAdapter(list[Entity])
BLOCKS = TypeAdapter(list[Block])
MENU = TypeAdapter(list[MenuItem])
SEGMENT = re.compile(r"[^/\\\x00-\x1f\x7f.][^/\\\x00-\x1f\x7f]*")
POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
    "frame-src 'self'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'; "
    "object-src 'none'"
)
SECURITY = {
    "Content-Security-Policy": POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
STRICT_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors "
)
STRICT = SECURITY | {
    "Content-Security-Policy": f"{STRICT_POLICY}'none'",
    "Referrer-Policy": "no-referrer",
}
TEXT = "; charset=utf-8"
TYPES = {
    ".html": "text/html" + TEXT,
    ".js": "text/javascript" + TEXT,
    ".mjs": "text/javascript" + TEXT,
    ".css": "text/css" + TEXT,
    ".txt": "text/plain" + TEXT,
    ".json": "application/json",
    ".map": "application/json",
    ".webmanifest": "application/manifest+json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".wasm": "application/wasm",
    ".pdf": "application/pdf",
}
BINARY = "application/octet-stream"
COMPRESSIBLE = frozenset(
    {".html", ".js", ".mjs", ".css", ".txt", ".json", ".map", ".webmanifest", ".svg", ".wasm"}
)
SMALLEST = 1024
PACKED_FILES = 64
PACKED: OrderedDict[tuple[int, int, int, int], bytes] = OrderedDict()
FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK

router = APIRouter(include_in_schema=False)


def parts_of(path: str) -> list[str] | None:
    parts = path.split("/")
    if parts[-1] == "":
        parts.pop()
    if not all(SEGMENT.fullmatch(part) for part in parts):
        return None
    return parts


def type_of(name: str) -> str:
    return TYPES.get(PurePosixPath(name).suffix.lower(), BINARY)


def open_file(base: Path, parts: list[str]) -> tuple[int, os.stat_result] | None:
    try:
        folder = os.open(base, FOLDER_FLAGS)
    except OSError:
        return None
    try:
        for part in parts[:-1]:
            inner = os.open(part, FOLDER_FLAGS, dir_fd=folder)
            os.close(folder)
            folder = inner
        found = os.open(parts[-1], FILE_FLAGS, dir_fd=folder)
    except OSError:
        return None
    finally:
        os.close(folder)
    info = os.fstat(found)
    if not stat.S_ISREG(info.st_mode):
        os.close(found)
        return None
    return found, info


def matches(tag: str, header: str) -> bool:
    wanted = (item.strip().removeprefix("W/") for item in header.split(","))
    return any(item in (tag, "*") for item in wanted)


def weight_of(parameters: list[str]) -> float:
    for parameter in parameters:
        key, _, value = parameter.partition("=")
        if key.strip().lower() == "q":
            try:
                return float(value)
            except ValueError:
                return 0.0
    return 1.0


def accepts_gzip(header: str) -> bool:
    weights = {}
    for item in header.split(","):
        coding, *parameters = item.split(";")
        weights.setdefault(coding.strip().lower(), weight_of(parameters))
    return weights.get("gzip", weights.get("*", 0.0)) > 0


def packed(info: os.stat_result, content: bytes) -> bytes:
    key = (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size)
    found = PACKED.get(key)
    if found is None:
        found = gzip.compress(content, compresslevel=6, mtime=0)
        PACKED[key] = found
        if len(PACKED) > PACKED_FILES:
            PACKED.popitem(last=False)
    else:
        PACKED.move_to_end(key)
    return found


def file_response(
    request: Request,
    opened: tuple[int, os.stat_result],
    name: str,
    security: dict[str, str] = SECURITY,
) -> Response:
    found, info = opened
    index = name == INDEX
    packable = PurePosixPath(name).suffix.lower() in COMPRESSIBLE and info.st_size >= SMALLEST
    zipped = packable and accepts_gzip(request.headers.get("accept-encoding", ""))
    variant = "-gzip" if zipped else ""
    tag = f'"{info.st_mtime_ns:x}-{info.st_size:x}{variant}"'
    headers = security | {
        "Cache-Control": "no-store" if index else "no-cache",
        "ETag": tag,
        "Last-Modified": formatdate(info.st_mtime, usegmt=True),
    }
    if packable:
        headers["Vary"] = "Accept-Encoding"
    with os.fdopen(found, "rb") as file:
        if not index and matches(tag, request.headers.get("if-none-match", "")):
            return Response(status_code=304, headers=headers)
        content = file.read()
    if zipped:
        headers["Content-Encoding"] = "gzip"
        content = packed(info, content)
    return Response(content, media_type=type_of(name), headers=headers)


def not_found(detail: str) -> HTTPException:
    return HTTPException(404, detail, SECURITY)


def web_page(
    request: Request,
    site: str,
    path: str,
    names: dict[str, str] | None = None,
    index: str = INDEX,
    policy: str = STRICT["Content-Security-Policy"],
) -> Response:
    parts = parts_of(path)
    if parts is None or parts[:1] == [API]:
        raise not_found("Không tìm thấy trang")
    if parts[:1] == [ASSETS] and parts[1:2] in ([site], [SHARED]) and parts[-1] != INDEX:
        opened = open_file(WEB, parts[1:])
        if opened is not None:
            return file_response(request, opened, parts[-1], STRICT)
    if parts and PurePosixPath(parts[-1]).suffix:
        raise not_found("Không tìm thấy file")
    page = (WEB / site / index).read_text(encoding="utf-8")
    for key, value in (names or {}).items():
        page = page.replace(f"{{{{{key}}}}}", html.escape(value))
    headers = STRICT | {"Content-Security-Policy": policy, "Cache-Control": "no-store"}
    return Response(page, media_type=TYPES[".html"], headers=headers)


class AppPages(NamedTuple):
    title: str
    folder: list[str] | None
    color: str = COLOR
    logo: str | None = None


async def read(request: Request, query: str, name: str) -> Record | None:
    try:
        async with request.app.state.database.transaction() as connection:
            return await connection.fetchrow(query, name)
    except UNAVAILABLE:
        raise HTTPException(503, "Không kết nối được cơ sở dữ liệu") from None


async def pages_of(request: Request, name: str) -> AppPages:
    if not re.fullmatch(NAME_PATTERN, name):
        raise not_found("Không tìm thấy ứng dụng")
    row = await read(request, FIND, name)
    parts = parts_of(row["ui"]) if row and row["ui"] else None
    if parts:
        return AppPages(row["title"], [name, *parts])
    if row and row["modeled"]:
        return AppPages(row["title"], None, row["color"] or COLOR, row["logo"])
    raise not_found("Không tìm thấy giao diện của ứng dụng")


async def model_file(request: Request, name: str, title: str) -> Response:
    row = await read(request, MANIFEST, name)
    manifest = json.loads(row["manifest"] if row else "{}")
    entities = MODEL_ENTITIES.validate_python(manifest.get("entities", []))
    pages = described_pages(
        BLOCKS.validate_python(manifest.get("home", [])),
        MENU.validate_python(manifest.get("menu", [])),
    )
    content = {"name": name, "title": title, "entities": described(entities), **pages}
    return JSONResponse(content, headers=STRICT | {"Cache-Control": "no-store"})


def logo_file(request: Request, name: str, logo: str | None) -> Response:
    parts = parts_of(logo) if logo else None
    opened = open_file(request.app.state.apps_folder, [name, *parts]) if parts else None
    if opened is None:
        raise not_found("Không tìm thấy logo")
    return file_response(request, opened, parts[-1], STRICT)


@router.api_route("/apps/{name}", methods=["GET", "HEAD"])
async def app_root(request: Request, name: str) -> Response:
    await pages_of(request, name)
    return RedirectResponse(f"/apps/{name}/", 308, SECURITY)


@router.api_route("/apps/{name}/{path:path}", methods=["GET", "HEAD"])
async def app_file(request: Request, name: str, path: str) -> Response:
    title, folder, color, logo = await pages_of(request, name)
    if folder is None:
        if path == MODEL_FILE:
            return await model_file(request, name, title)
        if path == LOGO_FILE:
            return logo_file(request, name, logo)
        look = {"color": color, "logo": LOGO_FILE if logo else CORE_LOGO}
        index = PUBLIC_INDEX if path.split("/")[0] == PUBLIC else INDEX
        return web_page(request, MODEL, path, {"name": name, "title": title} | look, index)
    parts = parts_of(path)
    if parts is None or parts[:1] == [API]:
        raise not_found("Không tìm thấy file")
    base = request.app.state.apps_folder
    opened = open_file(base, [*folder, *parts]) if parts else None
    if opened is not None:
        return file_response(request, opened, parts[-1])
    if parts and PurePosixPath(parts[-1]).suffix:
        raise not_found("Không tìm thấy file")
    index = open_file(base, [*folder, INDEX])
    if index is None:
        raise not_found("Không tìm thấy file index.html của ứng dụng")
    return file_response(request, index, INDEX)
