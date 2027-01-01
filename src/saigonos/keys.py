# SPDX-License-Identifier: Apache-2.0
import json
import re
from pathlib import Path
from typing import Any, NamedTuple

from saigonos import compose
from saigonos.apps import AppFolderError, app_folders, read_manifest
from saigonos.home import APPS_FOLDER, parse_env, read_env_lines, write_private

IN_CORE = ("exec", "-T", "core")
BEFORE_CORE = ("run", "--rm", "-T", "core")
KEYSTORE = ("python", "-m", "saigonos_core.keystore")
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
