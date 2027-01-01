# SPDX-License-Identifier: Apache-2.0
import logging
import secrets
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from saigonos_core.api import UNAUTHORIZED, UNAVAILABLE, Message, User
from saigonos_core.telegram import TelegramError
from saigonos_core.telegram_receiver import EXPIRE, NAME_LENGTH, code_hash

LIFETIME = 600
MAX_CODES = 5
CODE_BYTES = 24
ACCOUNT_CLAIMS = ("preferred_username", "email", "sub")
LOCK = (
    "SELECT pg_advisory_xact_lock("
    "'core.telegram_codes'::regclass::oid::integer, hashtext(core.uid()))"
)
ACTIVE = """
SELECT count(*) AS codes,
    ceil(extract(epoch FROM min(expires_at) - now()))::integer AS wait
FROM core.telegram_codes
WHERE sub = core.uid()
"""
CREATE = """
INSERT INTO core.telegram_codes (code_hash, sub, account, expires_at)
VALUES ($1, core.uid(), $2, now() + make_interval(secs => $3::float8))
RETURNING expires_at
"""
FIND = "SELECT telegram_name, linked_at FROM core.telegram_links WHERE sub = core.uid()"
FORGET = "DELETE FROM core.telegram_codes WHERE sub = core.uid()"
UNLINK = "DELETE FROM core.telegram_links WHERE sub = core.uid() RETURNING sub"
NO_BOT = "Hệ thống chưa cấu hình bot Telegram"
NOT_RECEIVING = (
    "Service core không đọc tin của bot Telegram nên chưa kết nối được. "
    "Quản trị viên cần bật việc đọc tin của bot trên console"
)
NO_NAME = "Không lấy được tên của bot từ Telegram"
NOT_LINKED = "Tài khoản chưa kết nối Telegram"
TOO_MANY = (
    "Mỗi tài khoản chỉ có tối đa {limit} đường dẫn kết nối chưa dùng. Hãy thử lại sau {wait} giây"
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/telegram")


class TelegramLink(BaseModel):
    available: bool = Field(
        description="Lõi có bot Telegram và đang đọc tin của bot nên tạo được đường dẫn kết nối"
    )
    linked: bool = Field(description="Tài khoản của người gọi đã kết nối với chat riêng của bot")
    telegram_name: str | None = Field(
        description="Tên Telegram của chat đã kết nối. Giá trị null nghĩa là chưa kết nối"
    )
    linked_at: datetime | None = Field(description="Thời điểm kết nối")


class LinkUrl(BaseModel):
    url: str = Field(
        description="Đường dẫn mở chat riêng với bot. Người dùng bấm Start để kết nối",
        examples=["https://t.me/saigonos_bot?start=pX3k9Q_2mVb7Lr8sT0aZc4Hn6Wd1Yf5E"],
    )
    expires_at: datetime = Field(description="Thời điểm đường dẫn hết hạn")


def account_of(claims: dict[str, Any]) -> str:
    for name in ACCOUNT_CLAIMS:
        value = claims.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()[:NAME_LENGTH]
    return str(claims["sub"])[:NAME_LENGTH]


@router.get(
    "/link",
    summary="Trạng thái kết nối Telegram của người gọi",
    description=(
        "Cho biết tài khoản của người gọi đã kết nối với chat riêng của bot Telegram hay chưa. "
        "Mã chat Telegram không được trả về"
    ),
    responses=UNAUTHORIZED | UNAVAILABLE,
)
async def link_status(request: Request, user: User) -> TelegramLink:
    state = request.app.state
    channels = state.channels
    available = channels.telegram is not None and channels.receiver is not None
    async with state.database.service_session(user) as connection:
        row = await connection.fetchrow(FIND)
    if row is None:
        return TelegramLink(available=available, linked=False, telegram_name=None, linked_at=None)
    return TelegramLink(available=available, linked=True, **row)


@router.post(
    "/link",
    summary="Tạo đường dẫn kết nối Telegram",
    description=(
        f"Người dùng mở đường dẫn trả về rồi bấm Start trong chat riêng với bot. Service core "
        f"kết nối chat đó với tài khoản của người gọi. Đường dẫn chỉ dùng được một lần và hết "
        f"hạn sau {LIFETIME // 60} phút. Mỗi tài khoản có tối đa {MAX_CODES} đường dẫn chưa dùng"
    ),
    responses=UNAUTHORIZED
    | {
        429: {"model": Message, "description": "Tài khoản đã có đủ số đường dẫn chưa dùng"},
        502: {"model": Message, "description": NO_NAME},
        503: {
            "model": Message,
            "description": (
                "Lõi chưa có bot Telegram, service core không đọc tin của bot "
                "hoặc service chưa sẵn sàng"
            ),
        },
    },
)
async def create_link(request: Request, user: User) -> LinkUrl:
    state = request.app.state
    if state.channels.telegram is None:
        raise HTTPException(503, NO_BOT)
    if state.channels.receiver is None:
        raise HTTPException(503, NOT_RECEIVING)
    try:
        bot = await run_in_threadpool(state.channels.telegram.bot_name)
    except TelegramError as error:
        logger.warning("%s: %s", NO_NAME, error)
        raise HTTPException(502, f"{NO_NAME}: {error}") from None
    code = secrets.token_urlsafe(CODE_BYTES)
    async with state.database.service_session(user) as connection:
        await connection.execute(LOCK)
        await connection.execute(EXPIRE)
        active = await connection.fetchrow(ACTIVE)
        if active["codes"] >= MAX_CODES:
            wait = str(max(active["wait"] or 1, 1))
            raise HTTPException(
                429, TOO_MANY.format(limit=MAX_CODES, wait=wait), {"Retry-After": wait}
            )
        expires_at = await connection.fetchval(
            CREATE, code_hash(code), account_of(user.claims), LIFETIME
        )
    return LinkUrl(url=f"https://t.me/{bot}?start={code}", expires_at=expires_at)


@router.delete(
    "/link",
    status_code=204,
    summary="Hủy kết nối Telegram của người gọi",
    description=(
        "Bot không gửi tin riêng cho người gọi nữa. Các đường dẫn kết nối chưa dùng của người "
        "gọi cũng hết hiệu lực"
    ),
    responses=UNAUTHORIZED | {404: {"model": Message, "description": NOT_LINKED}} | UNAVAILABLE,
)
async def unlink(request: Request, user: User) -> None:
    async with request.app.state.database.service_session(user) as connection:
        await connection.execute(FORGET)
        removed = await connection.fetchval(UNLINK)
    if removed is None:
        raise HTTPException(404, NOT_LINKED)
