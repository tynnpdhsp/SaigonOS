# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from typing import Any

import asyncpg
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from saigonos_core import (
    __version__,
    automation_logs,
    colleagues,
    console,
    drafts,
    external,
    files,
    notifications,
    portal,
    processes,
    public_api,
    realtime,
    screen_settings,
    tasks,
    telegram_links,
    ui,
    workdays,
)
from saigonos_core.api import UNAUTHORIZED, UNAVAILABLE, User
from saigonos_core.automation_runner import AutomationRunner
from saigonos_core.clamav import ClamAV
from saigonos_core.database import Database
from saigonos_core.deletions import Deletions
from saigonos_core.deliveries import EMAIL, TELEGRAM, TELEGRAM_PERSONAL, Channel, Deliveries
from saigonos_core.downloads import DownloadLinks
from saigonos_core.flows import Flows
from saigonos_core.lake_timer import INTERVAL, LakeTimer
from saigonos_core.metrics import PORT, Metrics
from saigonos_core.operaton import Operaton
from saigonos_core.outbound import Outbound, networks_of
from saigonos_core.processes import Processes
from saigonos_core.realtime import SubscriptionTokens
from saigonos_core.scans import Scans
from saigonos_core.scopes import Scopes
from saigonos_core.smtp import SmtpSettingsError
from saigonos_core.smtp import configured as smtp_configured
from saigonos_core.steps import Steps
from saigonos_core.storage import Storage
from saigonos_core.telegram import (
    DEFAULT_API_URL,
    Personal,
    Telegram,
    TelegramSettingsError,
    receive_of,
)
from saigonos_core.telegram import configured as telegram_configured
from saigonos_core.telegram_receiver import Receiver
from saigonos_core.tickets import Tickets
from saigonos_core.tokens import TokenVerifier

DESCRIPTION = (
    "API của service core trong lõi SaigonOS. Lời gọi dành cho người dùng đã đăng nhập "
    "cần access token do Keycloak cấp trong header Authorization."
)
ME = "SELECT core.uid() AS uid, core.unit() AS unit, current_role AS role"
SMTP_VARIABLES = (
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_SECURITY",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "SMTP_FROM_NAME",
)
KEY_PREFIX = "APP_KEY_"
MISSING_GROUP = "Chưa cấu hình TELEGRAM_CHAT_ID"
BUSY = "Hệ thống đang bận hoặc chưa sẵn sàng. Hãy thử lại sau ít giây."
RETRY_AFTER = "5"
OUT_OF_REACH = (
    OSError,
    asyncpg.PostgresConnectionError,
    asyncpg.TooManyConnectionsError,
    asyncpg.CannotConnectNowError,
)

logger = logging.getLogger(__name__)


def optional(name: str) -> str:
    return os.environ.get(name, "").strip()


def app_keys() -> dict[str, str]:
    return {
        name.removeprefix(KEY_PREFIX): value
        for name, value in os.environ.items()
        if name.startswith(KEY_PREFIX) and value
    }


@dataclass(frozen=True)
class Settings:
    issuer: str
    jwks_url: str
    public_url: str
    storage_url: str
    storage_access_key: str
    storage_secret_key: str
    max_file_size: int
    clamav_host: str
    clamav_port: int
    download_key: str
    operaton_url: str
    operaton_password: str
    subscription_key: str
    site_url: str
    telegram_api_url: str = DEFAULT_API_URL
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_topic_id: str = ""
    telegram_receive: str = ""
    smtp_host: str = ""
    smtp_port: str = ""
    smtp_security: str = ""
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_from_name: str = ""
    lake_interval: float = 0
    metrics_port: int = 0
    service_networks: str = ""
    app_keys: Mapping[str, str] = field(default_factory=dict, repr=False)

    @classmethod
    def from_environment(cls) -> "Settings":
        return cls(
            os.environ["JWT_ISSUER"],
            os.environ["JWKS_URL"],
            os.environ["PUBLIC_URL"],
            os.environ["S3_URL"],
            os.environ["S3_ACCESS_KEY"],
            os.environ["S3_SECRET_KEY"],
            int(os.environ["MAX_FILE_SIZE"]),
            os.environ["CLAMAV_HOST"],
            int(os.environ["CLAMAV_PORT"]),
            os.environ["DOWNLOAD_KEY"],
            os.environ["OPERATON_URL"],
            os.environ["OPERATON_PASSWORD"],
            os.environ["SUBSCRIPTION_KEY"],
            os.environ["SAIGONOS_URL"],
            optional("TELEGRAM_API_URL") or DEFAULT_API_URL,
            *map(
                optional,
                ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_TOPIC_ID", "TELEGRAM_RECEIVE"),
            ),
            *map(optional, SMTP_VARIABLES),
            lake_interval=INTERVAL,
            metrics_port=PORT,
            service_networks=optional("SERVICE_NETWORKS"),
            app_keys=app_keys(),
        )


class Health(BaseModel):
    status: str


class Me(BaseModel):
    uid: str
    unit: str | None
    role: str


router = APIRouter()


async def invalid_request(request: Request, error: RequestValidationError) -> Response:
    errors = [
        {name: value for name, value in item.items() if name != "input"} for item in error.errors()
    ]
    content = json.dumps({"detail": jsonable_encoder(errors)})
    return Response(content, status_code=422, media_type="application/json")


async def out_of_reach(request: Request, error: Exception) -> JSONResponse:
    logger.warning("Lời gọi %s %s chưa chạy được: %r", request.method, request.url.path, error)
    return JSONResponse({"detail": BUSY}, status_code=503, headers={"Retry-After": RETRY_AFTER})


@router.get("/health", summary="Trạng thái của service", responses=UNAVAILABLE)
async def health(request: Request) -> Health:
    if not await request.app.state.database.available():
        raise HTTPException(503, "Không kết nối được cơ sở dữ liệu")
    return Health(status="ok")


@router.get("/me", summary="Thông tin của người gọi", responses=UNAUTHORIZED | UNAVAILABLE)
async def me(request: Request, user: User) -> Me:
    async with request.app.state.database.session(user) as connection:
        row = await connection.fetchrow(ME)
    return Me(**row)


def worker_of(
    settings: Settings,
    database: Database,
    channel: Channel,
    configured: Callable[..., Any],
    values: tuple[str, ...],
) -> Deliveries:
    try:
        sender = configured(*values)
    except (TelegramSettingsError, SmtpSettingsError) as error:
        return Deliveries(database, settings.site_url, channel, problem=str(error))
    return Deliveries(database, settings.site_url, channel, sender)


def telegram_of(settings: Settings) -> tuple[Telegram | None, str | None]:
    try:
        telegram = telegram_configured(
            settings.telegram_api_url,
            settings.telegram_bot_token,
            settings.telegram_chat_id,
            settings.telegram_topic_id,
        )
    except TelegramSettingsError as error:
        return None, str(error)
    return telegram, None


def receiver_of(
    settings: Settings, database: Database, telegram: Telegram | None
) -> Receiver | None:
    if telegram is None:
        return None
    try:
        receive = receive_of(settings.telegram_receive)
    except TelegramSettingsError as error:
        logger.error("%s. Service core không đọc tin của bot Telegram", error)
        return None
    return Receiver(database, telegram) if receive else None


def deliveries_of(
    settings: Settings, database: Database, telegram: Telegram | None, problem: str | None
) -> tuple[Deliveries, ...]:
    group = telegram if telegram is not None and telegram.chat_id is not None else None
    missing = MISSING_GROUP if telegram is not None and group is None else None
    personal = Personal(telegram) if telegram is not None else None
    email = (
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_security,
        settings.smtp_username,
        settings.smtp_password,
        settings.smtp_from,
        settings.smtp_from_name,
    )
    return (
        Deliveries(database, settings.site_url, TELEGRAM, group, problem, missing=missing),
        Deliveries(database, settings.site_url, TELEGRAM_PERSONAL, personal, problem),
        worker_of(settings, database, EMAIL, smtp_configured, email),
    )


def create_app(
    settings: Settings | None = None,
    database: Database | None = None,
    storage: Storage | None = None,
    scans: Scans | None = None,
    operaton: Operaton | None = None,
    steps: Steps | None = None,
    deliveries: Sequence[Deliveries] | None = None,
    scopes: Scopes | None = None,
    outbound: Outbound | None = None,
    receiver: Receiver | None = None,
    flows: Flows | None = None,
    automations: AutomationRunner | None = None,
) -> FastAPI:
    settings = settings or Settings.from_environment()
    networks, invalid = networks_of(settings.service_networks)
    if invalid:
        logger.warning(
            "SAIGONOS_SERVICE_NETWORKS có giá trị không phải dải mạng: %s. Lõi bỏ qua các giá trị",
            ", ".join(invalid),
        )
    database = database or Database()
    storage = storage or Storage(
        settings.storage_url, settings.storage_access_key, settings.storage_secret_key
    )
    clamav = ClamAV(settings.clamav_host, settings.clamav_port)
    scans = scans or Scans(database, storage, clamav)
    deletions = Deletions(database, storage)
    operaton = operaton or Operaton(settings.operaton_url, settings.operaton_password)
    definitions = Processes(operaton)
    steps = steps or Steps(database, operaton, definitions)
    flows = flows or Flows(database, operaton)
    automations = automations or AutomationRunner(database)
    telegram, telegram_problem = telegram_of(settings)
    deliveries = tuple(deliveries or deliveries_of(settings, database, telegram, telegram_problem))
    receiver = receiver or receiver_of(settings, database, telegram)
    receivers = [receiver] if receiver is not None else []

    timers = [LakeTimer(settings.lake_interval)] if settings.lake_interval else []
    metrics = Metrics(database, settings.metrics_port) if settings.metrics_port else None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await database.open()
        if metrics is not None:
            await metrics.start()
        followers = (flows, automations, *deliveries, *receivers, *timers)
        running = (scans, deletions, steps, *followers)
        workers = [asyncio.create_task(worker.run()) for worker in running]
        yield
        for worker in workers:
            worker.cancel()
        for worker in workers:
            with suppress(asyncio.CancelledError):
                await worker
        if metrics is not None:
            await metrics.close()
        await database.close()

    app = FastAPI(
        title="SaigonOS Core API",
        description=DESCRIPTION,
        version=__version__,
        servers=[{"url": settings.public_url}],
        docs_url=None,
        redoc_url=None,
        redirect_slashes=False,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.tokens = TokenVerifier(settings.issuer, settings.jwks_url)
    app.state.database = database
    app.state.storage = storage
    app.state.scans = scans
    app.state.clamav = clamav
    app.state.downloads = DownloadLinks(settings.download_key)
    app.state.tickets = Tickets(settings.download_key)
    app.state.operaton = operaton
    app.state.processes = definitions
    app.state.scopes = scopes or Scopes(database)
    app.state.steps = steps
    app.state.flows = flows
    app.state.automations = automations
    app.state.deliveries = deliveries
    app.state.telegram = telegram
    app.state.receiver = receiver
    app.state.subscription_tokens = SubscriptionTokens(settings.subscription_key)
    app.state.timers = timers
    app.state.metrics = metrics
    app.state.apps_folder = ui.APPS
    app.state.outbound = outbound or Outbound(settings.app_keys, networks)
    app.add_exception_handler(RequestValidationError, invalid_request)
    for kind in OUT_OF_REACH:
        app.add_exception_handler(kind, out_of_reach)
    app.include_router(router)
    app.include_router(files.router)
    app.include_router(external.router)
    app.include_router(processes.router)
    app.include_router(tasks.router)
    app.include_router(realtime.router)
    app.include_router(notifications.router)
    app.include_router(telegram_links.router)
    app.include_router(colleagues.router)
    app.include_router(screen_settings.router)
    app.include_router(public_api.router)
    app.include_router(portal.router)
    app.include_router(ui.router)
    app.include_router(console.router)
    app.include_router(drafts.router)
    app.include_router(workdays.router)
    app.include_router(automation_logs.router)
    app.include_router(console.pages)
    app.include_router(portal.pages)
    return app
