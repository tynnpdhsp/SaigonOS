# SPDX-License-Identifier: Apache-2.0
import base64
import hashlib
import json
import secrets
import ssl
import time
from collections.abc import Callable
from functools import partial
from http.client import HTTPConnection, HTTPException, HTTPMessage, HTTPSConnection
from ipaddress import ip_network
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import parse_qs, urlsplit

from saigonos import compose
from saigonos.apps import NAME, AppFolderError, app_folders, has_pages, read_manifest
from saigonos.audit import PSQL
from saigonos.home import APPS_FOLDER, DEFAULT_APP_KEY, parse_env, read_env_lines
from saigonos.keys import declared_keys, overview, service_keys_in_env, waiting

REALM_PATH = "/auth/realms/saigonos"
TOKEN_PATH = f"{REALM_PATH}/protocol/openid-connect/token"
DISCOVERY_PATH = f"{REALM_PATH}/.well-known/openid-configuration"
API_PATH = "/api/"
CORE_HEALTH_PATH = "/core/health"
CORE_USER_PATH = "/core/me"
CONSOLE_PATH = "/console/"
CONSOLE_API_PATH = "/console/api/apps"
PORTAL_PATH = "/portal/"
AUTHORIZATION_PATH = f"{REALM_PATH}/protocol/openid-connect/auth"
OPERATON_LOGIN_PATH = "/operaton/oauth2/authorization/operaton"
OPERATON_CALLBACK_PATH = "/operaton/login/oauth2/code/operaton"
OPERATON_REST_PATH = "/operaton/engine-rest/version"
REALTIME_PATH = "/realtime/connection/websocket"
REALTIME_API_PATH = "/realtime/api"
WAF_PROBE_PATH = "/api/?kiem_tra=%3Cscript%3Ealert(1)%3C%2Fscript%3E"
WAF_CODE = "SGN04"
APP_RULES_CODE = "SGN03"
WAF_NAME = "Tường lửa"
WAF_MODES = ("block", "detect")
WEBSOCKET_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
INVALID_AUTHORIZATION = {"Authorization": "Bearer khong-hop-le"}
CADDY = "caddy"
GRAFANA = "grafana"
PROMETHEUS = "prometheus"
GRAFANA_HEALTH_PATH = "/grafana/api/health"
TARGETS_URL = "http://127.0.0.1:9090/api/v1/targets?state=active"
TARGETS_WAIT = 30
TARGETS_POLL = 2
MONITORING_NAME = "Giám sát"
NETWORKS_NAME = "Dải mạng của service bên ngoài"
DEFAULT_APP_NAME = "Địa chỉ gốc"
PORTAL_NAME = "Trang cổng"
LAKE_NAME = "Hồ dữ liệu"
LAKE_PROBE = ("exec", "-T", "core", "python", "-c", "import duckdb")
ILLEGAL_INSTRUCTION = 132
KEYS_NAME = "Khóa trong OpenBao"
EMAIL_NAME = "Email"
TELEGRAM_NAME = "Bot Telegram"
TELEGRAM_STALE = 120
TELEGRAM_STATE = (
    "SELECT json_build_object('status', status, 'error', error, "
    "'age', floor(extract(epoch FROM now() - checked_at))::bigint) "
    "FROM core.telegram_receiver"
)
CPU_INFO = Path("/proc/cpuinfo")
CADDY_ROOT_CERTIFICATE = "/data/caddy/pki/authorities/local/root.crt"
TIMEOUT = 5
STOPPED_STATES = {
    "created": "đã tạo nhưng chưa chạy",
    "restarting": "đang khởi động lại",
    "paused": "đang tạm dừng",
}


class Check(NamedTuple):
    name: str
    ok: bool
    detail: str


class Reply(NamedTuple):
    status: int
    body: bytes
    headers: HTTPMessage


def service_state(service: dict[str, Any], container: dict[str, Any] | None) -> tuple[bool, str]:
    if container is None:
        return False, "chưa được tạo"
    state = container.get("State")
    health = container.get("Health")
    exit_code = container.get("ExitCode")
    if service.get("restart", "no") == "no":
        if state == "exited":
            done = exit_code == 0
            return done, "đã chạy xong" if done else f"kết thúc với mã lỗi {exit_code}"
        return False, "chưa chạy xong"
    if state == "exited":
        return False, f"đã dừng với mã thoát {exit_code}"
    if state != "running":
        return False, STOPPED_STATES.get(state, f"không chạy, trạng thái {state}")
    if health == "starting":
        return False, "đang khởi động"
    if health == "unhealthy":
        return False, "healthcheck báo lỗi"
    return True, "đang chạy"


def service_checks(home: Path) -> list[Check]:
    services = json.loads(compose.capture(home, "config", "--format", "json"))["services"]
    containers = compose.containers(home)
    return [
        Check(name, *service_state(service, containers.get(name)))
        for name, service in services.items()
    ]


def caddy_root_certificate(home: Path) -> str | None:
    try:
        return compose.capture(home, "exec", "-T", CADDY, "cat", CADDY_ROOT_CERTIFICATE) or None
    except compose.ComposeError:
        return None


def fetch(url: str, certificate: str | None = None, headers: dict[str, str] | None = None) -> Reply:
    parts = urlsplit(url)
    connection: HTTPConnection
    if parts.scheme == "https":
        context = ssl.create_default_context()
        if certificate:
            context.load_verify_locations(cadata=certificate)
        connection = HTTPSConnection(parts.netloc, timeout=TIMEOUT, context=context)
    else:
        connection = HTTPConnection(parts.netloc, timeout=TIMEOUT)
    target = f"{parts.path}?{parts.query}" if parts.query else parts.path
    try:
        connection.request("GET", target, headers=headers or {})
        response = connection.getresponse()
        return Reply(response.status, response.read(), response.headers)
    finally:
        connection.close()


def login_state(url: str, status: int, body: bytes) -> tuple[bool, str]:
    if status != 200:
        return False, f"Keycloak trả về mã {status}"
    try:
        discovery = json.loads(body)
        issuer, token_endpoint = discovery.get("issuer"), discovery.get("token_endpoint")
    except (ValueError, AttributeError):
        issuer = token_endpoint = None
    if issuer != f"{url}{REALM_PATH}":
        return False, f"Keycloak dùng địa chỉ {issuer}, khác với SAIGONOS_URL trong file .env"
    if token_endpoint != f"{url}{TOKEN_PATH}":
        seen = str(token_endpoint).removesuffix(TOKEN_PATH)
        return False, (
            f"Keycloak nhận lời gọi qua địa chỉ {seen}, khác với SAIGONOS_URL trong file .env. "
            "Hãy kiểm tra header X-Forwarded-Proto, X-Forwarded-Host và X-Forwarded-Port "
            "của reverse proxy"
        )
    return True, f"Keycloak trả lời tại {url}/auth"


def api_state(anonymous: int, invalid: int) -> tuple[bool, str]:
    if anonymous != 200:
        return False, f"lời gọi không có access token nhận mã {anonymous}, đúng ra là 200"
    if invalid != 401:
        return False, f"lời gọi có access token không hợp lệ nhận mã {invalid}, đúng ra là 401"
    return True, "PostgREST trả lời, access token không hợp lệ bị từ chối"


def core_state(health: int, invalid: int) -> tuple[bool, str]:
    if health != 200:
        return False, f"lời gọi {CORE_HEALTH_PATH} nhận mã {health}, đúng ra là 200"
    if invalid != 401:
        return False, f"lời gọi có access token không hợp lệ nhận mã {invalid}, đúng ra là 401"
    return True, "service core trả lời, access token không hợp lệ bị từ chối"


def console_state(page: int, api: int) -> tuple[bool, str]:
    if page != 200:
        return False, f"lời gọi {CONSOLE_PATH} nhận mã {page}, đúng ra là 200"
    if api != 401:
        return False, f"lời gọi API không có access token nhận mã {api}, đúng ra là 401"
    return True, f"trang quản trị trả lời tại {CONSOLE_PATH}, API đòi đăng nhập"


def operaton_state(url: str, status: int, location: str | None, rest: int) -> tuple[bool, str]:
    if status != 302:
        return False, f"lời gọi {OPERATON_LOGIN_PATH} nhận mã {status}, đúng ra là 302"
    if not location:
        return False, "Operaton không cho biết địa chỉ của trang đăng nhập"
    parts = urlsplit(location)
    target = f"{parts.scheme}://{parts.netloc}{parts.path}"
    if target != f"{url}{AUTHORIZATION_PATH}":
        return (
            False,
            f"Operaton chuyển người dùng tới {target}, không phải trang đăng nhập của Keycloak",
        )
    redirect = parse_qs(parts.query).get("redirect_uri", [""])[0]
    if redirect != f"{url}{OPERATON_CALLBACK_PATH}":
        seen = redirect.removesuffix(OPERATON_CALLBACK_PATH)
        return False, (
            f"Operaton nhận lời gọi qua địa chỉ {seen}, khác với SAIGONOS_URL trong file .env. "
            "Hãy kiểm tra header X-Forwarded-Proto, X-Forwarded-Host và X-Forwarded-Port "
            "của reverse proxy"
        )
    if rest != 404:
        return False, f"REST của Operaton nhận mã {rest} qua API Gateway, đúng ra là 404"
    return True, "Operaton chuyển tới trang đăng nhập, REST của Operaton bị chặn"


def realtime_state(url: str, status: int, accepted: bool, api: int) -> tuple[bool, str]:
    if status == 400:
        return False, (
            "Centrifugo không nhận được yêu cầu kết nối WebSocket. "
            "Hãy kiểm tra header Upgrade và Connection của reverse proxy"
        )
    if status == 403:
        return False, (
            f"Centrifugo từ chối kết nối từ trang {url}. "
            "Hãy chạy lệnh saigonos init rồi saigonos up để Centrifugo nhận địa chỉ này"
        )
    if status != 101:
        return False, f"lời gọi {REALTIME_PATH} nhận mã {status}, đúng ra là 101"
    if not accepted:
        return False, "API Gateway không trả lời đúng giao thức WebSocket"
    if api != 404:
        return False, f"API của Centrifugo nhận mã {api} qua API Gateway, đúng ra là 404"
    return True, "Centrifugo nhận kết nối WebSocket, API của Centrifugo bị chặn"


def waf_state(mode: str, status: int, body: bytes) -> tuple[bool, str]:
    if mode not in WAF_MODES:
        return False, f"SAIGONOS_WAF_MODE trong file .env là {mode}, chỉ dùng block hoặc detect"
    try:
        code = json.loads(body).get("code")
    except (ValueError, AttributeError):
        code = None
    blocked = status == 403 and code == WAF_CODE
    if mode == "detect" and blocked:
        return False, "SAIGONOS_WAF_MODE là detect nhưng lời gọi vẫn bị chặn. Hãy chạy saigonos up"
    if mode == "detect":
        return True, "chế độ chỉ ghi log, lời gọi có dấu hiệu tấn công không bị chặn"
    if not blocked:
        return False, (
            f"lời gọi có dấu hiệu tấn công nhận mã {status}, đúng ra là 403 với mã {WAF_CODE}"
        )
    return True, "API Gateway chặn lời gọi có dấu hiệu tấn công"


def websocket_accept(key: str) -> str:
    digest = hashlib.sha1(f"{key}{WEBSOCKET_GUID}".encode(), usedforsecurity=False).digest()
    return base64.b64encode(digest).decode()


def login_check(url: str, certificate: str | None) -> tuple[bool, str]:
    reply = fetch(f"{url}{DISCOVERY_PATH}", certificate)
    return login_state(url, reply.status, reply.body)


def api_check(url: str, certificate: str | None) -> tuple[bool, str]:
    anonymous = fetch(f"{url}{API_PATH}", certificate)
    invalid = fetch(f"{url}{API_PATH}", certificate, INVALID_AUTHORIZATION)
    return api_state(anonymous.status, invalid.status)


def core_check(url: str, certificate: str | None) -> tuple[bool, str]:
    health = fetch(f"{url}{CORE_HEALTH_PATH}", certificate)
    invalid = fetch(f"{url}{CORE_USER_PATH}", certificate, INVALID_AUTHORIZATION)
    return core_state(health.status, invalid.status)


def console_check(url: str, certificate: str | None) -> tuple[bool, str]:
    page = fetch(f"{url}{CONSOLE_PATH}", certificate)
    api = fetch(f"{url}{CONSOLE_API_PATH}", certificate)
    return console_state(page.status, api.status)


def operaton_check(url: str, certificate: str | None) -> tuple[bool, str]:
    login = fetch(f"{url}{OPERATON_LOGIN_PATH}", certificate)
    rest = fetch(f"{url}{OPERATON_REST_PATH}", certificate)
    return operaton_state(url, login.status, login.headers.get("Location"), rest.status)


def realtime_check(url: str, certificate: str | None) -> tuple[bool, str]:
    key = base64.b64encode(secrets.token_bytes(16)).decode()
    headers = {
        "Upgrade": "websocket",
        "Connection": "Upgrade",
        "Sec-WebSocket-Key": key,
        "Sec-WebSocket-Version": "13",
        "Origin": url,
    }
    handshake = fetch(f"{url}{REALTIME_PATH}", certificate, headers)
    accepted = handshake.headers.get("Sec-WebSocket-Accept") == websocket_accept(key)
    api = fetch(f"{url}{REALTIME_API_PATH}", certificate)
    return realtime_state(url, handshake.status, accepted, api.status)


PROBES = (
    ("Đăng nhập", login_check),
    ("API", api_check),
    ("Core API", core_check),
    ("Console", console_check),
    ("Operaton", operaton_check),
    ("Centrifugo", realtime_check),
)


def waf_check(url: str, certificate: str | None, mode: str) -> tuple[bool, str]:
    reply = fetch(f"{url}{WAF_PROBE_PATH}", certificate)
    return waf_state(mode, reply.status, reply.body)


def gateway_checks(
    url: str, certificate: str | None = None, waf_mode: str = "block"
) -> list[Check]:
    checks = []
    for name, probe in [*PROBES, (WAF_NAME, partial(waf_check, mode=waf_mode))]:
        try:
            checks.append(Check(name, *probe(url, certificate)))
        except (OSError, HTTPException) as error:
            checks.append(Check(name, False, f"không kết nối được tới {url}: {error}"))
    return checks


def prometheus_targets(home: Path) -> list[dict[str, Any]] | None:
    try:
        output = compose.capture(
            home, "exec", "-T", PROMETHEUS, "wget", "-q", "-O", "-", TARGETS_URL
        )
        targets = json.loads(output)["data"]["activeTargets"]
    except (compose.ComposeError, ValueError, KeyError, TypeError):
        return None
    return targets if isinstance(targets, list) else None


def first_scrape_done(targets: list[dict[str, Any]] | None) -> bool:
    if targets is None:
        return True
    return bool(targets) and all(target.get("health") != "unknown" for target in targets)


def settled_targets(home: Path) -> list[dict[str, Any]] | None:
    deadline = time.monotonic() + TARGETS_WAIT
    targets = prometheus_targets(home)
    while not first_scrape_done(targets) and time.monotonic() < deadline:
        time.sleep(TARGETS_POLL)
        targets = prometheus_targets(home)
    return targets


def jobs(targets: list[dict[str, Any]], wanted: Callable[[Any], bool]) -> str:
    return ", ".join(
        sorted(
            str(target.get("labels", {}).get("job"))
            for target in targets
            if wanted(target.get("health"))
        )
    )


def monitoring_state(
    status: int, body: bytes, targets: list[dict[str, Any]] | None
) -> tuple[bool, str]:
    try:
        database = json.loads(body).get("database")
    except (ValueError, AttributeError):
        database = None
    if status != 200 or database != "ok":
        return False, f"lời gọi {GRAFANA_HEALTH_PATH} nhận mã {status}, đúng ra là 200"
    if targets is None:
        return False, "không đọc được danh sách target của Prometheus"
    if not targets:
        return False, "Prometheus chưa có target nào"
    if down := jobs(targets, lambda health: health == "down"):
        return False, f"Prometheus không đọc được metrics của {down}"
    if waiting := jobs(targets, lambda health: health != "up"):
        return False, f"Prometheus chưa đọc lần nào metrics của {waiting}"
    return True, f"Grafana trả lời tại /grafana/, Prometheus đọc metrics của {len(targets)} target"


def monitoring_check(home: Path, url: str, certificate: str | None) -> Check:
    try:
        reply = fetch(f"{url}{GRAFANA_HEALTH_PATH}", certificate)
    except (OSError, HTTPException) as error:
        return Check(MONITORING_NAME, False, f"không kết nối được tới {url}: {error}")
    return Check(
        MONITORING_NAME, *monitoring_state(reply.status, reply.body, settled_targets(home))
    )


def error_code(body: bytes) -> str | None:
    try:
        code = json.loads(body).get("code")
    except (ValueError, AttributeError):
        return None
    return code if isinstance(code, str) else None


def app_state(name: str, api: int, page: int | None, code: str | None = None) -> tuple[bool, str]:
    api_path, page_path = f"/apps/{name}/api/", f"/apps/{name}/"
    guarded = api in (401, 403) and code == APP_RULES_CODE
    if api != 200 and not guarded:
        return False, f"lời gọi {api_path} nhận mã {api}, đúng ra là 200"
    if page is not None and page != 200:
        return False, f"lời gọi {page_path} nhận mã {page}, đúng ra là 200"
    if guarded:
        where = page_path if page is not None else api_path
        return True, f"ứng dụng trả lời tại {where}, API đòi đăng nhập theo luật truy cập"
    if page is None:
        return True, f"API của ứng dụng trả lời tại {api_path}"
    return True, f"API và giao diện của ứng dụng trả lời tại {page_path}"


def app_checks(home: Path, url: str, certificate: str | None = None) -> list[Check]:
    checks = []
    for folder in app_folders(home / APPS_FOLDER):
        name = f"Ứng dụng {folder.name}"
        try:
            manifest = read_manifest(folder)
        except (OSError, ValueError, AppFolderError):
            checks.append(Check(name, False, "không đọc được bản khai báo trong thư mục apps"))
            continue
        try:
            reply = fetch(f"{url}/apps/{folder.name}/api/", certificate)
            page = None
            if has_pages(manifest):
                page = fetch(f"{url}/apps/{folder.name}/", certificate).status
        except (OSError, HTTPException) as error:
            checks.append(Check(name, False, f"không kết nối được tới {url}: {error}"))
            continue
        code = error_code(reply.body)
        checks.append(Check(name, *app_state(folder.name, reply.status, page, code)))
    return checks


def root_state(name: str, page: str, status: int, location: str | None) -> tuple[bool, str]:
    if status == 302 and location == page:
        return True, f"địa chỉ gốc chuyển tới {name} tại {page}"
    return False, f"địa chỉ gốc nhận mã {status}, đúng ra là 302 tới {page}. Hãy chạy saigonos up"


def default_app_problem(home: Path, name: str) -> str | None:
    if not NAME.fullmatch(name):
        return f"{DEFAULT_APP_KEY} có giá trị không phải tên ứng dụng: {name}"
    folders = {folder.name: folder for folder in app_folders(home / APPS_FOLDER)}
    if name not in folders:
        return f"ứng dụng mặc định {name} chưa được cài đặt"
    try:
        pages = has_pages(read_manifest(folders[name]))
    except (OSError, ValueError, AppFolderError):
        return f"không đọc được bản khai báo của ứng dụng mặc định {name}"
    return None if pages else f"ứng dụng mặc định {name} không có giao diện"


def portal_state(url: str, certificate: str | None) -> tuple[bool, str]:
    status = fetch(f"{url}{PORTAL_PATH}", certificate).status
    if status != 200:
        return False, f"lời gọi {PORTAL_PATH} nhận mã {status}, đúng ra là 200"
    reply = fetch(f"{url}/", certificate)
    return root_state("trang cổng", PORTAL_PATH, reply.status, reply.headers.get("Location"))


def default_app_state(name: str, url: str, certificate: str | None) -> tuple[bool, str]:
    reply = fetch(f"{url}/", certificate)
    page = f"/apps/{name}/"
    title = f"giao diện của ứng dụng {name}"
    return root_state(title, page, reply.status, reply.headers.get("Location"))


def root_checks(home: Path, url: str, certificate: str | None = None) -> list[Check]:
    app = parse_env(read_env_lines(home)).get(DEFAULT_APP_KEY, "")
    problem = default_app_problem(home, app) if app else None
    if problem:
        return [Check(DEFAULT_APP_NAME, False, problem)]
    name = DEFAULT_APP_NAME if app else PORTAL_NAME
    try:
        if app:
            return [Check(name, *default_app_state(app, url, certificate))]
        return [Check(name, *portal_state(url, certificate))]
    except (OSError, HTTPException) as error:
        return [Check(name, False, f"không kết nối được tới {url}: {error}")]


def has_avx2(cpu_info: Path = CPU_INFO) -> bool | None:
    try:
        lines = cpu_info.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    flags = [line.split(":", 1)[1].split() for line in lines if line.startswith("flags")]
    return any("avx2" in found for found in flags) if flags else None


def lake_state(code: int, avx2: bool | None) -> tuple[bool, str]:
    if code == 0:
        return True, "thư viện DuckDB chạy được trong service core"
    if code == ILLEGAL_INSTRUCTION and avx2 is False:
        return False, "việc của hồ dữ liệu không chạy được vì CPU của máy không có tập lệnh AVX2"
    return False, (f"việc của hồ dữ liệu không chạy được, thư viện DuckDB dừng với mã thoát {code}")


def lake_checks(home: Path, services: list[Check]) -> list[Check]:
    if not any(check.name == "core" and check.ok for check in services):
        return []
    return [Check(LAKE_NAME, *lake_state(compose.exit_code(home, *LAKE_PROBE), has_avx2()))]


def telegram_state(state: dict[str, Any]) -> tuple[bool, str]:
    status, age = state.get("status"), state.get("age")
    if status == "conflict":
        return False, (
            "có nơi khác đang đọc tin của bot này hoặc bot đang có webhook. "
            "Hãy tắt việc đọc tin của bot ở các máy khác dùng chung bot"
        )
    if status == "error":
        return False, f"không đọc được tin của bot: {state.get('error')}"
    if status != "ok" or not isinstance(age, int):
        return False, "service core chưa đọc tin của bot lần nào. Hãy xem log của service core"
    if age > TELEGRAM_STALE:
        return False, (
            f"service core không đọc tin của bot từ {age // 60} phút trước. "
            "Hãy xem log của service core"
        )
    return True, "service core đang đọc tin của bot"


def channel_checks(home: Path, channels: dict[str, Any]) -> list[Check]:
    checks = [
        Check(name, False, f"cấu hình chưa đúng: {channels[path]['problem']}")
        for name, path in ((TELEGRAM_NAME, "channels/telegram"), (EMAIL_NAME, "channels/email"))
        if channels[path]["problem"]
    ]
    telegram = channels["channels/telegram"]
    if not telegram["ready"]:
        return checks
    if not telegram["receive"]:
        return [*checks, Check(TELEGRAM_NAME, True, "không đọc tin của bot theo cấu hình")]
    try:
        output = compose.capture(
            home, "exec", "-T", "postgres", *PSQL, f"--command={TELEGRAM_STATE}"
        )
        state = json.loads(output)
    except (compose.ComposeError, ValueError):
        state = None
    if not isinstance(state, dict):
        detail = "không đọc được trạng thái đọc tin của bot trong cơ sở dữ liệu"
        return [*checks, Check(TELEGRAM_NAME, False, detail)]
    return [*checks, Check(TELEGRAM_NAME, *telegram_state(state))]


def service_key_checks(home: Path, stored: dict[str, list[str]]) -> list[Check]:
    checks = []
    for item in declared_keys(home / APPS_FOLDER):
        name = f"Service {item.app}/{item.service}"
        if item.key in stored.get(item.app, []):
            checks.append(Check(name, True, "đang bật"))
        else:
            detail = f"đang tắt vì chưa có khóa {item.key}. Khóa được nhập trên console"
            checks.append(Check(name, True, detail))
    return checks


def waiting_checks(home: Path) -> list[Check]:
    found = waiting(home)
    names = [
        *service_keys_in_env(home),
        *found["settings"],
        *(item["key"] for item in found["keys"]),
    ]
    if not names:
        return []
    detail = f"{', '.join(names)} còn nằm trong file .env. Hãy chạy saigonos up"
    return [Check(KEYS_NAME, False, detail)]


def key_checks(home: Path, services: list[Check]) -> list[Check]:
    if not any(check.name == "core" and check.ok for check in services):
        return []
    stored = overview(home)
    if stored is None:
        detail = "service core không đọc được khóa trong OpenBao. Hãy xem log của service core"
        return [Check(KEYS_NAME, False, detail)]
    return [
        *waiting_checks(home),
        *channel_checks(home, stored["channels"]),
        *service_key_checks(home, stored["apps"]),
    ]


def network_checks(home: Path) -> list[Check]:
    value = parse_env(read_env_lines(home)).get("SAIGONOS_SERVICE_NETWORKS", "")
    items = value.strip("\"'").replace(",", " ").split()
    invalid, blocked = [], []
    for item in items:
        try:
            network = ip_network(item, strict=False)
        except ValueError:
            invalid.append(item)
            continue
        if network.is_loopback or network.is_link_local or network.is_multicast:
            blocked.append(item)
    if invalid:
        detail = (
            f"SAIGONOS_SERVICE_NETWORKS có giá trị không phải dải mạng: {', '.join(invalid)}. "
            "Service core bỏ qua các giá trị này"
        )
        return [Check(NETWORKS_NAME, False, detail)]
    if blocked:
        detail = (
            f"lõi không gọi tới {', '.join(blocked)} dù có trong SAIGONOS_SERVICE_NETWORKS, "
            "vì đây là dải loopback, link-local hoặc multicast"
        )
        return [Check(NETWORKS_NAME, False, detail)]
    return [Check(NETWORKS_NAME, True, f"cho gọi tới {', '.join(items)}")] if items else []


def run_checks(home: Path, url: str) -> list[Check]:
    services = service_checks(home)
    certificate = None
    if any(check.name == CADDY for check in services):
        certificate = caddy_root_certificate(home)
    waf_mode = parse_env(read_env_lines(home)).get("SAIGONOS_WAF_MODE") or "block"
    gateway = gateway_checks(url, certificate, waf_mode)
    if any(check.name == GRAFANA for check in services):
        gateway.append(monitoring_check(home, url, certificate))
    lake = lake_checks(home, services)
    keys = key_checks(home, services)
    apps = app_checks(home, url, certificate)
    root = root_checks(home, url, certificate)
    return [
        *services,
        *gateway,
        *root,
        *lake,
        *apps,
        *keys,
        *network_checks(home),
    ]
