# SPDX-License-Identifier: Apache-2.0
import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from saigonos_core.deletions import BATCH, DELAY, DONE, DUE, FORGET, INTERVAL, Deletions
from saigonos_core.storage import CLEAN, QUARANTINE, StorageError

CONTENT = b"noi dung"


class FakeConnection:
    def __init__(self, database):
        self.database = database

    async def fetch(self, query, delay, limit):
        assert query == DUE
        oldest = datetime.now(UTC) - delay
        due = sorted((at, key) for key, at in self.database.waiting.items() if at <= oldest)
        return [{"file_id": key} for _, key in due[:limit]]

    async def execute(self, query, file_id=None):
        if query == FORGET:
            self.database.rounds += 1
            return
        assert query == DONE
        del self.database.waiting[file_id]


class FakeDatabase:
    def __init__(self):
        self.waiting = {}
        self.rounds = 0
        self.failure = None

    @asynccontextmanager
    async def transaction(self):
        if self.failure:
            raise self.failure
        yield FakeConnection(self)


class FakeStorage:
    def __init__(self):
        self.objects = {}
        self.failure = None

    def delete(self, bucket, key):
        if self.failure:
            raise self.failure
        self.objects.pop((bucket, key), None)


@pytest.fixture
def database():
    return FakeDatabase()


@pytest.fixture
def storage():
    return FakeStorage()


@pytest.fixture
def worker(database, storage):
    return Deletions(database, storage, interval=0.01)


def deleted(database, storage, age, bucket=CLEAN):
    file_id = uuid4()
    database.waiting[file_id] = datetime.now(UTC) - age
    storage.objects[bucket, str(file_id)] = CONTENT
    return file_id


async def run_until(worker, condition):
    task = asyncio.create_task(worker.run())
    try:
        async with asyncio.timeout(5):
            while not condition():
                await asyncio.sleep(0.01)
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def test_content_is_deleted_from_both_buckets_only_after_an_hour(worker, database, storage):
    clean = deleted(database, storage, DELAY + timedelta(seconds=1))
    infected = deleted(database, storage, timedelta(hours=5), bucket=QUARANTINE)
    recent = deleted(database, storage, DELAY - timedelta(minutes=1))

    asyncio.run(worker.delete_due())

    assert timedelta(hours=1) == DELAY
    assert list(database.waiting) == [recent]
    assert storage.objects == {(CLEAN, str(recent)): CONTENT}
    assert {clean, infected}.isdisjoint(database.waiting)


def test_every_waiting_file_is_deleted_in_one_round(worker, database, storage):
    for _ in range(BATCH * 2 + 1):
        deleted(database, storage, timedelta(hours=2))

    asyncio.run(worker.delete_due())

    assert (database.waiting, storage.objects) == ({}, {})


def test_file_without_content_leaves_the_queue(worker, database, storage):
    file_id = deleted(database, storage, timedelta(hours=2))
    storage.objects.clear()

    asyncio.run(worker.delete_due())

    assert file_id not in database.waiting


def test_file_stays_in_the_queue_while_storage_is_down(worker, database, storage, caplog):
    file_id = deleted(database, storage, timedelta(hours=2))
    storage.failure = StorageError("Không kết nối được kho file: Connection refused")

    asyncio.run(run_until(worker, lambda: "Chưa xóa được nội dung của file" in caplog.text))
    waiting = list(database.waiting)
    storage.failure = None
    asyncio.run(run_until(worker, lambda: not database.waiting))

    assert waiting == [file_id]
    assert storage.objects == {}
    assert "Service sẽ thử lại sau 0.01 giây" in caplog.text


def test_worker_goes_on_after_an_unexpected_error(worker, database, storage, caplog):
    deleted(database, storage, timedelta(hours=2))
    database.failure = OSError("mất kết nối")

    asyncio.run(run_until(worker, lambda: "Việc xóa nội dung của file bị lỗi" in caplog.text))
    database.failure = None
    asyncio.run(run_until(worker, lambda: not database.waiting))

    assert storage.objects == {}


def test_worker_looks_for_files_every_thirty_seconds(database, storage):
    assert Deletions(database, storage).interval == INTERVAL == 30
