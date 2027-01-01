# SPDX-License-Identifier: Apache-2.0
import asyncio
import hashlib
import json
import logging
import re
from contextlib import suppress
from typing import Any

import asyncpg
from starlette.concurrency import run_in_threadpool

from saigonos_core.database import SEAL_CLAIMS, SET_CLAIMS, Database
from saigonos_core.outcome import FAILED, SENT, WAIT
from saigonos_core.telegram import (
    BLOCKED,
    CONFLICT,
    LONG_POLL,
    RECEIVED,
    Telegram,
    Updates,
    number,
)

STORED = "SELECT next_offset FROM core.telegram_receiver"
RECORD = """
UPDATE core.telegram_receiver
SET next_offset = $1, status = $2, error = $3, checked_at = now()
"""
ADVANCE = "UPDATE core.telegram_receiver SET next_offset = $1"
EXPIRE = "DELETE FROM core.telegram_codes WHERE expires_at <= now()"
CLAIM = """
DELETE FROM core.telegram_codes WHERE code_hash = $1 AND expires_at > now()
RETURNING sub, account
"""
CLEAR = "DELETE FROM core.telegram_codes WHERE sub = $1"
OWNER = "SELECT sub FROM core.telegram_links WHERE chat_id = $1 FOR UPDATE"
MOVE = "DELETE FROM core.telegram_links WHERE chat_id = $1 AND sub <> $2"
LINK = """
INSERT INTO core.telegram_links (sub, chat_id, telegram_name) VALUES ($1, $2, $3)
ON CONFLICT (sub) DO UPDATE
SET chat_id = excluded.chat_id, telegram_name = excluded.telegram_name, linked_at = now()
"""
UNLINK = "DELETE FROM core.telegram_links WHERE chat_id = $1"
CODE = re.compile(r"[A-Za-z0-9_-]{1,64}")
NAME_LENGTH = 300
RETRY_DELAYS = (5, 30, 120, 600)
CONFLICT_WAIT = 60
FAILED_WAIT = 600
SKIPPED = (asyncpg.IntegrityConstraintViolationError, asyncpg.DataError)
LINKED_REPLY = (
    "Đã kết nối với tài khoản {account}. Bot sẽ gửi tin riêng cho bạn trong chat này. "
    "Gửi /stop để hủy kết nối."
)
WRONG_CODE_REPLY = (
    "Đường dẫn kết nối không đúng hoặc đã hết hạn. Hãy tạo đường dẫn mới trong ứng dụng."
)
HOW_TO_LINK_REPLY = (
    "Để nhận tin riêng, hãy tạo đường dẫn kết nối Telegram trong ứng dụng rồi mở đường dẫn đó."
)
ALREADY_LINKED_REPLY = "Chat này đã được kết nối. Gửi /stop để hủy kết nối."
UNLINKED_REPLY = "Đã hủy kết nối. Bot không gửi tin riêng cho bạn nữa."
NOT_LINKED_REPLY = "Chat này chưa kết nối với tài khoản nào."

logger = logging.getLogger(__name__)


def code_hash(code: str) -> bytes:
    return hashlib.sha256(code.encode()).digest()


def mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def text_of(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def name_of(chat: dict[str, Any], chat_id: int) -> str:
    parts = (text_of(chat.get("first_name")), text_of(chat.get("last_name")))
    name = " ".join(part for part in parts if part)
    username = text_of(chat.get("username"))
    if username:
        name = f"{name} (@{username})" if name else f"@{username}"
    return name[:NAME_LENGTH] or str(chat_id)


def command_of(text: str) -> tuple[str, str]:
    words = text.split(maxsplit=1)
    if not words:
        return "", ""
    argument = words[1].strip() if len(words) > 1 else ""
    return words[0].split("@", 1)[0].lower(), argument


async def act_as(connection: asyncpg.Connection, sub: str) -> None:
    await connection.execute(SET_CLAIMS, json.dumps({"sub": sub}))
    await connection.execute(SEAL_CLAIMS)


async def unlink(connection: asyncpg.Connection, chat_id: int) -> bool:
    sub = await connection.fetchval(OWNER, chat_id)
    if sub is None:
        return False
    await act_as(connection, sub)
    await connection.execute(UNLINK, chat_id)
    return True


class Receiver:
    def __init__(self, database: Database, telegram: Telegram) -> None:
        self.database = database
        self.telegram = telegram
        self.offset: int | None = None
        self.started = False
        self.failures = 0
        self.problem: tuple[str, str] | None = None
        self.groups: dict[tuple[int, int | None], str] = {}

    async def run(self) -> None:
        while True:
            try:
                wait = await self.work()
            except Exception:
                self.offset = None
                wait = self.backoff()
                logger.exception(
                    "Đọc tin của bot Telegram bị lỗi. Service sẽ thử lại sau %s giây", wait
                )
            if wait:
                await asyncio.sleep(wait)

    def backoff(self) -> int:
        self.failures += 1
        return RETRY_DELAYS[min(self.failures, len(RETRY_DELAYS)) - 1]

    async def work(self) -> int:
        if self.offset is None:
            async with self.database.transaction() as connection:
                self.offset = await connection.fetchval(STORED) or 0
        updates = await self.poll(self.offset, LONG_POLL if self.started else 0)
        self.started = True
        if updates.result != RECEIVED:
            return await self.trouble(updates)
        if not updates.items:
            # update_id mới có thể nhỏ hơn offset cũ sau một tuần không có tin
            self.offset = 0
        for update in updates.items:
            await self.handle(update)
        await self.record("ok", None)
        self.failures = 0
        if self.problem is not None:
            self.problem = None
            logger.warning("Service core đã đọc được tin của bot Telegram trở lại")
        return 0

    async def poll(self, offset: int, wait: int) -> Updates:
        polling = asyncio.ensure_future(run_in_threadpool(self.telegram.updates, offset, wait))
        try:
            return await asyncio.shield(polling)
        except asyncio.CancelledError:
            self.telegram.abort()
            with suppress(Exception):
                await polling
            raise

    async def trouble(self, updates: Updates) -> int:
        if updates.result == CONFLICT:
            status, wait = "conflict", CONFLICT_WAIT
        elif updates.result == WAIT:
            status, wait = "error", updates.wait
        elif updates.result == FAILED:
            status, wait = "error", FAILED_WAIT
        else:
            status, wait = "error", self.backoff()
        await self.record(status, updates.detail)
        problem = (updates.result, updates.detail)
        if problem != self.problem:
            self.problem = problem
            self.report(updates, wait)
        return wait

    def report(self, updates: Updates, wait: int) -> None:
        level = logging.ERROR if updates.result == FAILED else logging.WARNING
        cause = ""
        if updates.result == CONFLICT:
            cause = " Có nơi khác đang đọc tin của bot này hoặc bot đang có webhook."
        logger.log(
            level,
            "%s.%s Service core sẽ thử lại việc đọc tin của bot sau %s giây",
            updates.detail,
            cause,
            wait,
        )

    async def record(self, status: str, error: str | None) -> None:
        async with self.database.transaction() as connection:
            await connection.execute(RECORD, self.offset, status, error)

    async def handle(self, update: dict[str, Any]) -> None:
        update_id = number(update.get("update_id"))
        if update_id is None:
            return
        following = update_id + 1
        try:
            async with self.database.transaction() as connection:
                answer = await self.apply(connection, update)
                await connection.execute(ADVANCE, following)
        except SKIPPED as error:
            logger.warning(
                "Không xử lý được tin %s của bot Telegram nên bỏ qua tin này: %s", update_id, error
            )
            answer = None
            async with self.database.transaction() as connection:
                await connection.execute(ADVANCE, following)
        self.offset = following
        if answer is not None:
            await self.answer(*answer)

    async def apply(
        self, connection: asyncpg.Connection, update: dict[str, Any]
    ) -> tuple[int, str] | None:
        message = mapping(update.get("message"))
        member = mapping(update.get("my_chat_member"))
        chat = mapping((message or member).get("chat"))
        chat_id = number(chat.get("id"))
        if chat_id is None:
            return None
        if chat.get("type") != "private":
            self.notice(chat, chat_id, message)
            return None
        if member:
            if mapping(member.get("new_chat_member")).get("status") == "kicked":
                await unlink(connection, chat_id)
            return None
        command, argument = command_of(text_of(message.get("text")))
        if command == "/start":
            return chat_id, await self.start(connection, chat, chat_id, argument)
        if command == "/stop":
            unlinked = await unlink(connection, chat_id)
            return chat_id, UNLINKED_REPLY if unlinked else NOT_LINKED_REPLY
        return None

    async def start(
        self, connection: asyncpg.Connection, chat: dict[str, Any], chat_id: int, code: str
    ) -> str:
        if not code:
            owner = await connection.fetchval(OWNER, chat_id)
            return HOW_TO_LINK_REPLY if owner is None else ALREADY_LINKED_REPLY
        if not CODE.fullmatch(code):
            return WRONG_CODE_REPLY
        await connection.execute(EXPIRE)
        claimed = await connection.fetchrow(CLAIM, code_hash(code))
        if claimed is None:
            return WRONG_CODE_REPLY
        sub = claimed["sub"]
        await connection.execute(CLEAR, sub)
        await act_as(connection, sub)
        await connection.execute(MOVE, chat_id, sub)
        await connection.execute(LINK, sub, chat_id, name_of(chat, chat_id))
        return LINKED_REPLY.format(account=claimed["account"])

    async def answer(self, chat_id: int, text: str) -> None:
        outcome = await run_in_threadpool(self.telegram.send_to, chat_id, {"text": text})
        if outcome.result == BLOCKED:
            async with self.database.transaction() as connection:
                await unlink(connection, chat_id)
        elif outcome.result != SENT:
            logger.warning(
                "Không trả lời được tin trong chat %s của bot Telegram: %s", chat_id, outcome.detail
            )

    def notice(self, chat: dict[str, Any], chat_id: int, message: dict[str, Any]) -> None:
        topic = None
        if message.get("is_topic_message") is True:
            topic = number(message.get("message_thread_id"))
        title = text_of(chat.get("title"))
        known = (chat_id, topic) in self.groups
        self.groups[chat_id, topic] = title
        if known:
            return
        if topic is None:
            logger.warning('Bot Telegram nhận tin từ nhóm "%s". Mã nhóm là %s', title, chat_id)
            return
        logger.warning(
            'Bot Telegram nhận tin từ nhóm "%s". Mã nhóm là %s, mã chủ đề là %s',
            title,
            chat_id,
            topic,
        )
