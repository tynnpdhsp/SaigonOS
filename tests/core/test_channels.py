# SPDX-License-Identifier: Apache-2.0
import asyncio
from contextlib import asynccontextmanager
from typing import ClassVar

import pytest

from saigonos_core import channels as module
from saigonos_core.channels import MISSING_GROUP, NOTIFY_CHANNEL, RETRY, Channels
from saigonos_core.deliveries import EMAIL, TELEGRAM, TELEGRAM_PERSONAL
from saigonos_core.openbao import OpenBaoUnavailableError

SITE = "https://dx.example.com"
API = "http://bot-api:8081"
TOKEN = "123456789:AAH-token"
OTHER = "987654321:BBH-token"
MAIL = {
    "host": "smtp.example.com",
    "username": "thong-bao@example.com",
    "password": "mat-khau",
    "sender": "thong-bao@example.com",
    "name": "Phòng Kỹ thuật",
}


class FakeListener:
    def __init__(self):
        self.closed = False

    def is_closed(self):
        return self.closed

    def terminate(self):
        self.closed = True


class FakeDatabase:
    def __init__(self):
        self.heard = []
        self.callback = None
        self.skipped = []

    async def listen(self, channel, callback):
        self.heard.append(channel)
        self.callback = callback
        return FakeListener()

    @asynccontextmanager
    async def transaction(self):
        yield self

    async def fetch(self, query, *values):
        if "'skipped'" in query:
            self.skipped.append(values)
        return []


class FakeReceiver:
    made: ClassVar[list] = []

    def __init__(self, database, telegram):
        self.telegram = telegram
        self.state = "chưa chạy"
        self.groups = {}
        self.made.append(self)

    async def run(self):
        self.state = "đang chạy"
        try:
            await asyncio.Event().wait()
        finally:
            self.state = "đã dừng"


@pytest.fixture(autouse=True)
def receivers(monkeypatch):
    FakeReceiver.made = []
    monkeypatch.setattr(module, "Receiver", FakeReceiver)
    return FakeReceiver.made


@pytest.fixture
def database():
    return FakeDatabase()


@pytest.fixture
def channels(keys, database):
    return Channels(keys, database, SITE, API)


def senders(channels):
    return [worker.sender for worker in channels.deliveries]


async def settle():
    for _ in range(3):
        await asyncio.sleep(0)


def test_workers_wait_until_settings_are_read(channels, database):
    assert [worker.channel for worker in channels.deliveries] == [
        TELEGRAM,
        TELEGRAM_PERSONAL,
        EMAIL,
    ]
    for worker in channels.deliveries:
        worker.recovered = True
        assert asyncio.run(worker.work()) == worker.poll
    assert database.skipped == []


def test_empty_settings_turn_every_channel_off(channels, receivers, database):
    asyncio.run(channels.work())

    assert senders(channels) == [None] * 3
    assert all(worker.known for worker in channels.deliveries)
    assert [worker.missing for worker in channels.deliveries] == [None] * 3
    assert (channels.telegram, channels.receiver, receivers) == (None, None, [])
    assert database.heard == [NOTIFY_CHANNEL]


def test_settings_of_openbao_configure_bot_and_mail(channels, vault):
    vault.write(module.TELEGRAM, {"bot_token": TOKEN, "chat_id": "-100123", "topic_id": "7"})
    vault.write(module.EMAIL, MAIL)

    async def scenario():
        await channels.work()
        await settle()
        state = channels.receiver.state
        await channels.stop_reading()
        return state

    assert asyncio.run(scenario()) == "đang chạy"
    group, personal, email = senders(channels)
    assert (group.host, group.port, group.chat_id, group.topic_id) == ("bot-api", 8081, -100123, 7)
    assert personal.telegram is group is channels.telegram
    assert (email.host, email.port, email.security) == ("smtp.example.com", 587, "starttls")
    assert (email.password, email.name) == ("mat-khau", "Phòng Kỹ thuật")


def test_token_alone_gives_personal_messages_and_skips_group_messages(channels, vault):
    vault.write(module.TELEGRAM, {"bot_token": TOKEN, "receive": "false"})

    asyncio.run(channels.work())

    group, personal, _ = channels.deliveries
    assert (group.sender, group.problem, group.missing) == (None, None, MISSING_GROUP)
    assert personal.sender.telegram is channels.telegram
    assert personal.missing is None
    assert channels.receiver is None


def test_wrong_settings_turn_one_channel_off(channels, vault, caplog):
    vault.write(module.TELEGRAM, {"bot_token": TOKEN, "topic_id": "7"})
    vault.write(module.EMAIL, MAIL)

    asyncio.run(channels.work())

    group, personal, email = channels.deliveries
    assert (group.sender, personal.sender, channels.telegram) == (None, None, None)
    assert group.problem == personal.problem == "thiếu mã nhóm"
    assert email.sender is not None
    assert (
        "Cấu hình Telegram chưa đúng: thiếu mã nhóm. Tin Telegram sẽ không được gửi" in caplog.text
    )
    vault.write(module.EMAIL, {"host": "smtp.example.com"})
    channels.keys.expire()

    asyncio.run(channels.work())

    assert (email.sender, email.problem) == (None, "thiếu địa chỉ người gửi")


def test_change_applies_at_once_and_bot_is_restarted_only_for_new_token(channels, vault, receivers):
    async def scenario():
        running = asyncio.create_task(channels.run())
        vault.write(module.TELEGRAM, {"bot_token": TOKEN})
        while not receivers:
            await asyncio.sleep(0.001)
        await settle()
        vault.write(module.TELEGRAM, {"bot_token": TOKEN, "chat_id": "-100123"})
        channels.database.callback()
        while channels.group.sender is None:
            await asyncio.sleep(0.001)
        kept = (len(receivers), receivers[0].state)
        vault.write(module.TELEGRAM, {"bot_token": OTHER, "chat_id": "-100123"})
        channels.database.callback()
        while len(receivers) < 2:
            await asyncio.sleep(0.001)
        await settle()
        moved = [receiver.state for receiver in receivers]
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        return kept, moved

    kept, moved = asyncio.run(scenario())

    assert kept == (1, "đang chạy")
    assert moved == ["đã dừng", "đang chạy"]
    assert receivers[1].state == "đã dừng"
    assert channels.telegram.base == f"/bot{OTHER}"


def test_openbao_that_is_not_ready_is_asked_again_soon(channels, vault, caplog):
    vault.problem = OpenBaoUnavailableError("Không gọi được OpenBao")

    assert asyncio.run(channels.attempt()) == RETRY
    assert asyncio.run(channels.attempt()) == RETRY
    assert caplog.text.count("Không gọi được OpenBao") == 1
    assert not any(worker.known for worker in channels.deliveries)
    vault.problem = None

    assert asyncio.run(channels.attempt()) == channels.poll
    assert all(worker.known for worker in channels.deliveries)


def test_unexpected_error_is_logged_and_tried_again(channels, database, monkeypatch, caplog):
    async def refuse(*_):
        raise OSError("mất kết nối")

    monkeypatch.setattr(database, "listen", refuse)

    assert asyncio.run(channels.attempt()) == channels.poll
    assert "Áp dụng cấu hình Telegram và email bị lỗi" in caplog.text


def test_settings_are_read_again_after_connection_to_database_is_lost(channels, vault, database):
    asyncio.run(channels.work())
    vault.write(module.EMAIL, MAIL)
    channels.listener.terminate()

    asyncio.run(channels.work())

    assert channels.email.sender.host == "smtp.example.com"
    assert database.heard == [NOTIFY_CHANNEL] * 2
