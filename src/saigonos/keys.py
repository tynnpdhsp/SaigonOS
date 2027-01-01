# SPDX-License-Identifier: Apache-2.0
import json
import re
from pathlib import Path
from typing import Any, NamedTuple

from saigonos import compose, openbao
from saigonos.apps import AppFolderError, app_folders, read_manifest
from saigonos.home import APPS_FOLDER, parse_env, read_env_lines, set_value, write_private

# Lệnh chạy bằng exec không có mật khẩu của tiến trình chính nên nạp lại qua run.sh
EXEC = ("exec", "-T", "-e", "KEYS_ON_CHANGE=")
LOAD_KEYS = ("sh", "/saigonos/run.sh")
IN_CORE = (*EXEC, "core", *LOAD_KEYS)
IN_POSTGRES = (*EXEC, "postgres", *LOAD_KEYS)
BEFORE_CORE = ("run", "--rm", "-T", "core")
KEYSTORE = ("python", "-m", "saigonos_core.keystore")
SETUP = ("run", "--rm", "-T", "secrets")
SERVICE_KEYS = {
    "POSTGRES_PASSWORD": "Tài khoản quản trị postgres của PostgreSQL",
    "KEYCLOAK_DB_PASSWORD": "Keycloak đăng nhập PostgreSQL",
    "KEYCLOAK_ADMIN_PASSWORD": "Tài khoản admin của realm master trong Keycloak",
    "POSTGREST_DB_PASSWORD": "PostgREST đăng nhập PostgreSQL",
    "CORE_DB_PASSWORD": "Service core đăng nhập PostgreSQL",
    "CORE_DOWNLOAD_KEY": "Khóa ký đường dẫn tải file",
    "APISIX_ADMIN_KEY": "Khóa của Admin API của APISIX",
    "SEAWEEDFS_ACCESS_KEY": "Mã truy cập kho file SeaweedFS",
    "SEAWEEDFS_SECRET_KEY": "Khóa bí mật của kho file SeaweedFS",
    "SEAWEEDFS_ADMIN_PASSWORD": "Tài khoản admin của Admin UI của SeaweedFS",
    "OPERATON_DB_PASSWORD": "Operaton đăng nhập PostgreSQL",
    "OPERATON_CLIENT_SECRET": "Operaton đăng nhập người dùng qua Keycloak",
    "CORE_OPERATON_PASSWORD": "Service core gọi REST API của Operaton",
    "CENTRIFUGO_API_KEY": "Khóa của API của Centrifugo",
    "CENTRIFUGO_ADMIN_PASSWORD": "Admin web của Centrifugo",
    "CENTRIFUGO_ADMIN_SECRET": "Khóa ký phiên của Admin web của Centrifugo",
    "CENTRIFUGO_DB_PASSWORD": "Centrifugo đăng nhập PostgreSQL",
    "CENTRIFUGO_SUBSCRIPTION_KEY": "Khóa ký quyền vào kênh của Centrifugo",
    "GRAFANA_CLIENT_SECRET": "Grafana đăng nhập người dùng qua Keycloak",
}
CHANNEL_SETTINGS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "TELEGRAM_TOPIC_ID",
    "TELEGRAM_RECEIVE",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_SECURITY",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "SMTP_FROM_NAME",
)
QUOTED = re.compile(r"""'([^']*)'|"((?:\\.|[^"\\])*)\"""")
COMMENT = re.compile(r"\s+#")
ESCAPED = re.compile(r"\\(.)")
ESCAPES = {"n": "\n", "r": "\r", "t": "\t"}
KEY = re.compile(r"[A-Z][A-Z0-9_]*")
RESERVED_PREFIXES = (
    "APISIX_",
    "CADDY_",
    "CENTRIFUGO_",
    "COMPOSE_",
    "CORE_",
    "GRAFANA_",
    "KEYCLOAK_",
    "OPENBAO_",
    "OPERATON_",
    "POSTGREST_",
    "POSTGRES_",
    "SAIGONOS_",
    "SEAWEEDFS_",
    "SMTP_",
    "TELEGRAM_",
)


class DeclaredKey(NamedTuple):
    app: str
    service: str
    key: str


class Moved(NamedTuple):
    saved: list[str]
    problems: list[str]


def allowed(app: str, key: str) -> bool:
    prefix = app.upper().replace("-", "_") + "_"
    return (
        KEY.fullmatch(key) is not None
        and key.startswith(prefix)
        and key != prefix
        and not key.startswith(RESERVED_PREFIXES)
    )


def declared_keys(apps: Path) -> list[DeclaredKey]:
    found = []
    for folder in app_folders(apps):
        try:
            manifest = read_manifest(folder)
        except (OSError, ValueError, AppFolderError):
            continue
        services = manifest.get("services")
        if manifest.get("name") != folder.name or not isinstance(services, list):
            continue
        for service in services:
            name = service.get("name") if isinstance(service, dict) else None
            key = service.get("key") if isinstance(service, dict) else None
            if isinstance(name, str) and isinstance(key, str) and allowed(folder.name, key):
                found.append(DeclaredKey(folder.name, name, key))
    return found


# Đọc giá trị theo cách Docker Compose đọc file .env
def env_value(raw: str) -> str:
    text = raw.strip()
    quoted = QUOTED.match(text)
    if quoted is None:
        return COMMENT.split(text, maxsplit=1)[0]
    if quoted[1] is not None:
        return quoted[1]
    return ESCAPED.sub(lambda match: ESCAPES.get(match[1], match[1]), quoted[2])


def read_values(home: Path) -> dict[str, str]:
    return {name: env_value(raw) for name, raw in parse_env(read_env_lines(home)).items()}


def waiting(home: Path) -> dict[str, Any]:
    env = read_values(home)
    keys = {
        (item.app, item.key): {"app": item.app, "key": item.key, "value": env[item.key]}
        for item in declared_keys(home / APPS_FOLDER)
        if env.get(item.key)
    }
    settings = {name: env[name] for name in CHANNEL_SETTINGS if env.get(name)}
    return {"keys": list(keys.values()), "settings": settings}


def drop_lines(home: Path, moved: dict[str, str]) -> None:
    current = read_values(home)
    done = {name for name, value in moved.items() if current.get(name) == value}
    kept = [
        line
        for line in read_env_lines(home)
        if "=" not in line or line.partition("=")[0].strip() not in done
    ]
    write_private(home / ".env", "\n".join(kept) + "\n")


# Docker Compose in cả các bước build image ra stdout trước kết quả của lệnh
def last_line(output: str) -> dict[str, Any]:
    answer = json.loads((output.strip().splitlines() or [""])[-1])
    if not isinstance(answer, dict):
        raise ValueError("service core trả lời không đúng dạng")
    return answer


def move_keys(home: Path, where: tuple[str, ...] = IN_CORE) -> Moved:
    found = waiting(home)
    if not found["keys"] and not found["settings"]:
        return Moved([], [])
    answer = last_line(compose.ask(home, json.dumps(found), *where, *KEYSTORE, "import"))
    values = found["settings"] | {item["key"]: item["value"] for item in found["keys"]}
    moved = {name: values[name] for name in answer["saved"]}
    if moved:
        drop_lines(home, moved)
    return Moved(list(moved), answer["problems"])


def overview(home: Path) -> dict[str, Any] | None:
    try:
        answer = json.loads(compose.capture(home, *IN_CORE, *KEYSTORE, "status"))
    except (compose.ComposeError, ValueError):
        return None
    return answer if isinstance(answer, dict) else None


def forget_keys(home: Path, app: str) -> None:
    compose.capture(home, *IN_CORE, *KEYSTORE, "forget", app)


def service_keys_in_env(home: Path) -> dict[str, str]:
    env = read_values(home)
    return {name: env[name] for name in SERVICE_KEYS if env.get(name)}


def move_service_keys(home: Path) -> list[str]:
    found = service_keys_in_env(home)
    if found:
        lines = "".join(f"{name}={value}\n" for name, value in found.items())
        compose.ask(home, lines, *SETUP, "import")
        drop_lines(home, found)
    return list(found)


def show_key(home: Path, name: str) -> str:
    return compose.capture(home, *SETUP[:-1], "--no-deps", SETUP[-1], "show", name).strip()


def set_role_passwords(home: Path) -> None:
    compose.capture(home, *IN_POSTGRES, "sh", "/config/passwords.sh")


# Keycloak và Operaton giữ mật khẩu trong cơ sở dữ liệu nên phải đặt lại khi OpenBao có giá trị khác
def reset_holders(home: Path) -> None:
    compose.capture(home, "up", "-d", "--wait", "postgres")
    compose.capture(home, *IN_POSTGRES, "sh", "/config/reset-passwords.sh")
    account = f"saigonos-{read_values(home)[openbao.KEY_ID]}"
    compose.capture(
        home,
        *("run", "--rm", "-T", "-e", "KEYS_ON_CHANGE=", "keycloak"),
        *("bootstrap-admin", "user", "--optimized", "--no-prompt", f"--username={account}"),
        *("--password:env", "KC_BOOTSTRAP_ADMIN_PASSWORD"),
    )


def new_openbao(home: Path) -> None:
    (home / openbao.UNSEAL_KEY).unlink(missing_ok=True)
    lines = read_env_lines(home)
    set_value(lines, openbao.KEY_ID, openbao.prepare(home, None))
    write_private(home / ".env", "\n".join(lines) + "\n")
    compose.remove_volumes(home, "openbao-data")
