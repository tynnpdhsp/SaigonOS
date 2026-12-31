# SPDX-License-Identifier: Apache-2.0
import asyncio
import logging
from datetime import timedelta
from uuid import UUID

from starlette.concurrency import run_in_threadpool

from saigonos_core.database import Database
from saigonos_core.storage import CLEAN, QUARANTINE, Storage, StorageError

INTERVAL = 30
# Sao lưu chép cơ sở dữ liệu trước rồi mới chép file, nên nội dung phải còn tới khi chép xong
DELAY = timedelta(hours=1)
BATCH = 100
DUE = """
SELECT file_id FROM core.file_deletions WHERE deleted_at <= now() - $1::interval
ORDER BY deleted_at, file_id
LIMIT $2
"""
DONE = "DELETE FROM core.file_deletions WHERE file_id = $1"
FORGET = "SELECT core.drop_deleted_rows(), core.drop_unsent()"

logger = logging.getLogger(__name__)


class Deletions:
    def __init__(self, database: Database, storage: Storage, interval: float = INTERVAL) -> None:
        self.database = database
        self.storage = storage
        self.interval = interval

    async def run(self) -> None:
        while True:
            await asyncio.sleep(self.interval)
            try:
                await self.forget_old_rows()
                await self.delete_due()
            except StorageError as error:
                logger.warning(
                    "Chưa xóa được nội dung của file: %s. Service sẽ thử lại sau %s giây",
                    error,
                    self.interval,
                )
            except Exception:
                logger.exception(
                    "Việc xóa nội dung của file bị lỗi. Service sẽ thử lại sau %s giây",
                    self.interval,
                )

    # Dòng đã xóa quá 30 ngày cùng file của dòng, và file tải lên biểu mẫu công khai mà không gửi
    async def forget_old_rows(self) -> None:
        async with self.database.transaction() as connection:
            await connection.execute(FORGET)

    async def delete_due(self) -> None:
        while due := await self.due():
            for file_id in due:
                for bucket in (QUARANTINE, CLEAN):
                    await run_in_threadpool(self.storage.delete, bucket, str(file_id))
                async with self.database.transaction() as connection:
                    await connection.execute(DONE, file_id)

    async def due(self) -> list[UUID]:
        async with self.database.transaction() as connection:
            return [row["file_id"] for row in await connection.fetch(DUE, DELAY, BATCH)]
