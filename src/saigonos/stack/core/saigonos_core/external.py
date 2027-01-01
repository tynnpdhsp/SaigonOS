# SPDX-License-Identifier: Apache-2.0
import json
import logging
import re
from typing import Annotated

import anyio
import h11
from asyncpg import Connection
from fastapi import APIRouter, HTTPException, Path, Request, Response
from starlette.types import Receive, Scope, Send

from saigonos_core import __version__
from saigonos_core.api import UNAUTHORIZED, UNAVAILABLE, Message, User
from saigonos_core.callers import Caller
from saigonos_core.database import UNAVAILABLE as DATABASE_ERRORS
from saigonos_core.database import Database
from saigonos_core.keystore import KeyStore
from saigonos_core.manifest import NAME_LENGTH, NAME_PATTERN, ExternalService
from saigonos_core.openbao import OpenBaoError
from saigonos_core.outbound import Exchange, Outbound, OutboundError, Target, target_of
from saigonos_core.outcome import describe

BODY_LIMIT = 1048576
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
WITH_BODY = frozenset({"POST", "PUT", "PATCH"})
SEGMENT = re.compile(r"[A-Za-z0-9._~-]+")
FORWARDED = frozenset({"accept", "accept-language", "content-type", "last-event-id"})
RETURNED = frozenset(
    {"content-encoding", "content-language", "content-length", "content-type", "retry-after"}
)
SAFE_HEADERS = [
    (b"cache-control", b"no-store"),
    (b"x-content-type-options", b"nosniff"),
    (b"content-security-policy", b"sandbox"),
    (b"x-accel-buffering", b"no"),
]
COMPLETED = "completed"
DISCONNECTED = "disconnected"
FAILED = "failed"
APP = """
SELECT manifest -> 'roles' AS roles, manifest -> 'services' AS services
FROM core.apps WHERE name = $1 AND applied_at IS NOT NULL
"""
LOCK = "SELECT pg_advisory_xact_lock('core.external_calls'::regclass::oid::integer, hashtext($1))"
RECENT = """
SELECT count(*) AS calls,
    ceil(extract(epoch FROM min(started_at) + interval '1 minute' - now()))::integer AS wait
FROM core.external_calls
WHERE app = $1 AND service = $2 AND caller = $3 AND started_at > now() - interval '1 minute'
"""
START = """
INSERT INTO core.external_calls (app, service, caller, method, path, sent)
VALUES ($1, $2, $3, $4, $5, $6)
RETURNING id
"""
FINISH = """
UPDATE core.external_calls SET finished_at = now(), status = $2, received = $3, outcome = $4
WHERE id = $1 AND finished_at IS NULL
"""
NO_STORE = "Chưa đọc được khóa vì OpenBao chưa sẵn sàng. Hãy thử lại sau ít phút"
TOO_LARGE = f"Nội dung của lời gọi lớn hơn {BODY_LIMIT // 1048576} MB"
DESCRIPTION = (
    "Service core kiểm tra lời gọi theo bản khai báo của ứng dụng, gắn khóa của service bên "
    "ngoài rồi chuyển lời gọi tới service đó. Access token phải được cấp cho chính ứng dụng "
    "và người gọi phải có một role của ứng dụng. Nội dung trả về được chuyển từng phần ngay "
    "khi nhận được."
)
RESPONSES = (
    UNAUTHORIZED
    | {
        200: {"description": "Nội dung do service trả về, kèm mã trả về của service"},
        403: {
            "model": Message,
            "description": (
                "Access token không được cấp cho ứng dụng, người gọi không có role của ứng dụng "
                "hoặc lời gọi không được khai báo"
            ),
        },
        404: {
            "model": Message,
            "description": "Ứng dụng chưa được cài đặt hoặc không khai service",
        },
        413: {"model": Message, "description": TOO_LARGE},
        429: {"model": Message, "description": "Người gọi đã dùng hết số lời gọi trong một phút"},
        502: {"model": Message, "description": "Không gọi được service hoặc service từ chối khóa"},
        504: {"model": Message, "description": "Service không trả lời kịp"},
    }
    | UNAVAILABLE
)

AppName = Annotated[
    str, Path(pattern=NAME_PATTERN, max_length=NAME_LENGTH, description="Tên ứng dụng")
]
ServiceName = Annotated[
    str, Path(pattern=NAME_PATTERN, max_length=NAME_LENGTH, description="Tên service")
]

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ext")


def valid_path(path: str) -> bool:
    segments = path[1:].split("/")
    if segments[-1] == "":
        segments.pop()
    return path.startswith("/") and all(
        SEGMENT.fullmatch(segment) and segment not in {".", ".."} for segment in segments
    )


def glob_matches(pattern: str, path: str) -> bool:
    parts = re.split(r"(\*\*|\*)", pattern)
    wildcards = {"**": ".*", "*": "[^/]*"}
    expression = "".join(wildcards.get(part, re.escape(part)) for part in parts)
    return re.fullmatch(expression, path) is not None


def declared_call(service: ExternalService, method: str, path: str) -> bool:
    return valid_path(path) and any(
        call.method == method and glob_matches(call.path, path) for call in service.calls
    )


async def read_body(request: Request) -> bytes:
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > BODY_LIMIT:
        raise HTTPException(413, TOO_LARGE)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > BODY_LIMIT:
            raise HTTPException(413, TOO_LARGE)
    return bytes(body)


def outbound_headers(
    request: Request, service: ExternalService, target: Target, key: str, body: bytes
) -> list[tuple[str, str]]:
    own = [
        ("host", target.authority),
        ("user-agent", f"SaigonOS/{__version__}"),
        ("accept-encoding", "identity"),
        ("connection", "close"),
    ]
    if body or request.method in WITH_BODY:
        own.append(("content-length", str(len(body))))
    passed = [(name, value) for name, value in request.headers.items() if name in FORWARDED]
    carrier = service.header.lower()
    headers = [(name, value) for name, value in [*own, *passed] if name != carrier]
    return [*headers, (service.header, service.prefix + key)]


def returned_headers(headers: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    kept = [(name, value) for name, value in headers if name.decode("latin-1") in RETURNED]
    return [*kept, *SAFE_HEADERS]


async def declared_service(
    connection: Connection, app: str, name: str, caller: Caller
) -> ExternalService:
    row = await connection.fetchrow(APP, app)
    if row is None:
        raise HTTPException(404, f"Ứng dụng {app} chưa được cài đặt")
    entry = next(
        (item for item in json.loads(row["services"] or "[]") if item.get("name") == name), None
    )
    if entry is None:
        raise HTTPException(404, f"Ứng dụng {app} không khai báo service {name}")
    roles = {role.get("name") for role in json.loads(row["roles"] or "[]")}
    if not roles & caller.realm_roles:
        raise HTTPException(403, f"Lời gọi này cần một role của ứng dụng {app}")
    return ExternalService.model_validate(entry)


async def key_of(keys: KeyStore, app: str, service: ExternalService) -> str:
    try:
        key = await keys.app_key(app, service.key)
    except OpenBaoError as error:
        logger.error("Không đọc được khóa của service %s/%s: %s", app, service.name, error)
        raise HTTPException(503, NO_STORE) from None
    if not key:
        raise HTTPException(
            503, f"Service {service.name} đang tắt vì chưa có khóa {service.key} trên console"
        )
    return key


async def reserve(connection: Connection, app: str, service: ExternalService, caller: str) -> None:
    await connection.execute(LOCK, f"{app}/{service.name}/{caller}")
    recent = await connection.fetchrow(RECENT, app, service.name, caller)
    if recent["calls"] >= service.limit:
        wait = str(max(recent["wait"] or 1, 1))
        raise HTTPException(
            429,
            f"Mỗi người dùng chỉ được gọi service {service.name} {service.limit} lần mỗi phút. "
            f"Hãy thử lại sau {wait} giây",
            {"Retry-After": wait},
        )


def json_reply(status: int, detail: str) -> tuple[dict[str, object], dict[str, object]]:
    body = json.dumps({"detail": detail}, ensure_ascii=False).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
        *SAFE_HEADERS[:2],
    ]
    start = {"type": "http.response.start", "status": status, "headers": headers}
    return start, {"type": "http.response.body", "body": body, "more_body": False}


class Relay(Response):
    def __init__(
        self,
        outbound: Outbound,
        database: Database,
        caller: Caller,
        record: int,
        app: str,
        service: ExternalService,
        request: tuple[str, str, list[tuple[str, str]], bytes],
    ) -> None:
        super().__init__()
        self.outbound = outbound
        self.database = database
        self.caller = caller
        self.record = record
        self.app = app
        self.service = service
        self.method, self.path, self.headers_out, self.body_out = request
        self.target = target_of(service.url)
        self.exchange: Exchange | None = None
        self.status: int | None = None
        self.received = 0
        self.outcome = FAILED
        self.ended = False
        self.disconnected = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            with anyio.CancelScope() as relayed:
                async with anyio.create_task_group() as group:
                    group.start_soon(self.watch, receive, relayed)
                    await self.relay(send)
                    relayed.cancel()
        finally:
            with anyio.CancelScope(shield=True):
                await self.finish()

    async def watch(self, receive: Receive, relayed: anyio.CancelScope) -> None:
        while (await receive())["type"] != "http.disconnect":
            pass
        self.disconnected = True
        relayed.cancel()

    async def refuse(self, send: Send, status: int, detail: str) -> None:
        logger.warning(
            "Lời gọi %s tới service %s/%s: %s", self.record, self.app, self.service.name, detail
        )
        self.status = status
        self.ended = True
        start, body = json_reply(status, detail)
        await send(start)
        await send(body)

    async def relay(self, send: Send) -> None:
        name = self.service.name
        try:
            self.exchange = await self.outbound.open(self.target)
            await self.exchange.send(self.method, self.path, self.headers_out, self.body_out)
            reply = await self.exchange.reply()
        except OutboundError as error:
            await self.refuse(send, error.status, error.detail)
            return
        except TimeoutError:
            timeout = f"{self.outbound.timeout:g}"
            await self.refuse(send, 504, f"Service {name} không trả lời sau {timeout} giây")
            return
        except (OSError, h11.ProtocolError) as error:
            await self.refuse(send, 502, f"Mất kết nối tới service {name}: {describe(error)}")
            return
        if reply.status_code == 401:
            detail = (
                f"Service {name} từ chối khóa {self.service.key}. "
                "Quản trị viên cần kiểm tra khóa này trên console"
            )
            await self.refuse(send, 502, detail)
            return
        self.status = reply.status_code
        headers = returned_headers(reply.headers)
        await send({"type": "http.response.start", "status": self.status, "headers": headers})
        try:
            async for chunk in self.exchange.chunks():
                self.received += len(chunk)
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
        except (OSError, h11.ProtocolError) as error:
            self.ended = True
            reason = "quá thời gian chờ" if isinstance(error, TimeoutError) else describe(error)
            logger.warning(
                "Lời gọi %s tới service %s/%s bị ngắt giữa chừng: %s",
                self.record,
                self.app,
                name,
                reason,
            )
            return
        self.outcome = COMPLETED
        self.ended = True
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    async def finish(self) -> None:
        if self.exchange is not None:
            self.exchange.close(self.outcome == COMPLETED)
        outcome = DISCONNECTED if self.disconnected and not self.ended else self.outcome
        try:
            async with self.database.service_session(self.caller) as connection:
                await connection.execute(FINISH, self.record, self.status, self.received, outcome)
        except DATABASE_ERRORS as error:
            logger.warning("Không ghi được kết quả của lời gọi %s: %s", self.record, error)


async def call_service(
    app: AppName, service: ServiceName, path: str, request: Request, user: User
) -> Response:
    if user.claims.get("azp") != app:
        raise HTTPException(403, f"Access token không được cấp cho ứng dụng {app}")
    call_path = f"/{path}"
    body = await read_body(request)
    outbound: Outbound = request.app.state.outbound
    caller = user.claims["sub"]
    async with request.app.state.database.service_session(user) as connection:
        declared = await declared_service(connection, app, service, user)
        if not declared_call(declared, request.method, call_path):
            raise HTTPException(
                403, f"Service {service} không cho gọi {request.method} {call_path}"
            )
        key = await key_of(request.app.state.keys, app, declared)
        await reserve(connection, app, declared, caller)
        record = await connection.fetchval(
            START, app, service, caller, request.method, call_path, len(body)
        )
    target = target_of(declared.url)
    query = request.scope.get("query_string", b"").decode("latin-1")
    upstream = target.base + call_path + (f"?{query}" if query else "")
    headers = outbound_headers(request, declared, target, key, body)
    return Relay(
        outbound,
        request.app.state.database,
        user,
        record,
        app,
        declared,
        (request.method, upstream, headers, body),
    )


for method in METHODS:
    router.add_api_route(
        "/{app}/{service}/{path:path}",
        call_service,
        methods=[method],
        name=f"call_service_{method.lower()}",
        summary="Gọi service bên ngoài của ứng dụng",
        description=DESCRIPTION,
        response_class=Response,
        responses=RESPONSES,
    )
