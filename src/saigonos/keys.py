# SPDX-License-Identifier: Apache-2.0
import re
from pathlib import Path
from typing import NamedTuple

from saigonos.apps import AppFolderError, app_folders, read_manifest
from saigonos.home import APPS_FOLDER, KEY_FILE, parse_env, read_env_lines, write_private

CORE_PREFIX = "APP_KEY_"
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
EMPTY = frozenset({"", '""', "''"})


class DeclaredKey(NamedTuple):
    app: str
    service: str
    key: str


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


def is_set(value: str | None) -> bool:
    return value is not None and value not in EMPTY


def key_file_text(home: Path) -> str:
    env = parse_env(read_env_lines(home))
    keys = dict.fromkeys(item.key for item in declared_keys(home / APPS_FOLDER))
    return "".join(f"{CORE_PREFIX}{key}={env[key]}\n" for key in keys if is_set(env.get(key)))


def write_keys(home: Path) -> None:
    path = home / KEY_FILE
    text = key_file_text(home)
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return
    write_private(path, text)


def loaded_keys(home: Path) -> dict[str, str]:
    path = home / KEY_FILE
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    return {name.removeprefix(CORE_PREFIX): value for name, value in parse_env(lines).items()}
