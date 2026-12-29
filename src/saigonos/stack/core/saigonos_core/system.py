# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from http.client import HTTPConnection, HTTPException
from typing import NamedTuple
from urllib.parse import urlsplit

from asyncpg import Record
from fastapi import Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from saigonos_core import __version__
from saigonos_core.clamav import ClamAV, ClamAVUnavailableError
from saigonos_core.storage import CLEAN, StorageError

TIMEOUT = 5
INSTALLER_SILENCE = timedelta(seconds=90)
STATE = "SELECT seen_at, disk_free, disk_total, backups FROM core.installer_state"
MONITORING = "monitoring"
RUNNING = "Đang chạy"


logger = logging.getLogger(__name__)


class ServiceState(BaseModel):
    name: str
    purpose: str
    ok: bool
    detail: str


class Backup(BaseModel):
    name: str
    size: int
    created_at: datetime


class Link(BaseModel):
    title: str
    purpose: str
    url: str


class System(BaseModel):
    version: str
    services: list[ServiceState]
    disk_free: int | None
    disk_total: int | None
    backups: list[Backup]
    links: list[Link]


class Page(NamedTuple):
    name: str
    purpose: str
    url: str


PAGES = (
    Page("keycloak", "Đăng nhập, tài khoản và role", "http://keycloak:8080/auth/realms/saigonos"),
    Page("postgrest", "API dữ liệu", "http://postgrest:3001/ready"),
    Page("operaton", "Quy trình", "http://operaton:8080/operaton/health"),
    Page("centrifugo", "Cập nhật tức thời", "http://centrifugo:9000/health"),
    Page("etcd", "Cấu hình của API Gateway", "http://etcd:2379/health"),
)
# Lời gọi này đã đi qua cả bốn service nên không cần gọi thử
ANSWERED = (
    ("apisix", "API Gateway"),
    ("opa", "Luật truy cập"),
    ("postgres", "Cơ sở dữ liệu"),
    ("core", "Core API và console"),
)
GRAFANA = Page("grafana", "Theo dõi metrics và log", "http://grafana:3000/grafana/api/health")
LINKS = (
    Link(
        title="Admin Console của Keycloak",
        purpose="Tạo tài khoản, đặt lại mật khẩu, cấu hình đăng nhập",
        url="/auth/admin/saigonos/console/",
    ),
    Link(
        title="Operaton Cockpit",
        purpose="Theo dõi và xử lý các quy trình đang chạy",
        url="/operaton/app/cockpit/",
    ),
)
GRAFANA_LINK = Link(
    title="Grafana", purpose="Bảng theo dõi, metrics và log của hệ thống", url="/grafana/"
)


def monitored() -> bool:
    return MONITORING in os.environ.get("SAIGONOS_PROFILES", "").replace(",", " ").split()


def answer(url: str) -> None:
    parts = urlsplit(url)
    connection = HTTPConnection(parts.hostname or "", parts.port, timeout=TIMEOUT)
    try:
        connection.request("GET", parts.path)
        status = connection.getresponse().status
    finally:
        connection.close()
    if status != 200:
        raise OSError(f"mã {status}")


async def state_of(name: str, purpose: str, check: Callable[[], str | None]) -> ServiceState:
    try:
        detail = await run_in_threadpool(check)
    except (OSError, HTTPException, ClamAVUnavailableError, StorageError) as error:
        logger.warning("Service %s không trả lời: %s", name, error)
        return ServiceState(name=name, purpose=purpose, ok=False, detail="Không trả lời")
    return ServiceState(name=name, purpose=purpose, ok=True, detail=detail or RUNNING)


def signatures(clamav: ClamAV) -> str | None:
    moment = clamav.signatures()
    return f"Đang chạy, mẫu nhận diện ngày {moment:%d/%m/%Y}" if moment else None


def installer_state(row: Record | None) -> ServiceState:
    seen = row["seen_at"] if row else None
    alive = seen is not None and datetime.now(UTC) - seen < INSTALLER_SILENCE
    return ServiceState(
        name="installer",
        purpose="Cài đặt và gỡ ứng dụng",
        ok=alive,
        detail=RUNNING if alive else "Không báo trạng thái trong 90 giây qua",
    )


async def system_of(request: Request, row: Record | None) -> System:
    state = request.app.state
    grafana = monitored()
    pages = (*PAGES, GRAFANA) if grafana else PAGES
    checks = [state_of(page.name, page.purpose, partial(answer, page.url)) for page in pages]
    checks += [
        state_of("seaweedfs", "Kho file", partial(state.storage.check, CLEAN)),
        state_of("clamav", "Quét mã độc", partial(signatures, state.clamav)),
    ]
    services = [
        *(
            ServiceState(name=name, purpose=purpose, ok=True, detail=RUNNING)
            for name, purpose in ANSWERED
        ),
        *await asyncio.gather(*checks),
        installer_state(row),
    ]
    return System(
        version=__version__,
        services=sorted(services, key=lambda service: (service.ok, service.name)),
        disk_free=row["disk_free"] if row else None,
        disk_total=row["disk_total"] if row else None,
        backups=json.loads(row["backups"]) if row else [],
        links=[*LINKS, *([GRAFANA_LINK] if grafana else [])],
    )
