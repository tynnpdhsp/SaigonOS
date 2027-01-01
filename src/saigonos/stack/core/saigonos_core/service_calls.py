# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import logging
from contextlib import suppress
from typing import Any, NamedTuple

import asyncpg
import h11
from fastapi import HTTPException

from saigonos_core import __version__
from saigonos_core.automations import Doing
from saigonos_core.database import UNAVAILABLE as DATABASE_ERRORS
from saigonos_core.database import Database
from saigonos_core.entities import Entity
from saigonos_core.external import COMPLETED, FAILED, FINISH, START, reserve
from saigonos_core.keystore import KeyStore
from saigonos_core.manifest import ExternalService
from saigonos_core.openbao import OpenBaoError
from saigonos_core.outbound import Outbound, OutboundError, target_of
from saigonos_core.outcome import describe
from saigonos_core.service_requests import RequestError, answer_of, payload_of, target_path

CHANNEL = "automation_calls"
RUNS_CHANNEL = "automation_runs"
CALLER = "automation"
POLL = 30
TOGETHER = 4
RETRY_DELAYS = (5, 30, 120)
LONGEST_WAIT = 600
REPLY_LIMIT = 1048576
EXCERPT = 300
REPEATABLE = frozenset({"GET"})
TAKE = """
UPDATE core.automation_calls AS calls SET sending = true
FROM core.automation_runs AS runs
WHERE runs.id = calls.run_id AND (calls.run_id, calls.step) = (
    SELECT queued.run_id, queued.step
    FROM core.automation_calls AS queued
    JOIN core.automation_runs AS waiting
        ON waiting.id = queued.run_id AND waiting.step = queued.step
    JOIN core.apps ON apps.name = waiting.app
    WHERE waiting.status = 'calling' AND apps.removed_at IS NULL
        AND NOT queued.sending AND queued.next_attempt_at <= now()
    ORDER BY queued.next_attempt_at, queued.run_id LIMIT 1 FOR UPDATE OF queued SKIP LOCKED
)
RETURNING runs.id, runs.app, runs.table_name, runs.automation, runs.title, calls.step,
    calls.given, calls.failures
"""
DUE = """
SELECT extract(epoch FROM min(calls.next_attempt_at) - now())::float8
FROM core.automation_calls AS calls
JOIN core.automation_runs AS runs ON runs.id = calls.run_id AND runs.step = calls.step
WHERE runs.status = 'calling' AND NOT calls.sending
"""
MANIFEST = "SELECT manifest FROM core.apps WHERE name = $1"
ANSWER = """
UPDATE core.automation_calls SET answer = $3, sending = false WHERE run_id = $1 AND step = $2
"""
RESUME = """
UPDATE core.automation_runs SET status = 'waiting'
WHERE id = $1 AND step = $2 AND status = 'calling'
"""
WAKE = f"SELECT pg_notify('{RUNS_CHANNEL}', '')"
LATER = """
UPDATE core.automation_calls
SET sending = false, failures = $3, next_attempt_at = now() + make_interval(secs => $4::float8)
WHERE run_id = $1 AND step = $2
"""
REST = "UPDATE core.automation_calls SET sending = false WHERE run_id = $1 AND step = $2"
FAIL = """
UPDATE core.automation_runs
SET status = 'failed', code = 'service', error = $3, attempts = attempts + 1, finished_at = now()
WHERE id = $1 AND step = $2 AND status = 'calling'
"""
CUT = """
SELECT calls.run_id, calls.step FROM core.automation_calls AS calls WHERE calls.sending
"""
STOPPED = "Service core dừng trong lúc gọi service nên không biết kết quả. Bấm Chạy lại để gọi lại"
CHANGED = "Việc tự động đã đổi sau khi lần chạy này bắt đầu"
NO_KEY = "Service {name} chưa có khóa {key}. Khóa được nhập trên console"
REFUSED = "Service {name} từ chối khóa {key}"
TOO_LONG = "Service {name} trả về nội dung lớn hơn 1 MB"

logger = logging.getLogger(__name__)


class Job(NamedTuple):
    run: int
    step: int
    app: str
    table: str
    automation: str
    title: str
    given: dict[str, Any]
    failures: int


class Plan(NamedTuple):
    service: ExternalService
    doing: Doing
    entity: Entity


class Reply(NamedTuple):
    status: int
    headers: dict[str, str]
    content: bytes


class CallError(Exception):
    def __init__(self, detail: str, again: bool = False, wait: float | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.again = again
        self.wait = wait


class TryLaterError(Exception):
    def __init__(self, wait: float) -> None:
        super().__init__(str(wait))
        self.wait = wait


def plan_of(manifest: dict[str, Any], job: Job) -> Plan | None:
    entity = next((item for item in manifest["entities"] if item["name"] == job.table), None)
    automations = entity.get("automations", []) if entity else []
    steps = next((item["do"] for item in automations if item["name"] == job.automation), [])
    if entity is None or len(steps) < job.step or steps[job.step - 1]["kind"] != "call":
        return None
    doing = Doing.model_validate(steps[job.step - 1])
    service = next((item for item in manifest["services"] if item["name"] == doing.service), None)
    if service is None:
        return None
    return Plan(ExternalService.model_validate(service), doing, Entity.model_validate(entity))


def seconds_in(value: str) -> float | None:
    return min(float(value), LONGEST_WAIT) if value.isdigit() else None


def check_reply(service: ExternalService, reply: Reply) -> None:
    if 200 <= reply.status < 300:
        return
    if reply.status in (401, 403):
        raise CallError(REFUSED.format(name=service.name, key=service.key))
    said = " ".join(reply.content.decode("utf-8", "replace").split())[:EXCERPT]
    detail = f"Service {service.name} trả về mã {reply.status}" + (f": {said}" if said else "")
    again = reply.status == 429 or reply.status >= 500
    raise CallError(detail, again, seconds_in(reply.headers.get("retry-after", "")))


class ServiceCalls:
    def __init__(
        self, database: Database, keys: KeyStore, outbound: Outbound, poll: float = POLL
    ) -> None:
        self.database = database
        self.keys = keys
        self.outbound = outbound
        self.poll = poll
        self.wake = asyncio.Event()
        self.listener: asyncpg.Connection | None = None
        self.recovered = False
        self.working: set[asyncio.Task[None]] = set()

    async def run(self) -> None:
        try:
            while True:
                self.wake.clear()
                try:
                    wait = await self.work()
                except Exception:
                    logger.exception(
                        "Gọi service bên ngoài cho việc tự động bị lỗi. Service sẽ thử lại sau "
                        "%s giây",
                        self.poll,
                    )
                    wait = self.poll
                with suppress(TimeoutError):
                    async with asyncio.timeout(wait):
                        await self.wake.wait()
        finally:
            for task in self.working:
                task.cancel()
            await asyncio.gather(*self.working, return_exceptions=True)
            if self.listener is not None:
                self.listener.terminate()

    async def work(self) -> float:
        if self.listener is None or self.listener.is_closed():
            self.listener = await self.database.listen(CHANNEL, self.wake.set)
        if not self.recovered:
            await self.recover()
        while len(self.working) < TOGETHER:
            job = await self.take()
            if job is None:
                break
            task = asyncio.create_task(self.perform(job))
            self.working.add(task)
            task.add_done_callback(self.done)
        async with self.database.transaction() as connection:
            due = await connection.fetchval(DUE)
        if due is None or len(self.working) >= TOGETHER:
            return self.poll
        return min(max(due, 0.1), self.poll)

    def done(self, task: asyncio.Task[None]) -> None:
        self.working.discard(task)
        self.wake.set()

    async def recover(self) -> None:
        async with self.database.transaction() as connection:
            rows = await connection.fetch(CUT)
        for row in rows:
            await self.fail(row["run_id"], row["step"], STOPPED)
        self.recovered = True

    async def take(self) -> Job | None:
        async with self.database.transaction() as connection:
            row = await connection.fetchrow(TAKE)
        if row is None:
            return None
        return Job(
            row["id"],
            row["step"],
            row["app"],
            row["table_name"],
            row["automation"],
            row["title"],
            json.loads(row["given"]),
            row["failures"],
        )

    async def perform(self, job: Job) -> None:
        try:
            answer = await self.ask(job)
        except TryLaterError as error:
            await self.later(job, job.failures, error.wait)
        except CallError as error:
            failures = job.failures + 1
            if error.again and failures <= len(RETRY_DELAYS):
                wait = error.wait if error.wait is not None else RETRY_DELAYS[failures - 1]
                logger.warning(
                    "Việc tự động %s của ứng dụng %s chưa gọi được service: %s. Service core sẽ "
                    "gọi lại sau %g giây",
                    job.title,
                    job.app,
                    error.detail,
                    wait,
                )
                await self.later(job, failures, wait)
                return
            logger.warning(
                "Việc tự động %s của ứng dụng %s không gọi được service: %s",
                job.title,
                job.app,
                error.detail,
            )
            await self.fail(job.run, job.step, error.detail)
        except Exception as error:
            logger.exception("Lần chạy %s của việc tự động %s bị lỗi", job.run, job.title)
            await self.fail(job.run, job.step, f"Lỗi của service core: {describe(error)}")
        else:
            async with self.database.transaction() as connection:
                await connection.execute(ANSWER, job.run, job.step, json.dumps(answer))
                await connection.execute(RESUME, job.run, job.step)
                await connection.execute(WAKE)

    async def later(self, job: Job, failures: int, wait: float) -> None:
        async with self.database.transaction() as connection:
            await connection.execute(LATER, job.run, job.step, failures, wait)

    async def fail(self, run: int, step: int, detail: str) -> None:
        async with self.database.transaction() as connection:
            await connection.execute(REST, run, step)
            await connection.execute(FAIL, run, step, detail)

    async def ask(self, job: Job) -> dict[str, str | None]:
        async with self.database.transaction() as connection:
            manifest = json.loads(await connection.fetchval(MANIFEST, job.app) or "{}")
        plan = plan_of(manifest, job)
        if plan is None:
            raise CallError(CHANGED)
        service, doing, entity = plan
        try:
            key = await self.keys.app_key(job.app, service.key)
        except OpenBaoError as error:
            raise CallError(str(error), again=True) from None
        if not key:
            raise CallError(NO_KEY.format(name=service.name, key=service.key))
        try:
            path, query = target_path(doing, job.given)
            body = payload_of(doing, job.given)
        except RequestError as error:
            raise CallError(str(error)) from None
        method = doing.method or "POST"
        record = await self.reserved(job.app, service, method, path, len(body))
        reply: Reply | None = None
        try:
            reply = await self.exchange(service, key, method, path, query, body)
        finally:
            await self.recorded(record, reply)
        check_reply(service, reply)
        try:
            return answer_of(doing, entity, reply.content)
        except RequestError as error:
            raise CallError(f"{error}") from None

    async def reserved(
        self, app: str, service: ExternalService, method: str, path: str, size: int
    ) -> int:
        try:
            async with self.database.transaction() as connection:
                await reserve(connection, app, service, CALLER)
                record: int = await connection.fetchval(
                    START, app, service.name, CALLER, method, path, size
                )
        except HTTPException as error:
            raise TryLaterError(float((error.headers or {}).get("Retry-After", 1))) from None
        return record

    async def recorded(self, record: int, reply: Reply | None) -> None:
        status, size = (reply.status, len(reply.content)) if reply else (None, 0)
        outcome = COMPLETED if reply else FAILED
        try:
            async with self.database.transaction() as connection:
                await connection.execute(FINISH, record, status, size, outcome)
        except DATABASE_ERRORS as error:
            logger.warning("Không ghi được kết quả của lời gọi %s: %s", record, error)

    async def exchange(
        self, service: ExternalService, key: str, method: str, path: str, query: str, body: bytes
    ) -> Reply:
        target = target_of(service.url)
        headers = [
            ("host", target.authority),
            ("user-agent", f"SaigonOS/{__version__}"),
            ("accept", "application/json"),
            ("accept-encoding", "identity"),
            ("connection", "close"),
            ("content-length", str(len(body))),
        ]
        if body:
            headers.append(("content-type", "application/json"))
        carrier = service.header.lower()
        headers = [(name, value) for name, value in headers if name != carrier]
        headers.append((service.header, service.prefix + key))
        address = target.base + path + (f"?{query}" if query else "")
        try:
            exchange = await self.outbound.open(target)
        except OutboundError as error:
            raise CallError(error.detail, again=True) from None
        complete = False
        try:
            await exchange.send(method, address, headers, body)
            reply = await exchange.reply()
            content = bytearray()
            async for chunk in exchange.chunks():
                content += chunk
                if len(content) > REPLY_LIMIT:
                    raise CallError(TOO_LONG.format(name=service.name))
            complete = True
        except TimeoutError:
            detail = f"Service {service.name} không trả lời sau {self.outbound.timeout:g} giây"
            raise CallError(detail, again=method in REPEATABLE) from None
        except (OSError, h11.ProtocolError) as error:
            detail = f"Mất kết nối tới service {service.name}: {describe(error)}"
            raise CallError(detail, again=method in REPEATABLE) from None
        finally:
            exchange.close(complete)
        found = {name.decode("latin-1"): value.decode("latin-1") for name, value in reply.headers}
        return Reply(reply.status_code, found, bytes(content))
