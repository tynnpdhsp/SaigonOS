# SPDX-License-Identifier: Apache-2.0
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

import asyncpg
from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from saigonos_core.api import UNAUTHORIZED, UNAVAILABLE, Message, User
from saigonos_core.patterns import SQL_NAME_PATTERN

SHOWN = 20
LONGEST_BODY = 4000
MOST_MENTIONS = 20
MOST_FILES = 10
REFUSED = re.compile("PT([45][0-9]{2})")
PEOPLE = "SELECT id, full_name, unit FROM core.app_people($1, NULL, $2) WHERE id <> core.uid()"
DELEGATIONS = "SELECT * FROM core.my_delegations()"
DELEGATE = "SELECT core.delegate($1, $2, $3, $4)"
END = "SELECT core.end_delegation($1)"
COMMENTS = "SELECT * FROM core.comments_of($1, $2)"
COMMENT = "SELECT core.comment_on_row($1, $2, $3, $4, $5::jsonb)"
DROP = "SELECT core.drop_comment($1)"
NO_DELEGATION = "Không tìm thấy lần ủy quyền này"
NO_COMMENT = "Không tìm thấy trao đổi này trong số các trao đổi của bạn"
ONLY_APPS = "Access token không thuộc ứng dụng nào, hoặc người gọi chưa có role của ứng dụng"
FORBIDDEN = {403: {"model": Message, "description": ONLY_APPS}}

router = APIRouter()

TableName = Annotated[
    str, Path(pattern=SQL_NAME_PATTERN, max_length=28, description="Tên thực thể của ứng dụng")
]
RowId = Annotated[int, Path(ge=1, le=2**63 - 1, description="Số id của dòng")]
RecordId = Annotated[int, Path(ge=1, le=2**63 - 1)]


class Colleague(BaseModel):
    id: str = Field(description="Claim sub của người dùng")
    full_name: str
    unit: str | None


class Delegation(BaseModel):
    id: int
    giver: str
    giver_name: str | None
    receiver: str
    receiver_name: str | None
    from_day: date
    to_day: date
    note: str | None
    given: bool = Field(description="Người gọi là người ủy quyền")
    active: bool = Field(description="Lần ủy quyền đang có hiệu lực hôm nay")


class NewDelegation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    receiver: str = Field(max_length=255, description="Claim sub của người nhận ủy quyền")
    from_day: date
    to_day: date = Field(description="Ngày cuối cùng còn hiệu lực")
    note: str | None = Field(None, max_length=500)


class NamedPerson(BaseModel):
    id: str
    full_name: str


class Comment(BaseModel):
    id: int
    author: str
    author_name: str | None
    mine: bool = Field(description="Người gọi viết trao đổi này nên xóa được")
    body: str
    mentions: list[NamedPerson]
    files: list[dict[str, Any]]
    created_at: datetime


class NewComment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=LONGEST_BODY)
    mentions: list[str] = Field(
        default_factory=list,
        max_length=MOST_MENTIONS,
        description="Claim sub của những người được nhắc tới. Họ nhận được thông báo",
    )
    files: list[UUID] = Field(
        default_factory=list,
        max_length=MOST_FILES,
        description="Mã của các file mà người gọi vừa tải lên",
    )


class Created(BaseModel):
    id: int


@contextmanager
def told() -> Iterator[None]:
    try:
        yield
    except asyncpg.PostgresError as error:
        found = REFUSED.fullmatch(error.sqlstate or "")
        if found is None:
            raise
        raise HTTPException(int(found[1]), error.args[0]) from None


@router.get(
    "/people",
    summary="Tìm người dùng của ứng dụng đang gọi",
    description=(
        "Trả về những người khác có role của ứng dụng, tìm theo họ tên không phân biệt dấu. "
        "Danh sách trống khi access token không thuộc ứng dụng nào"
    ),
    responses=UNAUTHORIZED | UNAVAILABLE,
)
async def find_people(
    request: Request, user: User, q: Annotated[str, Query(max_length=100)] = ""
) -> list[Colleague]:
    async with request.app.state.database.session(user) as connection:
        rows = await connection.fetch(PEOPLE, q, SHOWN + 1)
    return [Colleague(**row) for row in rows[:SHOWN]]


@router.get(
    "/delegations",
    summary="Các lần ủy quyền của người gọi trong ứng dụng",
    description="Gồm các lần ủy quyền cho người khác và các lần được ủy quyền, chưa hết hạn",
    responses=UNAUTHORIZED | FORBIDDEN | UNAVAILABLE,
)
async def list_delegations(request: Request, user: User) -> list[Delegation]:
    async with request.app.state.database.session(user) as connection:
        with told():
            rows = await connection.fetch(DELEGATIONS)
    return [Delegation(**row) for row in rows]


@router.post(
    "/delegations",
    status_code=201,
    summary="Ủy quyền xử lý theo khoảng ngày",
    description=(
        "Trong khoảng ngày này, người nhận xử lý thay các việc đang chờ người gọi trong ứng dụng. "
        "Quá trình xử lý ghi rõ ai làm thay ai"
    ),
    responses=UNAUTHORIZED
    | FORBIDDEN
    | {409: {"model": Message, "description": "Đã ủy quyền cho người này trong khoảng ngày đó"}}
    | UNAVAILABLE,
)
async def delegate(wanted: NewDelegation, request: Request, user: User) -> Created:
    values = (wanted.receiver, wanted.from_day, wanted.to_day, wanted.note)
    async with request.app.state.database.session(user) as connection:
        with told():
            return Created(id=await connection.fetchval(DELEGATE, *values))


@router.delete(
    "/delegations/{delegation_id}",
    status_code=204,
    summary="Kết thúc một lần ủy quyền của người gọi",
    responses=UNAUTHORIZED
    | FORBIDDEN
    | {404: {"model": Message, "description": NO_DELEGATION}}
    | UNAVAILABLE,
)
async def end_delegation(delegation_id: RecordId, request: Request, user: User) -> None:
    async with request.app.state.database.session(user) as connection:
        with told():
            ended = await connection.fetchval(END, delegation_id)
    if not ended:
        raise HTTPException(404, NO_DELEGATION)


def comment_of(row: asyncpg.Record) -> Comment:
    found = dict(row)
    return Comment(
        **found | {key: json.loads(found[key]) for key in ("mentions", "files")},
    )


@router.get(
    "/rows/{table}/{row}/comments",
    summary="Trao đổi ở một dòng dữ liệu",
    description="Ai xem được dòng thì đọc và viết được trao đổi của dòng đó",
    responses=UNAUTHORIZED
    | FORBIDDEN
    | {404: {"model": Message, "description": "Không có dòng này hoặc người gọi không xem được"}}
    | UNAVAILABLE,
)
async def list_comments(
    table: TableName, row: RowId, request: Request, user: User
) -> list[Comment]:
    async with request.app.state.database.session(user) as connection:
        with told():
            rows = await connection.fetch(COMMENTS, table, row)
    return [comment_of(item) for item in rows]


@router.post(
    "/rows/{table}/{row}/comments",
    status_code=201,
    summary="Viết trao đổi ở một dòng dữ liệu",
    description="Người được nhắc tới và người tạo dòng nhận được thông báo",
    responses=UNAUTHORIZED
    | FORBIDDEN
    | {404: {"model": Message, "description": "Không có dòng này hoặc người gọi không xem được"}}
    | UNAVAILABLE,
)
async def add_comment(
    table: TableName, row: RowId, wanted: NewComment, request: Request, user: User
) -> Created:
    files = json.dumps([str(file) for file in wanted.files]) if wanted.files else None
    async with request.app.state.database.session(user) as connection:
        try:
            with told():
                made = await connection.fetchval(
                    COMMENT, table, row, wanted.body, wanted.mentions, files
                )
        except asyncpg.ForeignKeyViolationError as error:
            raise HTTPException(422, error.args[0]) from None
    return Created(id=made)


@router.delete(
    "/comments/{comment_id}",
    status_code=204,
    summary="Xóa một trao đổi của người gọi",
    responses=UNAUTHORIZED
    | FORBIDDEN
    | {404: {"model": Message, "description": NO_COMMENT}}
    | UNAVAILABLE,
)
async def drop_comment(comment_id: RecordId, request: Request, user: User) -> None:
    async with request.app.state.database.session(user) as connection:
        with told():
            dropped = await connection.fetchval(DROP, comment_id)
    if not dropped:
        raise HTTPException(404, NO_COMMENT)
