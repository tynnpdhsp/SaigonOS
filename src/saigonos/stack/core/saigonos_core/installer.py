# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import logging
import os
import shutil
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import gettempdir
from time import monotonic
from typing import Any, NamedTuple
from uuid import UUID

import asyncpg

from saigonos_core import apps
from saigonos_core.app_database import ApplyError, app_state, connect
from saigonos_core.app_folders import keep_new, locked, put_in_place, remove_copy, restore_old
from saigonos_core.app_keycloak import AdminApi
from saigonos_core.callers import administers
from saigonos_core.manifest import check_app
from saigonos_core.packages import PackageError, unpack
from saigonos_core.people import refresh
from saigonos_core.plans import Plan, plan_of
from saigonos_core.tokens import InvalidTokenError, KeysUnavailableError, TokenVerifier

CHANNEL = "app_jobs"
PEOPLE = "people"
PEOPLE_EVERY = 60
BEAT = 30
FLUSH = 0.5
RETRY = 5
LONGEST_WAIT = timedelta(minutes=10)
BACKUPS = Path("/backups")
BACKUPS_SHOWN = 20
WORK = ".packages"
ALIVE = Path(gettempdir()) / "installer"

BREAK = """
UPDATE core.app_jobs SET status = 'failed', finished_at = now(), lines = lines || $1::text
WHERE status = 'running'
"""
TAKE = """
WITH taken AS (
    UPDATE core.app_jobs SET status = 'running', started_at = now()
    WHERE id = (SELECT id FROM core.app_jobs WHERE status = 'waiting' ORDER BY id LIMIT 1)
    RETURNING *
)
SELECT taken.id, taken.action, taken.app, taken.package_id, taken.requested_by,
    taken.requested_name, taken.created_at, tokens.token
FROM taken LEFT JOIN core.app_job_tokens AS tokens ON tokens.job_id = taken.id
"""
FORGET = "DELETE FROM core.app_job_tokens WHERE job_id = $1"
WRITE = "UPDATE core.app_jobs SET lines = lines || $2::text[] WHERE id = $1"
FINISH = """
UPDATE core.app_jobs
SET status = $2, app = coalesce($3, app), plan = $4::jsonb, finished_at = now()
WHERE id = $1
"""
SIGN = """
UPDATE core.app_versions SET installed_name = $2
WHERE app = $1 AND installed_at >= $3 AND installed_name IS NULL
"""
SIZE = "SELECT size FROM core.app_packages WHERE id = $1"
PARTS = "SELECT part FROM core.app_package_parts WHERE package_id = $1 ORDER BY part"
PART = "SELECT content FROM core.app_package_parts WHERE package_id = $1 AND part = $2"
DROP = "DELETE FROM core.app_packages WHERE id = $1"
CLEAN = "DELETE FROM core.app_packages WHERE created_at < now() - interval '1 day'"
SEEN = """
UPDATE core.installer_state
SET seen_at = now(), disk_free = $1, disk_total = $2, backups = $3::jsonb
"""

PEOPLE_SEEN = """
UPDATE core.installer_state
SET people_at = CASE WHEN $1::text IS NULL THEN now() ELSE people_at END, people_error = $1
"""

STOPPED = "Service installer đã dừng giữa chừng. Hãy kiểm tra trang Ứng dụng rồi thử lại."
WAITING = "Đang chờ một lệnh saigonos khác làm việc với ứng dụng chạy xong."
TOO_LATE = "Yêu cầu đã chờ quá 10 phút nên bị hủy. Hãy gửi lại yêu cầu."
REFUSED = (
    "Không xác nhận được yêu cầu này do quản trị viên đã đăng nhập bằng OTP gửi. "
    "Hãy đăng nhập lại rồi thử lại."
)
NO_KEYS = "Không lấy được khóa ký của Keycloak để kiểm tra yêu cầu. Hãy thử lại sau ít giây."
NO_PACKAGE = "Gói ứng dụng không còn hoặc chưa được tải lên đủ. Hãy tải gói lên lại."
UNEXPECTED = "Service installer gặp lỗi ngoài dự kiến. Hãy xem log của service installer."

Say = Callable[[str], None]
logger = logging.getLogger(__name__)


class RefusedError(Exception):
    pass


class Job(NamedTuple):
    id: int
    action: str
    app: str | None
    package_id: UUID | None
    requested_by: str
    requested_name: str | None
    created_at: datetime
    token: str | None


class Result(NamedTuple):
    ok: bool
    app: str | None = None
    plan: Plan | None = None


def bundles(folder: Path) -> list[dict[str, Any]]:
    found = []
    with suppress(OSError):
        for path in folder.glob("saigonos-*.tar.gz"):
            info = path.stat()
            created = datetime.fromtimestamp(info.st_mtime, UTC).isoformat(timespec="seconds")
            found.append({"name": path.name, "size": info.st_size, "created_at": created})
    return sorted(found, key=lambda item: item["created_at"], reverse=True)[:BACKUPS_SHOWN]


def check_requester(verifier: TokenVerifier, job: Job) -> None:
    if datetime.now(UTC) - job.created_at > LONGEST_WAIT:
        raise RefusedError(TOO_LATE)
    try:
        claims = verifier.verify(job.token or "", job.created_at)
    except InvalidTokenError:
        raise RefusedError(REFUSED) from None
    except KeysUnavailableError:
        raise RefusedError(NO_KEYS) from None
    if claims["sub"] != job.requested_by or not administers(claims):
        raise RefusedError(REFUSED)


class Installer:
    def __init__(
        self,
        verifier: TokenVerifier,
        folder: Path = apps.APPS,
        backups: Path = BACKUPS,
        alive: Path = ALIVE,
        beat: float = BEAT,
        keycloak: AdminApi | None = None,
    ) -> None:
        self.verifier = verifier
        self.keycloak = keycloak
        self.people_due = 0.0
        self.folder = folder
        self.backups = backups
        self.alive = alive
        self.beat = beat

    async def run(self) -> None:
        while True:
            try:
                connection = await connect()
                try:
                    await self.serve(connection)
                finally:
                    await connection.close()
            except (ApplyError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as error:
                logger.warning("Service sẽ kết nối lại PostgreSQL sau %s giây: %s", RETRY, error)
                await asyncio.sleep(RETRY)

    async def serve(self, connection: asyncpg.Connection) -> None:
        wake = asyncio.Event()
        await connection.add_listener(CHANNEL, lambda *_: wake.set())

        def people_changed(*_: object) -> None:
            self.people_due = 0.0
            wake.set()

        await connection.add_listener(PEOPLE, people_changed)
        shutil.rmtree(self.folder / WORK, ignore_errors=True)
        await connection.execute(BREAK, STOPPED)
        while True:
            wake.clear()
            await self.report(connection)
            while (row := await connection.fetchrow(TAKE)) is not None:
                await self.work(connection, Job(**row))
            await self.follow_people(connection)
            with suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), self.beat)

    async def follow_people(self, connection: asyncpg.Connection) -> None:
        if self.keycloak is None or monotonic() < self.people_due:
            return
        self.people_due = monotonic() + PEOPLE_EVERY
        problem = None
        try:
            await refresh(connection, self.keycloak)
        except ApplyError as error:
            problem = str(error)
            logger.warning("Chưa đồng bộ được người dùng từ Keycloak: %s", error)
        await connection.execute(PEOPLE_SEEN, problem)

    async def report(self, connection: asyncpg.Connection) -> None:
        disk = shutil.disk_usage(self.folder)
        await connection.execute(CLEAN)
        await connection.execute(SEEN, disk.free, disk.total, json.dumps(bundles(self.backups)))
        self.alive.touch()

    async def work(self, connection: asyncpg.Connection, job: Job) -> None:
        logger.info("Bắt đầu yêu cầu %s: %s %s", job.id, job.action, job.app or "")
        await connection.execute(FORGET, job.id)
        lines: list[str] = []
        work = self.folder / WORK / str(job.id)
        try:
            result = await self.outcome(connection, job, work, lines)
        finally:
            await asyncio.to_thread(shutil.rmtree, work, ignore_errors=True)
        await self.write(connection, job, lines)
        plan = None if result.plan is None else result.plan.model_dump_json()
        status = "done" if result.ok else "failed"
        await connection.execute(FINISH, job.id, status, result.app, plan)
        if job.action == "install" and result.ok:
            await connection.execute(SIGN, result.app, job.requested_name, job.created_at)
            await connection.execute(DROP, job.package_id)
        logger.info("Xong yêu cầu %s: %s", job.id, status)

    async def outcome(
        self, connection: asyncpg.Connection, job: Job, work: Path, lines: list[str]
    ) -> Result:
        try:
            await asyncio.to_thread(check_requester, self.verifier, job)
            work.mkdir(parents=True)
            if job.package_id is not None:
                await self.fetch(connection, job.package_id, work / "package")
            task = asyncio.create_task(asyncio.to_thread(self.perform, job, work, lines.append))
            while not task.done():
                await asyncio.wait({task}, timeout=FLUSH)
                await self.write(connection, job, lines)
                self.alive.touch()
            return task.result()
        except (RefusedError, PackageError, ApplyError) as error:
            lines.append(str(error))
        except (asyncpg.PostgresError, asyncpg.InterfaceError):
            raise
        except Exception:
            logger.exception("Yêu cầu %s bị lỗi", job.id)
            lines.append(UNEXPECTED)
        return Result(False)

    async def write(self, connection: asyncpg.Connection, job: Job, lines: list[str]) -> None:
        count = len(lines)
        if count:
            await connection.execute(WRITE, job.id, lines[:count])
            del lines[:count]

    async def fetch(self, connection: asyncpg.Connection, package_id: UUID, target: Path) -> None:
        size = await connection.fetchval(SIZE, package_id)
        with target.open("wb") as output:
            for row in await connection.fetch(PARTS, package_id):
                output.write(await connection.fetchval(PART, package_id, row["part"]))
            if output.tell() != size:
                raise PackageError(NO_PACKAGE)

    def perform(self, job: Job, work: Path, say: Say) -> Result:
        if job.action == "remove":
            return self.remove(job.app or "", say)
        folder = unpack(work / "package", work / "app")
        return self.check(folder) if job.action == "check" else self.install(folder, say)

    def check(self, folder: Path) -> Result:
        manifest, problems, warnings = check_app(folder)
        if manifest is None:
            plan = Plan(problems=[str(item) for item in problems])
            plan.warnings = [str(item) for item in warnings]
            return Result(True, None, plan)
        plan = plan_of(manifest, folder, asyncio.run(app_state(manifest)))
        plan.warnings = [*(str(item) for item in warnings), *plan.warnings]
        try:
            apps.check_services(apps.admin_settings(), manifest)
        except ApplyError as error:
            plan.problems.append(str(error))
        return Result(True, manifest.name, plan)

    def install(self, folder: Path, say: Say) -> Result:
        manifest, problems, _ = check_app(folder)
        if manifest is None:
            apps.report(problems, say)
            return Result(False)
        name = manifest.name
        with locked(self.folder, lambda: say(WAITING)):
            put_in_place(folder, self.folder, manifest)
            try:
                done = apps.install(name, None, say)
            except BaseException:
                restore_old(self.folder, name)
                raise
            if not done:
                restore_old(self.folder, name)
                return Result(False, name)
            keep_new(self.folder, name)
        return Result(True, name)

    def remove(self, name: str, say: Say) -> Result:
        with locked(self.folder, lambda: say(WAITING)):
            if apps.remove(name, purge=False, yes=True, say=say) != 0:
                return Result(False, name)
            remove_copy(self.folder, name)
        return Result(True, name)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    os.umask(0o022)
    verifier = TokenVerifier(os.environ["JWT_ISSUER"], os.environ["JWKS_URL"])
    asyncio.run(Installer(verifier, keycloak=apps.admin_settings().keycloak).run())


if __name__ == "__main__":
    main()
