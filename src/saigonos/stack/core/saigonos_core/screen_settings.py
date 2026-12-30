# SPDX-License-Identifier: Apache-2.0
import json
from typing import Annotated, Any

from fastapi import APIRouter, Path, Request
from pydantic import BaseModel, ConfigDict, Field

from saigonos_core.api import UNAUTHORIZED, UNAVAILABLE, User
from saigonos_core.colleagues import FORBIDDEN, told
from saigonos_core.screens import COLUMNS, SORTS

MINE = "SELECT core.my_screens()"
KEEP = "SELECT core.keep_screen($1, $2::jsonb)"
SAVED_FILTERS = 20
QUERY_LENGTH = 1000

router = APIRouter()

ScreenName = Annotated[
    str,
    Path(
        pattern=r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)?$",
        max_length=60,
        description="Tên thực thể, hoặc tên thực thể kèm tên màn hình. Ví dụ: don_nghi.cho_duyet",
    ),
]
Name = Annotated[str, Field(min_length=1, max_length=60)]


class SavedFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=1, max_length=100)]
    query: Annotated[str, Field(max_length=QUERY_LENGTH)] = Field(
        description="Phần truy vấn của đường dẫn mở màn hình với bộ lọc này"
    )


class ScreenSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: list[Name] = Field(
        default_factory=list, max_length=COLUMNS, description="Các cột được hiện, theo thứ tự"
    )
    sort: list[Name] = Field(
        default_factory=list,
        max_length=SORTS,
        description="Các trường để sắp xếp. Dấu trừ ở đầu là xếp từ lớn tới nhỏ",
    )
    filters: list[SavedFilter] = Field(default_factory=list, max_length=SAVED_FILTERS)


@router.get(
    "/screens",
    summary="Cột và bộ lọc mà người gọi đã lưu",
    description="Mỗi khóa là một màn hình của ứng dụng đang gọi",
    responses=UNAUTHORIZED | FORBIDDEN | UNAVAILABLE,
)
async def list_screens(request: Request, user: User) -> dict[str, Any]:
    async with request.app.state.database.session(user) as connection:
        with told():
            return json.loads(await connection.fetchval(MINE))


@router.put(
    "/screens/{place}",
    status_code=204,
    summary="Lưu cột và bộ lọc của người gọi cho một màn hình",
    description="Nội dung trống thì màn hình trở lại như ứng dụng đã đặt",
    responses=UNAUTHORIZED | FORBIDDEN | UNAVAILABLE,
)
async def keep_screen(
    place: ScreenName, settings: ScreenSettings, request: Request, user: User
) -> None:
    kept = settings.model_dump_json(exclude_defaults=True)
    async with request.app.state.database.session(user) as connection:
        with told():
            await connection.execute(KEEP, place, kept)
