# SPDX-License-Identifier: Apache-2.0
import json
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from tempfile import SpooledTemporaryFile
from typing import Annotated, Any, NamedTuple

import asyncpg
from fastapi import APIRouter, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from starlette.concurrency import run_in_threadpool

from saigonos_core.api import UNAVAILABLE, Message
from saigonos_core.callers import ANON, Caller
from saigonos_core.entities import Entity
from saigonos_core.files import CONTENT, MB, SPOOL_SIZE, receive
from saigonos_core.kinds import KINDS, checked_name
from saigonos_core.modeling import Model, described_form
from saigonos_core.patterns import NAME_PATTERN, SQL_NAME_PATTERN
from saigonos_core.public_forms import FILE_SIZE, MOST_FILES, PublicForm
from saigonos_core.storage import QUARANTINE, StorageError
from saigonos_core.tickets import ExpiredTicketError, InvalidTicketError, Tickets, hashed

ENTITIES = """
SELECT manifest -> 'entities' FROM core.apps WHERE name = $1 AND applied_at IS NOT NULL
"""
OPEN = "SELECT core.open_ticket($1, $2, $3, $4)"
SEND = "SELECT core.send_public($1, $2, $3, $4::jsonb)"
RESULT = "SELECT core.public_result($1, $2)"
HOLD = "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))"
FILES = "SELECT count(*) FROM core.files WHERE ticket = $1"
DECLARE = "INSERT INTO core.files (name, type, size, ticket) VALUES ($1, $2, $3, $4) RETURNING id"
FINISH = """
UPDATE core.files SET status = 'pending_scan', sha256 = $2, uploaded_at = now() WHERE id = $1
"""
MODEL = TypeAdapter(list[Entity])
REFUSED = re.compile(r"PT(\d{3})")
LONGEST = 200_000
NO_FORM = "Không có biểu mẫu này"
NO_RESULT = "Không tìm thấy kết quả của mã này. Hãy kiểm tra lại mã"
NOT_CHECKED = "Chưa xác nhận được trình duyệt. Hãy tải lại trang"
EXPIRED = "Trang đã mở quá lâu. Hãy tải lại trang"
NOT_ASKED = "Biểu mẫu không có trường {name}"
TOO_LONG = "Nội dung gửi quá dài"
TOO_MANY = f"Mỗi lần gửi đính kèm được tối đa {MOST_FILES} file"
NOT_ALLOWED = "Loại file này không dùng được"
NO_STORAGE = "Chưa nhận được file. Hãy thử lại sau ít phút"
WRONG_TYPE = "Có giá trị không đúng định dạng"
MISSING = {404: {"model": Message, "description": NO_FORM}}
CHECKED = {
    403: {"model": Message, "description": "Vé không hợp lệ hoặc chưa có đáp số đúng"},
    410: {"model": Message, "description": "Vé đã hết hạn"},
    429: {"model": Message, "description": "Địa chỉ mạng này đã gửi quá nhiều lần"},
}
NO_STORE = {"Cache-Control": "no-store"}

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/public")

AppName = Annotated[str, Path(pattern=NAME_PATTERN, max_length=40, description="Tên ứng dụng")]
TableName = Annotated[
    str, Path(pattern=SQL_NAME_PATTERN, max_length=28, description="Tên thực thể có `public`")
]
Ticket = Annotated[str, Field(max_length=100, description="Vé nhận khi mở biểu mẫu")]
Answer = Annotated[
    str,
    Field(
        max_length=20,
        description=(
            "Một số để SHA-256 của `<phần đầu của vé>.<số đó>` bắt đầu bằng ít nhất `bits` bit 0. "
            "Phần đầu của vé là phần đứng trước dấu chấm đầu tiên"
        ),
    ),
]


class Sending(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: Ticket
    answer: Answer
    data: dict[str, Any] = Field(description="Giá trị của các trường trong biểu mẫu")


class Sent(BaseModel):
    code: str | None = Field(description="Mã tra cứu, khi biểu mẫu có trang tra cứu")


class Asked(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=40, description="Mã tra cứu")


class Attached(BaseModel):
    id: str


class Opened(NamedTuple):
    app: str
    entity: Entity
    form: PublicForm
    entities: list[Entity]


def tickets_of(request: Request) -> Tickets:
    return request.app.state.tickets


@asynccontextmanager
async def as_app(request: Request, app: str) -> AsyncIterator[asyncpg.Connection]:
    caller = Caller(ANON, {"role": ANON, "azp": app})
    async with request.app.state.database.service_session(caller) as connection:
        yield connection


async def opened(request: Request, app: str, table: str) -> Opened:
    async with request.app.state.database.transaction() as connection:
        found = await connection.fetchval(ENTITIES, app)
    entities = MODEL.validate_python(json.loads(found or "[]"))
    entity = next((entity for entity in entities if entity.name == table), None)
    if entity is None or entity.public is None:
        raise HTTPException(404, NO_FORM)
    return Opened(app, entity, entity.public, entities)


# Địa chỉ mạng do API Gateway ghi vào header, service này không mở ra ngoài
def sender_of(request: Request) -> str:
    client = request.client.host if request.client else ""
    return tickets_of(request).sender(request.headers.get("x-real-ip", client))


async def checked(request: Request, place: Opened, ticket: str, answer: str) -> str:
    try:
        nonce = tickets_of(request).check(place.app, place.entity.name, ticket, answer)
    except InvalidTicketError:
        raise HTTPException(403, NOT_CHECKED) from None
    except ExpiredTicketError:
        raise HTTPException(410, EXPIRED) from None
    try:
        async with as_app(request, place.app) as connection:
            await connection.execute(
                OPEN, place.entity.name, nonce, sender_of(request), place.form.limit
            )
    except asyncpg.PostgresError as error:
        found = REFUSED.fullmatch(error.sqlstate or "")
        if found is None:
            raise
        raise HTTPException(int(found[1]), error.args[0], {"Retry-After": "600"}) from None
    return nonce


@router.get(
    "/{app}/{table}",
    summary="Mở một biểu mẫu công khai",
    description=(
        "Trả về các trường của biểu mẫu và một vé dùng cho một lần gửi, có hạn 2 giờ. Lời gọi này "
        "và các lời gọi sau của biểu mẫu không cần access token"
    ),
    responses=MISSING | UNAVAILABLE,
)
async def open_form(
    app: AppName, table: TableName, request: Request, response: Response
) -> dict[str, Any]:
    place = await opened(request, app, table)
    response.headers.update(NO_STORE)
    tickets = tickets_of(request)
    return (described_form(Model(place.entities), place.entity) or {}) | {
        "ticket": tickets.issue(app, table),
        "bits": tickets.bits,
    }


@router.put(
    "/{app}/{table}/files",
    status_code=201,
    summary="Tải một file của biểu mẫu công khai lên",
    description=(
        f"File được quét mã độc như mọi file khác. Mỗi lần gửi có tối đa {MOST_FILES} file, mỗi "
        f"file tối đa {FILE_SIZE} MB"
    ),
    responses=MISSING | CHECKED | UNAVAILABLE,
    openapi_extra=CONTENT,
)
async def upload(
    app: AppName,
    table: TableName,
    request: Request,
    name: Annotated[str, Query(description="Tên file, gồm cả phần mở rộng")],
    type: Annotated[str, Query(description="Loại file (MIME type)")],
    ticket: Annotated[str, Header(alias="X-SaigonOS-Ticket", max_length=100)],
    answer: Annotated[str, Header(alias="X-SaigonOS-Answer", max_length=20)],
) -> Attached:
    place = await opened(request, app, table)
    if type not in KINDS or not any(field.type == "file" for field in place.entity.fields):
        raise HTTPException(415, NOT_ALLOWED)
    try:
        name = checked_name(name, type)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    nonce = await checked(request, place, ticket, answer)
    size = min(FILE_SIZE, request.app.state.settings.max_file_size)
    with SpooledTemporaryFile(SPOOL_SIZE) as spool:
        received = await receive(request, spool, size * MB)
        if received.size > size * MB:
            raise HTTPException(413, f"File vượt quá {size} MB")
        if received.size == 0 or not KINDS[type].matches(received.header):
            raise HTTPException(422, "Nội dung của file không đúng định dạng")
        spool.seek(0)
        async with as_app(request, app) as connection:
            await connection.execute(HOLD, nonce)
            if await connection.fetchval(FILES, nonce) >= MOST_FILES:
                raise HTTPException(422, TOO_MANY)
            file_id = await connection.fetchval(DECLARE, name, type, received.size, nonce)
        try:
            put = request.app.state.storage.put
            content = (QUARANTINE, str(file_id), spool, received.size, received.sha256, type)
            await run_in_threadpool(put, *content)
        except StorageError as error:
            logger.warning("Không lưu được file %s vào kho file: %s", file_id, error)
            raise HTTPException(503, NO_STORAGE) from None
    async with as_app(request, app) as connection:
        await connection.execute(FINISH, file_id, received.sha256)
    request.app.state.scans.notify()
    return Attached(id=str(file_id))


# Lỗi có cùng dạng với API dữ liệu, để giao diện biết trường nào sai
def refusal(entity: Entity, error: asyncpg.PostgresError) -> JSONResponse:
    code, message = error.sqlstate or "", error.args[0]
    found = REFUSED.fullmatch(code)
    if found is None and not code.startswith(("22", "23")):
        raise error
    if code.startswith("22"):
        message = WRONG_TYPE
    rules = {f"{entity.name}_{rule.name}_rule": rule.message for rule in entity.rules}
    message = rules.get(getattr(error, "constraint_name", None) or "", message)
    status = int(found[1]) if found else 409 if code == "23505" else 400
    return JSONResponse({"code": code, "message": message}, status)


@router.post(
    "/{app}/{table}",
    status_code=201,
    summary="Gửi một biểu mẫu công khai",
    description=(
        "Thêm một dòng vào thực thể, chỉ gồm các trường của biểu mẫu. Gửi lại cùng một vé không "
        "thêm dòng nữa mà nhận lại mã tra cứu của lần gửi trước"
    ),
    response_model=Sent,
    responses=MISSING | CHECKED | UNAVAILABLE,
)
async def send(
    app: AppName, table: TableName, sending: Sending, request: Request
) -> Sent | JSONResponse:
    place = await opened(request, app, table)
    for name in sending.data:
        if name not in place.form.fields:
            shown = name[:40].encode(errors="replace").decode()
            raise HTTPException(422, NOT_ASKED.format(name=shown))
    content = json.dumps(sending.data, ensure_ascii=False)
    if len(content) > LONGEST:
        raise HTTPException(413, TOO_LONG)
    nonce = await checked(request, place, sending.ticket, sending.answer)
    code = tickets_of(request).code(nonce) if place.form.results else None
    try:
        async with as_app(request, app) as connection:
            await connection.execute(SEND, table, nonce, code and hashed(code), content)
    except asyncpg.PostgresError as error:
        return refusal(place.entity, error)
    return Sent(code=code)


@router.post(
    "/{app}/{table}/result",
    summary="Tra cứu kết quả bằng mã",
    description="Trả về giá trị của các trường khai ở `results` và lúc gửi",
    responses={404: {"model": Message, "description": NO_RESULT}} | UNAVAILABLE,
)
async def find_result(
    app: AppName, table: TableName, asked: Asked, request: Request, response: Response
) -> dict[str, Any]:
    await opened(request, app, table)
    async with as_app(request, app) as connection:
        found = await connection.fetchval(RESULT, table, hashed(asked.code))
    if found is None:
        raise HTTPException(404, NO_RESULT)
    response.headers.update(NO_STORE)
    return json.loads(found)
