# SPDX-License-Identifier: Apache-2.0
import os
import secrets
import string
from importlib.resources import files
from importlib.resources.abc import Traversable
from ipaddress import ip_address
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from urllib.parse import urlsplit

from saigonos import openbao

DEFAULT_HTTP_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 9080
DEFAULT_ADMIN_PORT = 9180
DEFAULT_KEYCLOAK_PORT = 9280
DEFAULT_SEAWEEDFS_PORT = 9380
DEFAULT_CENTRIFUGO_PORT = 9480
DEFAULT_MAX_FILE_SIZE = 10
LARGEST_FILE_SIZE = 100
DEFAULT_CADDY_HTTP_PORT = 80
DEFAULT_HTTPS_PORT = 443
APISIX_INTERNAL_PORTS = ("7085", "9090", "9091", "9180", "9443")
DEFAULT_APP_KEY = "SAIGONOS_DEFAULT_APP"
CADDY_PROFILE = "caddy"
MONITORING_PROFILE = "monitoring"
OPTIONAL_SERVICES = {
    CADDY_PROFILE: ("caddy",),
    MONITORING_PROFILE: (
        "socket-proxy",
        "exporter",
        "prometheus",
        "loki-probe",
        "loki",
        "alloy",
        "grafana",
    ),
}
BYTECODE_FOLDER = "__pycache__"
CODE_FOLDER = Path("core", "saigonos_core")
SHIPPED_FILE = Path(".shipped-files")
PROCESS_FOLDER = Path("config", "operaton", "processes")
APPS_FOLDER = Path("apps")
BACKUP_FOLDER = Path("backups")
OLD_KEY_FILE = Path("app-keys.env")
OWNER_KEY = "SAIGONOS_OWNER"
WORK_FOLDERS = {PROCESS_FOLDER: 0o755, APPS_FOLDER: 0o755, BACKUP_FOLDER: 0o700}
SECRET_KEYS = (
    "POSTGRES_PASSWORD",
    "KEYCLOAK_DB_PASSWORD",
    "KEYCLOAK_ADMIN_PASSWORD",
    "POSTGREST_DB_PASSWORD",
    "CORE_DB_PASSWORD",
    "CORE_DOWNLOAD_KEY",
    "APISIX_ADMIN_KEY",
    "SEAWEEDFS_ACCESS_KEY",
    "SEAWEEDFS_SECRET_KEY",
    "SEAWEEDFS_ADMIN_PASSWORD",
    "OPERATON_DB_PASSWORD",
    "OPERATON_CLIENT_SECRET",
    "CORE_OPERATON_PASSWORD",
    "CENTRIFUGO_API_KEY",
    "CENTRIFUGO_ADMIN_PASSWORD",
    "CENTRIFUGO_ADMIN_SECRET",
    "CENTRIFUGO_DB_PASSWORD",
    "CENTRIFUGO_SUBSCRIPTION_KEY",
    "GRAFANA_CLIENT_SECRET",
)
SECRET_ALPHABET = string.ascii_letters + string.digits
SECRET_LENGTH = 32
GLOB_SPECIALS = "*?\\[]{}"


class Initialized(NamedTuple):
    url: str
    listen: str
    new_secrets: int
    caddy: bool
    monitoring: bool
    default_app: str
    new_key: bool


class SettingsError(Exception):
    pass


def new_secret() -> str:
    return "".join(secrets.choice(SECRET_ALPHABET) for _ in range(SECRET_LENGTH))


def local_url(port: str) -> str:
    return "http://localhost" if port == "80" else f"http://localhost:{port}"


def listen_address(host: str, port: str) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def origin_pattern(url: str) -> str:
    return "".join(f"\\{char}" if char in GLOB_SPECIALS else char for char in url)


def read_env_lines(home: Path) -> list[str]:
    env_file = home / ".env"
    return env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []


def parse_env(lines: list[str]) -> dict[str, str]:
    pairs = (line.partition("=") for line in lines)
    return {key.strip(): value.strip() for key, separator, value in pairs if separator}


def set_value(lines: list[str], key: str, value: str) -> None:
    matches = [index for index, line in enumerate(lines) if line.partition("=")[0].strip() == key]
    if matches:
        lines[matches[-1]] = f"{key}={value}"
    else:
        lines.append(f"{key}={value}")


def read_url(home: Path) -> str:
    env = parse_env(read_env_lines(home))
    http_port = env.get("SAIGONOS_HTTP_PORT") or str(DEFAULT_HTTP_PORT)
    return env.get("SAIGONOS_URL") or local_url(http_port)


def split_profiles(value: str) -> list[str]:
    return [name.strip() for name in value.split(",") if name.strip()]


def disabled_services(home: Path) -> list[str]:
    env = parse_env(read_env_lines(home))
    if "COMPOSE_PROFILES" not in env:
        return []
    enabled = split_profiles(env["COMPOSE_PROFILES"])
    return [
        service
        for profile, services in OPTIONAL_SERVICES.items()
        if profile not in enabled
        for service in services
    ]


def check_http_port(http_port: str) -> None:
    if http_port in APISIX_INTERNAL_PORTS:
        listed = ", ".join(APISIX_INTERNAL_PORTS[:-1]) + " và " + APISIX_INTERNAL_PORTS[-1]
        raise SettingsError(
            f"Cổng HTTP {http_port} trùng với một cổng mà APISIX dùng bên trong container. "
            f"Các cổng này gồm {listed}. Hãy chọn cổng khác bằng tùy chọn --http-port."
        )


def https_port(url: str) -> str | None:
    try:
        parts = urlsplit(url)
        return str(parts.port or DEFAULT_HTTPS_PORT) if parts.scheme == "https" else None
    except ValueError:
        return None


def reachable_from_caddy(http_host: str) -> bool:
    if http_host == DEFAULT_HTTP_HOST:
        return True
    try:
        address = ip_address(http_host)
    except ValueError:
        return False
    return address.version == 4 and address.is_unspecified


def check_caddy(url: str, http_host: str, http_port: str, caddy_http_port: str) -> None:
    caddy_https_port = https_port(url)
    if caddy_https_port is None:
        raise SettingsError(
            "Caddy đang bật nên địa chỉ truy cập phải có dạng https://tên-máy. "
            "Hãy đặt địa chỉ bằng tùy chọn --url hoặc tắt Caddy bằng tùy chọn --no-caddy."
        )
    if not reachable_from_caddy(http_host):
        raise SettingsError(
            "Caddy đang bật nên cổng HTTP của API Gateway phải lắng nghe trên địa chỉ "
            f"{DEFAULT_HTTP_HOST}. Hãy đặt lại bằng tùy chọn --http-host {DEFAULT_HTTP_HOST}."
        )
    if http_port in {caddy_http_port, caddy_https_port}:
        raise SettingsError(
            f"Cổng HTTP {http_port} của API Gateway trùng với cổng mà Caddy sử dụng. "
            "Hãy chọn cổng khác bằng tùy chọn --http-port."
        )


def check_port(port: str, owner: str, option: str, used: list[tuple[str | None, str]]) -> None:
    for other, name in used:
        if port == other:
            raise SettingsError(
                f"Cổng {port} của {owner} trùng với {name}. "
                f"Hãy chọn cổng khác bằng tùy chọn {option}."
            )


def copy_tree(source: Traversable, target: Path, prefix: str = "") -> list[str]:
    copied = []
    for entry in source.iterdir():
        if entry.name == BYTECODE_FOLDER:
            continue
        path = target / entry.name
        if entry.is_dir():
            path.mkdir(exist_ok=True)
            path.chmod(0o755)
            copied += copy_tree(entry, path, f"{prefix}{entry.name}/")
        else:
            path.write_bytes(entry.read_bytes())
            path.chmod(0o644)
            copied.append(f"{prefix}{entry.name}")
    return copied


# Bản trước 1.14 chưa ghi danh sách file, khi đó chỉ dọn thư mục mã nguồn của service core
def shipped_before(home: Path) -> list[str]:
    if (home / SHIPPED_FILE).is_file():
        return (home / SHIPPED_FILE).read_text(encoding="utf-8").splitlines()
    return [path.relative_to(home).as_posix() for path in (home / CODE_FOLDER).rglob("*.*")]


def drop_old_files(home: Path, before: list[str], shipped: list[str]) -> None:
    for name in sorted(set(before) - set(shipped)):
        path = home / name
        if not path.is_file() or ".." in PurePosixPath(name).parts:
            continue
        path.unlink()
        for folder in list(path.relative_to(home).parents)[:-1]:
            if any((home / folder).iterdir()):
                break
            (home / folder).rmdir()
    (home / SHIPPED_FILE).write_text("\n".join(sorted(shipped)) + "\n", encoding="utf-8")
    (home / SHIPPED_FILE).chmod(0o644)


def write_private(path: Path, text: str) -> None:
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    temporary.touch(mode=0o600)
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def init_home(
    home: Path,
    url: str | None = None,
    http_host: str | None = None,
    http_port: int | None = None,
    admin_port: int | None = None,
    keycloak_port: int | None = None,
    seaweedfs_port: int | None = None,
    centrifugo_port: int | None = None,
    max_file_size: int | None = None,
    caddy: bool | None = None,
    monitoring: bool | None = None,
    default_app: str | None = None,
) -> Initialized:
    lines = read_env_lines(home)
    current = parse_env(lines)

    old_http_port = current.get("SAIGONOS_HTTP_PORT") or str(DEFAULT_HTTP_PORT)
    new_http_port = str(http_port or old_http_port)
    old_url = current.get("SAIGONOS_URL") or local_url(old_http_port)
    if url is None:
        url = local_url(new_http_port) if old_url == local_url(old_http_port) else old_url
    new_http_host = http_host or current.get("SAIGONOS_HTTP_HOST") or DEFAULT_HTTP_HOST
    old_admin_port = current.get("SAIGONOS_ADMIN_PORT") or DEFAULT_ADMIN_PORT
    old_keycloak_port = current.get("SAIGONOS_KEYCLOAK_PORT") or DEFAULT_KEYCLOAK_PORT
    old_seaweedfs_port = current.get("SAIGONOS_SEAWEEDFS_PORT") or DEFAULT_SEAWEEDFS_PORT
    old_centrifugo_port = current.get("SAIGONOS_CENTRIFUGO_PORT") or DEFAULT_CENTRIFUGO_PORT
    old_max_file_size = current.get("SAIGONOS_MAX_FILE_SIZE") or DEFAULT_MAX_FILE_SIZE
    values = {
        "SAIGONOS_URL": url,
        "CENTRIFUGO_ALLOWED_ORIGIN": origin_pattern(url),
        "SAIGONOS_HTTP_HOST": new_http_host,
        "SAIGONOS_HTTP_PORT": new_http_port,
        "SAIGONOS_ADMIN_PORT": str(admin_port or old_admin_port),
        "SAIGONOS_KEYCLOAK_PORT": str(keycloak_port or old_keycloak_port),
        "SAIGONOS_SEAWEEDFS_PORT": str(seaweedfs_port or old_seaweedfs_port),
        "SAIGONOS_CENTRIFUGO_PORT": str(centrifugo_port or old_centrifugo_port),
        "SAIGONOS_MAX_FILE_SIZE": str(max_file_size or old_max_file_size),
        OWNER_KEY: f"{os.getuid()}:{os.getgid()}",
    }
    missing = [key for key in SECRET_KEYS if not current.get(key)]
    for key in SECRET_KEYS:
        values[key] = new_secret() if key in missing else current[key]
    if default_app is not None:
        values[DEFAULT_APP_KEY] = default_app

    check_http_port(new_http_port)
    profiles = split_profiles(current.get("COMPOSE_PROFILES", ""))
    for profile, wanted in ((CADDY_PROFILE, caddy), (MONITORING_PROFILE, monitoring)):
        if wanted is None or wanted == (profile in profiles):
            continue
        if wanted:
            profiles.append(profile)
        else:
            profiles.remove(profile)
        values["COMPOSE_PROFILES"] = ",".join(profiles)
    used = [
        (new_http_port, "cổng HTTP của API Gateway"),
        (values["SAIGONOS_ADMIN_PORT"], "cổng quản trị của APISIX"),
    ]
    if CADDY_PROFILE in profiles:
        caddy_http_port = current.get("CADDY_HTTP_PORT") or str(DEFAULT_CADDY_HTTP_PORT)
        check_caddy(url, new_http_host, new_http_port, caddy_http_port)
        used.append((caddy_http_port, "cổng HTTP của Caddy"))
        used.append((https_port(url), "cổng HTTPS của Caddy"))
    check_port(values["SAIGONOS_KEYCLOAK_PORT"], "Keycloak", "--keycloak-port", used)
    used.append((values["SAIGONOS_KEYCLOAK_PORT"], "cổng của Keycloak"))
    check_port(values["SAIGONOS_SEAWEEDFS_PORT"], "SeaweedFS", "--seaweedfs-port", used)
    used.append((values["SAIGONOS_SEAWEEDFS_PORT"], "cổng của SeaweedFS"))
    check_port(values["SAIGONOS_CENTRIFUGO_PORT"], "Centrifugo", "--centrifugo-port", used)

    try:
        unseal_key = openbao.check_key(home / openbao.UNSEAL_KEY, current.get(openbao.KEY_ID))
    except openbao.UnsealKeyError as error:
        raise SettingsError(str(error)) from error
    home.mkdir(parents=True, exist_ok=True)
    values[openbao.KEY_ID] = openbao.prepare(home, current.get(openbao.KEY_ID))
    for key, value in values.items():
        if current.get(key) != value:
            set_value(lines, key, value)
    write_private(home / ".env", "\n".join(lines) + "\n")

    (home / OLD_KEY_FILE).unlink(missing_ok=True)
    before = shipped_before(home)
    drop_old_files(home, before, copy_tree(files("saigonos").joinpath("stack"), home))
    for folder, mode in WORK_FOLDERS.items():
        (home / folder).mkdir(exist_ok=True)
        (home / folder).chmod(mode)
    listen = listen_address(new_http_host, new_http_port)
    return Initialized(
        url=url,
        listen=listen,
        new_secrets=len(missing),
        caddy=CADDY_PROFILE in profiles,
        monitoring=MONITORING_PROFILE in profiles,
        default_app=values.get(DEFAULT_APP_KEY, current.get(DEFAULT_APP_KEY, "")),
        new_key=unseal_key is None,
    )
