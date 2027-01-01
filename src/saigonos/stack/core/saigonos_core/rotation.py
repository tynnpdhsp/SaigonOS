# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import secrets
import string
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

from saigonos_core.app_database import ApplyError, connect
from saigonos_core.app_keycloak import Keycloak, explained
from saigonos_core.keystore import VALUE, Actor
from saigonos_core.openbao import OpenBao, OpenBaoError
from saigonos_core.operaton import USER, Operaton, OperatonError, OperatonUnavailableError

SERVICES = "services"
LENGTH = 32
ALPHABET = string.ascii_letters + string.digits
MASTER = "/admin/realms/master"
ROTATE = "rotate"
COMMAND = Actor(None, "Lệnh saigonos")
SCHEDULE = Actor(None, "Lịch tự đổi")
RECORD = """
INSERT INTO core.key_changes (path, version, action, changed_by, changed_name)
VALUES ($1, $2, 'rotate', $3, $4)
"""
ALL_DONE = "UPDATE core.key_rotation SET rotated_at = now()"
CHANGED = "Đã đổi {name}: {purpose}"
RESTARTING = "Các service đang chạy lại để dùng mật khẩu mới: {services}"
NO_OPENBAO = "Không dùng được OpenBao nên chưa đổi mật khẩu nào: {error}"
NOT_SAVED = "Không lưu được {name} vào OpenBao nên giữ mật khẩu cũ: {error}"
NOT_UNDONE = "Chưa đặt lại được mật khẩu cũ của {name}: {error}"
NO_KEY = "OpenBao chưa có {name}. Hãy chạy saigonos up rồi thử lại"
NO_ADMIN = "Keycloak không có tài khoản admin trong realm master"

Say = Callable[[str], None]


class ServiceKey(NamedTuple):
    purpose: str
    used_by: tuple[str, ...]


KEYS = {
    "POSTGRES_PASSWORD": ServiceKey(
        "Tài khoản quản trị postgres của PostgreSQL", ("postgres", "installer")
    ),
    "KEYCLOAK_DB_PASSWORD": ServiceKey("Keycloak đăng nhập PostgreSQL", ("postgres", "keycloak")),
    "KEYCLOAK_ADMIN_PASSWORD": ServiceKey(
        "Tài khoản admin của realm master trong Keycloak", ("keycloak", "installer")
    ),
    "POSTGREST_DB_PASSWORD": ServiceKey(
        "PostgREST đăng nhập PostgreSQL", ("postgres", "postgrest")
    ),
    "CORE_DB_PASSWORD": ServiceKey("Service core đăng nhập PostgreSQL", ("postgres", "core")),
    "CORE_DOWNLOAD_KEY": ServiceKey("Khóa ký đường dẫn tải file", ("core",)),
    "APISIX_ADMIN_KEY": ServiceKey("Khóa của Admin API của APISIX", ("apisix", "installer")),
    "SEAWEEDFS_ACCESS_KEY": ServiceKey("Mã truy cập kho file SeaweedFS", ("seaweedfs", "core")),
    "SEAWEEDFS_SECRET_KEY": ServiceKey("Khóa bí mật của kho file SeaweedFS", ("seaweedfs", "core")),
    "SEAWEEDFS_ADMIN_PASSWORD": ServiceKey(
        "Tài khoản admin của Admin UI của SeaweedFS", ("seaweedfs",)
    ),
    "OPERATON_DB_PASSWORD": ServiceKey("Operaton đăng nhập PostgreSQL", ("postgres", "operaton")),
    "OPERATON_CLIENT_SECRET": ServiceKey(
        "Operaton đăng nhập người dùng qua Keycloak", ("keycloak", "operaton")
    ),
    "CORE_OPERATON_PASSWORD": ServiceKey(
        "Service core gọi REST API của Operaton", ("operaton", "core", "installer")
    ),
    "CENTRIFUGO_API_KEY": ServiceKey("Khóa của API của Centrifugo", ("centrifugo",)),
    "CENTRIFUGO_ADMIN_PASSWORD": ServiceKey("Admin web của Centrifugo", ("centrifugo",)),
    "CENTRIFUGO_ADMIN_SECRET": ServiceKey(
        "Khóa ký phiên của Admin web của Centrifugo", ("centrifugo",)
    ),
    "CENTRIFUGO_DB_PASSWORD": ServiceKey(
        "Centrifugo đăng nhập PostgreSQL", ("postgres", "centrifugo")
    ),
    "CENTRIFUGO_SUBSCRIPTION_KEY": ServiceKey(
        "Khóa ký quyền vào kênh của Centrifugo", ("centrifugo", "core")
    ),
    "GRAFANA_CLIENT_SECRET": ServiceKey(
        "Grafana đăng nhập người dùng qua Keycloak", ("keycloak", "grafana")
    ),
}


class Holders(NamedTuple):
    keycloak: Keycloak
    operaton_url: str


def new_password() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def client_secret(client: str) -> Callable[[Holders, str, str], None]:
    def change(holders: Holders, old: str, new: str) -> None:
        found = holders.keycloak.call("GET", f"/clients?clientId={client}")
        if found:
            holders.keycloak.call("PUT", f"/clients/{found[0]['id']}", found[0] | {"secret": new})

    return change


def master(keycloak: Keycloak, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    payload = None if body is None else json.dumps(body).encode()
    reply = keycloak.send(method, f"{MASTER}{path}", payload, body and "application/json")
    if reply.status >= 300:
        raise ApplyError(explained(f"Keycloak trả về mã {reply.status}", reply.data))
    return reply.data


def admin_password(holders: Holders, old: str, new: str) -> None:
    keycloak = holders.keycloak
    keycloak.password = old
    keycloak.log_in()
    found = master(keycloak, "GET", f"/users?exact=true&username={keycloak.username}")
    if not found:
        raise ApplyError(NO_ADMIN)
    body = {"type": "password", "temporary": False, "value": new}
    master(keycloak, "PUT", f"/users/{found[0]['id']}/reset-password", body)
    keycloak.password = new
    keycloak.token = None


def operaton_password(holders: Holders, old: str, new: str) -> None:
    body = {"password": new, "authenticatedUserPassword": old}
    try:
        operaton = Operaton(holders.operaton_url, old)
        status, data = operaton.call("PUT", f"/user/{USER}/credentials", body)
        if status >= 300:
            raise OperatonError(status, str(data))
    except (OperatonError, OperatonUnavailableError) as error:
        raise ApplyError(f"Không đổi được mật khẩu ở Operaton: {error}") from error


# Đổi ở nơi giữ mật khẩu trước, tài khoản admin của Keycloak đổi sau cùng trong nhóm này
CHANGES: dict[str, Callable[[Holders, str, str], None]] = {
    "OPERATON_CLIENT_SECRET": client_secret("operaton"),
    "GRAFANA_CLIENT_SECRET": client_secret("grafana"),
    "CORE_OPERATON_PASSWORD": operaton_password,
    "KEYCLOAK_ADMIN_PASSWORD": admin_password,
}


def ordered(names: Iterable[str]) -> list[str]:
    wanted = set(names)
    return [name for name in dict.fromkeys([*CHANGES, *KEYS]) if name in wanted]


def undo(
    names: list[str], holders: Holders, old: dict[str, str], fresh: dict[str, str], say: Say
) -> None:
    for name in reversed(names):
        try:
            CHANGES[name](holders, fresh[name], old[name])
        except ApplyError as error:
            say(NOT_UNDONE.format(name=name, error=error))


def rotate(
    names: Iterable[str], vault: OpenBao, holders: Holders, say: Say
) -> list[tuple[str, int]]:
    chosen = ordered(names)
    old = {}
    for name in chosen:
        try:
            stored = vault.read(f"{SERVICES}/{name}")
        except OpenBaoError as error:
            raise ApplyError(NO_OPENBAO.format(error=error)) from error
        if stored is None:
            raise ApplyError(NO_KEY.format(name=name))
        old[name] = stored.data[VALUE]
    fresh = {name: new_password() for name in chosen}
    changed: list[str] = []
    try:
        for name in filter(CHANGES.get, chosen):
            CHANGES[name](holders, old[name], fresh[name])
            changed.append(name)
    except ApplyError:
        undo(changed, holders, old, fresh, say)
        raise
    done: list[tuple[str, int]] = []
    for name in chosen:
        try:
            version = vault.write(f"{SERVICES}/{name}", {VALUE: fresh[name]})
        except OpenBaoError as error:
            written = {item for item, _ in done}
            undo([item for item in changed if item not in written], holders, old, fresh, say)
            refused = NOT_SAVED.format(name=name, error=error)
            if not done:
                raise ApplyError(refused) from error
            say(refused)
            break
        done.append((name, version))
        say(CHANGED.format(name=name, purpose=KEYS[name].purpose))
    services = dict.fromkeys(service for name, _ in done for service in KEYS[name].used_by)
    restarting = [service for service in services if service != "postgres"]
    say(RESTARTING.format(services=", ".join(restarting)))
    return done


async def record(done: list[tuple[str, int]], actor: Actor) -> None:
    connection = await connect()
    try:
        async with connection.transaction():
            for name, version in done:
                await connection.execute(RECORD, f"{SERVICES}/{name}", version, *actor)
            if len(done) == len(KEYS):
                await connection.execute(ALL_DONE)
    finally:
        await connection.close()


def rotate_and_record(
    names: list[str], vault: OpenBao, holders: Holders, actor: Actor, say: Say
) -> bool:
    done = rotate(names, vault, holders, say)
    asyncio.run(record(done, actor))
    return len(done) == len(set(names))
