# SPDX-License-Identifier: Apache-2.0
import asyncio
import logging
from contextlib import suppress

import asyncpg

from saigonos_core import deliveries, smtp, telegram
from saigonos_core.database import Database
from saigonos_core.deliveries import Deliveries
from saigonos_core.keystore import EMAIL, TELEGRAM, KeyStore
from saigonos_core.openbao import OpenBaoError
from saigonos_core.smtp import SmtpSettingsError
from saigonos_core.telegram import Personal, Telegram, TelegramSettingsError, receive_of
from saigonos_core.telegram_receiver import Receiver

NOTIFY_CHANNEL = "key_changes"
POLL = 60
RETRY = 5
MISSING_GROUP = "Chưa có mã nhóm Telegram"

logger = logging.getLogger(__name__)


class Channels:
    def __init__(
        self, keys: KeyStore, database: Database, site_url: str, api_url: str, poll: float = POLL
    ) -> None:
        self.keys = keys
        self.database = database
        self.api_url = api_url
        self.poll = poll
        self.group = Deliveries(database, site_url, deliveries.TELEGRAM, known=False)
        self.personal = Deliveries(database, site_url, deliveries.TELEGRAM_PERSONAL, known=False)
        self.email = Deliveries(database, site_url, deliveries.EMAIL, known=False)
        self.applied: dict[str, dict[str, str]] = {}
        self.telegram: Telegram | None = None
        self.receiver: Receiver | None = None
        self.reading: asyncio.Task[None] | None = None
        self.listener: asyncpg.Connection | None = None
        self.wake = asyncio.Event()
        self.complained = False

    @property
    def deliveries(self) -> tuple[Deliveries, ...]:
        return self.group, self.personal, self.email

    def notify(self) -> None:
        self.keys.expire()
        self.wake.set()

    async def run(self) -> None:
        try:
            while True:
                self.wake.clear()
                wait = await self.attempt()
                with suppress(TimeoutError):
                    async with asyncio.timeout(wait):
                        await self.wake.wait()
        finally:
            await self.stop_reading()
            if self.listener is not None:
                self.listener.terminate()

    async def attempt(self) -> float:
        try:
            await self.work()
        except OpenBaoError as error:
            if not self.complained:
                logger.warning(
                    "%s. Service sẽ thử lại sau mỗi %s giây để lấy cấu hình Telegram và email",
                    error,
                    RETRY,
                )
            self.complained = True
            return RETRY
        except Exception:
            logger.exception(
                "Áp dụng cấu hình Telegram và email bị lỗi. Service sẽ thử lại sau %s giây",
                self.poll,
            )
            return self.poll
        self.complained = False
        return self.poll

    async def work(self) -> None:
        if self.listener is None or self.listener.is_closed():
            self.listener = await self.database.listen(NOTIFY_CHANNEL, self.notify)
            self.keys.expire()
        for path, apply in ((TELEGRAM, self.apply_telegram), (EMAIL, self.apply_email)):
            stored = await self.keys.read(path)
            data = stored.data if stored else {}
            if self.applied.get(path) != data:
                await apply(data)
                self.applied[path] = data

    async def apply_email(self, data: dict[str, str]) -> None:
        try:
            self.email.configure(smtp.checked(data))
        except SmtpSettingsError as error:
            self.email.configure(None, str(error))

    async def apply_telegram(self, data: dict[str, str]) -> None:
        problem = None
        try:
            bot = telegram.checked(data, self.api_url)
        except TelegramSettingsError as error:
            bot, problem = None, str(error)
        in_group = bot is not None and bot.chat_id is not None
        missing = MISSING_GROUP if bot is not None and not in_group else None
        self.telegram = bot
        self.group.configure(bot if in_group else None, problem, missing)
        self.personal.configure(Personal(bot) if bot is not None else None, problem)
        await self.read_with(bot if bot and receive_of(data.get("receive", "")) else None)

    async def read_with(self, bot: Telegram | None) -> None:
        current = self.receiver.telegram if self.receiver is not None else None
        if bot is not None and current is not None and bot.base == current.base:
            return
        await self.stop_reading()
        if bot is not None:
            self.receiver = Receiver(self.database, bot)
            self.reading = asyncio.create_task(self.receiver.run())

    async def stop_reading(self) -> None:
        reading, self.reading, self.receiver = self.reading, None, None
        if reading is not None:
            reading.cancel()
            with suppress(asyncio.CancelledError):
                await reading
