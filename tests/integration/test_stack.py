# SPDX-License-Identifier: Apache-2.0
import base64
import hashlib
import html
import json
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import pytest

pytestmark = pytest.mark.integration

REALM_PATH = "/auth/realms/saigonos"
DISCOVERY_PATH = f"{REALM_PATH}/.well-known/openid-configuration"
TOKEN_PATH = f"{REALM_PATH}/protocol/openid-connect/token"
MASTER_DISCOVERY = "/realms/master/.well-known/openid-configuration"
MASTER_PATHS = {
    f"/auth{MASTER_DISCOVERY}": 404,
    "/auth/realms/master/account": 404,
    "/auth/admin/master/console/": 404,
    "/auth/admin/realms/master/users": 404,
    "/auth/realms/%6Daster/.well-known/openid-configuration": 404,
    "//auth/realms/master/.well-known/openid-configuration": 404,
    "/auth/realms/saigonos/../master/.well-known/openid-configuration": 404,
    "/auth/realms/master;x=1/.well-known/openid-configuration": 400,
}
CONSOLE_CLIENT = "security-admin-console"
ADMIN_CONSOLE = "/auth/admin/saigonos/console/"
ADMIN_USERS = "/admin/realms/saigonos/users?max=1"
COCKPIT = "/operaton/app/cockpit/"
OUTSIDE_REASON = "Địa chỉ IP này không được vào trang quản trị."
OTP_REASON = "Trang quản trị cần đăng nhập bằng mật khẩu và mã OTP."
LOCKED_REASON = "Admin Console đang tạm khóa để bảo trì."
LOCAL_RULE = f"""# SPDX-License-Identifier: Apache-2.0
package saigonos.admin

deny contains "{LOCKED_REASON}" if input.request.path == "{ADMIN_CONSOLE}"
"""
REFERENCES = {
    "saigonos browser forms": "pwd",
    "saigonos browser admin otp": "otp",
    "saigonos browser optional otp": "otp",
}
ENVIRONMENT = re.compile(r'<script id="environment" type="application/json">(.*?)</script>', re.S)
HTML_LANGUAGE = re.compile(r'<html[^>]*\slang="([^"]+)"')
THEME_SETTINGS = ("loginTheme", "accountTheme", "adminTheme")
WAF_BLOCKED = "Tường lửa ứng dụng web đã chặn lời gọi này vì có dấu hiệu tấn công."
WAF_TOO_BIG = "Nội dung của lời gọi lớn hơn 1 MB nên tường lửa ứng dụng web không kiểm tra được."
SQL_INJECTION = "/api/?id=1%27%20OR%201%3D1--"
ZONE = "Asia/Ho_Chi_Minh"
YEAR = 365 * 24 * 3600
SECURITY = {
    "passwordPolicy": "length(8) and upperCase(1) and lowerCase(1) and digits(1) "
    "and specialChars(1) and notUsername and forceExpiredPasswordChange(90)",
    "failureFactor": 5,
    "waitIncrementSeconds": 900,
    "maxFailureWaitSeconds": 900,
    "eventsEnabled": True,
    "eventsExpiration": YEAR,
    "adminEventsEnabled": True,
    "adminEventsDetailsEnabled": True,
}
SECURITY_LINES = [
    "Đã đặt chính sách mật khẩu cho realm saigonos",
    "Đã đặt khóa tạm 15 phút sau 5 lần đăng nhập sai cho realm saigonos",
    "Đã bật lưu sự kiện đăng nhập trong 365 ngày cho realm saigonos",
    "Đã bật lưu sự kiện quản trị trong 365 ngày cho realm saigonos",
]
FAIL_ONCE = """if mkdir /jwks/.thu 2>/dev/null; then
    exit 7
fi
rmdir /jwks/.thu
"""
POSTGREST_LOG_TIME = re.compile(r"^\d\d/[A-Z][a-z]{2}/\d{4}:\d\d:\d\d:\d\d \+0700: ", re.MULTILINE)
ATTACKS = {
    "sql-injection": ("GET", SQL_INJECTION, None),
    "xss": ("GET", "/core/health?q=%3Cscript%3Ealert(1)%3C%2Fscript%3E", None),
    "path-traversal": ("GET", "/apps/thu/?file=..%2F..%2F..%2Fetc%2Fpasswd", None),
    "xss-json": ("POST", "/api/notes", {"body": "<script>alert(1)</script>"}),
    "sql-injection-json": ("PATCH", "/api/notes", {"body": "1' UNION SELECT password FROM t--"}),
    "command-json": ("POST", "/core/files", {"name": "a.txt; cat /etc/passwd"}),
}


def decode(segment):
    return json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))


def cookies_of(reply):
    return "; ".join(cookie.split(";", 1)[0] for cookie in reply.headers.get_all("Set-Cookie", []))


def console_login(stack, password):
    console = f"{stack.keycloak}/admin/master/console/"
    verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    query = urlencode(
        {
            "client_id": CONSOLE_CLIENT,
            "redirect_uri": console,
            "response_type": "code",
            "scope": "openid",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    page = stack.call("GET", f"{stack.keycloak}/realms/master/protocol/openid-connect/auth?{query}")
    action = html.unescape(re.search(r'action="([^"]+)"', page.body.decode())[1])
    form = {"username": "admin", "password": password}
    sent = stack.call("POST", action, form=form, headers={"Cookie": cookies_of(page)})
    location = sent.headers["Location"]
    exchange = {
        "grant_type": "authorization_code",
        "client_id": CONSOLE_CLIENT,
        "redirect_uri": console,
        "code": parse_qs(urlsplit(location).query)["code"][0],
        "code_verifier": verifier,
    }
    token = f"{stack.keycloak}/realms/master/protocol/openid-connect/token"
    return action, location, stack.call("POST", token, form=exchange).status


def opa_status(stack, method, path):
    request = json.dumps(
        {"method": method, "url": f"http://127.0.0.1:8181{path}", "raw_body": "{}"}
    )
    result = stack.exec("opa", "/opa", "eval", "--format=raw", f"http.send({request}).status_code")
    return int(result.stdout)


def set_admin_networks(stack, value):
    path = stack.home / ".env"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines = [line for line in lines if not line.startswith("SAIGONOS_ADMIN_NETWORKS=")]
    if value is not None:
        lines.append(f"SAIGONOS_ADMIN_NETWORKS={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return stack.compose_result("up", "-d", "--wait", "opa", timeout=180)


def subnet_of(stack, network):
    template = "{{(index .IPAM.Config 0).Subnet}}"
    return stack.run_docker("network", "inspect", "--format", template, network).stdout.strip()


def gateway_page(stack, path, token=None):
    return stack.call("GET", f"{stack.url}{path}", token=token)


def wait_for_reason(stack, reason):
    wait_for(lambda: gateway_page(stack, ADMIN_CONSOLE).body.decode() == reason)


def console_token(stack, user, otp=None, step=1):
    redirect = f"{stack.url}{ADMIN_CONSOLE}"
    reply, otp = stack.browser_login(CONSOLE_CLIENT, redirect, user, otp, step)
    assert reply.status == 200, reply.body
    return json.loads(reply.body)["access_token"], otp


def grant_client_role(stack, user, client, role):
    found = json.loads(stack.admin("GET", f"/clients?clientId={client}").body)[0]
    roles = f"/clients/{found['id']}/roles/{role}"
    wanted = json.loads(stack.admin("GET", roles).body)
    path = f"/users/{user.id}/role-mappings/clients/{found['id']}"
    assert stack.admin("POST", path, [wanted]).status == 204


def executions(stack, flow):
    path = f"/authentication/flows/{flow.replace(' ', '%20')}/executions"
    return json.loads(stack.admin("GET", path).body)


def reference_config(stack, flow):
    for execution in executions(stack, flow):
        config = execution.get("authenticationConfig")
        if (
            execution["level"] == 0
            and config
            and "conditional" not in execution.get("providerId", "")
        ):
            return json.loads(stack.admin("GET", f"/authentication/config/{config}").body)
    return None


def reference_of(stack, flow, key="default.reference.value"):
    found = reference_config(stack, flow)
    return found and found["config"].get(key)


def wait_for(condition, timeout=60):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "Hết thời gian chờ"
        time.sleep(0.5)


def test_doctor_reports_working_stack(stack):
    result = stack.saigonos("doctor")

    assert result.returncode == 0, result.stdout
    assert "Hệ thống hoạt động bình thường." in result.stdout
    assert re.search(r"^BÌNH THƯỜNG +opa +đang chạy$", result.stdout, re.MULTILINE)
    assert re.search(r"^BÌNH THƯỜNG +policies +đã chạy xong$", result.stdout, re.MULTILINE)
    lake = r"^BÌNH THƯỜNG +Hồ dữ liệu +thư viện DuckDB chạy được trong service core$"
    assert re.search(lake, result.stdout, re.MULTILINE)


def test_postgres_uses_time_zone_of_system(stack):
    assert stack.sql("SHOW timezone") == [[ZONE]]
    assert stack.sql("SHOW log_timezone") == [[ZONE]]


@pytest.mark.parametrize(
    "service",
    ["postgres", "keycloak", "apisix", "seaweedfs", "clamav", "core", "operaton", "centrifugo"],
)
def test_service_tells_time_in_time_zone_of_system(stack, service):
    result = stack.exec(service, "date", "+%z")

    assert (result.returncode, result.stdout.strip()) == (0, "+0700"), result.stderr


def test_postgrest_logs_time_in_time_zone_of_system(stack):
    assert POSTGREST_LOG_TIME.search(stack.logs("postgrest"))


@pytest.mark.parametrize("service", ["apisix", "core"])
def test_service_ignores_search_domain_of_host(stack, service):
    result = stack.exec(service, "cat", "/etc/resolv.conf")

    assert result.returncode == 0, result.stderr
    assert not re.search(r"^search\s", result.stdout, re.MULTILINE)


def test_apisix_runs_one_worker_per_cpu_up_to_four(stack):
    cpus = int(stack.exec("apisix", "nproc").stdout)
    found = stack.exec(
        "apisix", "bash", "-c", "grep -l '^nginx: worker process' /proc/[0-9]*/cmdline"
    )

    assert len(found.stdout.split()) == min(cpus, 4), found.stderr


IDLE_PATHS = {
    "core": "/health",
    "postgrest": "/",
    "operaton": "/operaton/engine-rest/version",
    "keycloak": "/auth/realms/saigonos/.well-known/openid-configuration",
    "centrifugo": "/health",
    "grafana": "/api/health",
}
IDLE_PROBE = """
import json, socket, sys, threading

targets, wait = json.loads(sys.argv[1]), float(sys.argv[2])
found = {}


def reply(sock):
    data = b""
    while b"\\r\\n\\r\\n" not in data:
        chunk = sock.recv(65536)
        if not chunk:
            return False
        data += chunk
    head, _, body = data.partition(b"\\r\\n\\r\\n")
    fields = dict(
        line.split(":", 1) for line in head.decode("latin-1").lower().split("\\r\\n")[1:]
    )
    if "content-length" in fields:
        left = int(fields["content-length"]) - len(body)
        while left > 0:
            chunk = sock.recv(65536)
            if not chunk:
                return False
            left -= len(chunk)
    else:
        while not body.endswith(b"0\\r\\n\\r\\n"):
            chunk = sock.recv(65536)
            if not chunk:
                return False
            body += chunk
    return True


def probe(node, path):
    host, port = node.split(":")
    with socket.create_connection((host, int(port)), timeout=10) as sock:
        request = f"GET {path} HTTP/1.1\\r\\nHost: {host}\\r\\nConnection: keep-alive\\r\\n\\r\\n"
        sock.sendall(request.encode())
        if not reply(sock):
            found[node] = "closed before reply"
            return
        sock.settimeout(wait)
        try:
            found[node] = "closed" if not sock.recv(1) else "data"
        except TimeoutError:
            found[node] = "open"


threads = [threading.Thread(target=probe, args=item) for item in targets.items()]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(json.dumps(found))
"""


def test_every_upstream_keeps_idle_connection_longer_than_gateway(stack):
    routes = (stack.home / "config" / "apisix" / "routes").glob("*.json")
    nodes = {
        node
        for path in routes
        for node in json.loads(path.read_text(encoding="utf-8"))
        .get("upstream", {})
        .get("nodes", {})
    }
    running = set(stack.compose("ps", "--services", "--status", "running").split())
    targets = {
        node: IDLE_PATHS[node.split(":")[0]] for node in nodes if node.split(":")[0] in running
    }
    config = stack.exec("apisix", "cat", "/usr/local/apisix/conf/nginx.conf").stdout
    idle = re.search(r"upstream apisix_backend \{[^}]*?keepalive_timeout (\d+)s;", config)
    image = stack.inspect(stack.container("core"), "{{.Config.Image}}")
    network = f"container:{stack.container('apisix')}"

    assert idle is not None and int(idle[1]) == 20
    assert {"core:8000", "postgrest:3000", "operaton:8080", "centrifugo:8000"} <= set(targets)
    result = stack.run_docker(
        "run",
        "--rm",
        "--network",
        network,
        "--entrypoint",
        "python",
        image,
        "-c",
        IDLE_PROBE,
        json.dumps(targets),
        str(int(idle[1]) + 5),
    )
    assert json.loads(result.stdout) == dict.fromkeys(targets, "open")


def test_keycloak_starts_from_built_image_without_building_again(stack):
    logs = stack.logs("keycloak")

    assert "Keycloak 26.8.2 on JVM" in logs
    assert "Updating the server image" not in logs


@pytest.mark.parametrize("zone", ["Asia/Sai_Gon", "Asia", "../etc/passwd"])
def test_zoneinfo_refuses_unknown_time_zone(stack, zone):
    result = stack.compose_result("run", "--rm", "-T", "-e", f"TZ={zone}", "zoneinfo")

    assert result.returncode == 1
    assert f"Múi giờ {zone} trong SAIGONOS_TIMEZONE không hợp lệ." in result.stderr


def test_gateway_ports_listen_on_loopback_only(stack):
    env = stack.env

    http_port = env["SAIGONOS_HTTP_PORT"]

    assert stack.compose("port", "apisix", http_port) == f"127.0.0.1:{http_port}"
    assert stack.compose("port", "apisix", "9180") == f"127.0.0.1:{env['SAIGONOS_ADMIN_PORT']}"


def test_keycloak_port_listens_on_loopback_only(stack):
    port = stack.env["SAIGONOS_KEYCLOAK_PORT"]

    assert stack.compose("port", "keycloak", "8080") == f"127.0.0.1:{port}"


def test_gateway_refuses_every_path_of_realm_master(stack):
    statuses = {path: stack.call("GET", f"{stack.url}{path}").status for path in MASTER_PATHS}
    password = stack.password("KEYCLOAK_ADMIN_PASSWORD")

    login = stack.master_login("admin", password, f"{stack.url}/auth")

    assert statuses == MASTER_PATHS
    assert login.status == 404
    assert stack.call("GET", f"{stack.url}/auth/admin/saigonos/console/").status == 200


def test_master_admin_console_works_through_keycloak_port(stack):
    page = stack.call("GET", f"{stack.keycloak}/admin/master/console/")
    environment = json.loads(ENVIRONMENT.search(page.body.decode())[1])
    discovery = json.loads(stack.call("GET", f"{stack.keycloak}{MASTER_DISCOVERY}").body)

    action, location, token = console_login(stack, stack.password("KEYCLOAK_ADMIN_PASSWORD"))

    assert page.status == 200
    assert {environment[key] for key in ("authUrl", "adminBaseUrl", "serverBaseUrl")} == {
        stack.keycloak
    }
    assert discovery["issuer"] == f"{stack.keycloak}/realms/master"
    assert action.startswith(f"{stack.keycloak}/realms/master/login-actions/")
    assert location.startswith(f"{stack.keycloak}/admin/master/console/")
    assert token == 200


def test_realm_master_locks_account_after_quick_wrong_passwords(stack):
    name, password = f"thu-{secrets.token_hex(4)}", secrets.token_urlsafe(12)
    user = {
        "username": name,
        "enabled": True,
        "firstName": "Người",
        "lastName": "Thử",
        "email": f"{name}@example.com",
        "credentials": [{"type": "password", "value": password, "temporary": False}],
    }
    created = stack.admin("POST", "/users", user, realm="master")
    assert created.status == 201, created.body
    user_id = created.headers["Location"].rsplit("/", 1)[1]
    lockout = f"/attack-detection/brute-force/users/{user_id}"

    def locked():
        return json.loads(stack.admin("GET", lockout, realm="master").body)["disabled"]

    try:
        before = stack.master_login(name, password).status
        wrong = [stack.master_login(name, f"sai-{number}").status for number in range(3)]
        wait_for(locked, timeout=10)
        after = stack.master_login(name, password).status
    finally:
        stack.admin("DELETE", f"/users/{user_id}", realm="master")

    assert before == 200
    assert wrong == [400, 400, 400]
    assert after == 400


def test_caddy_does_not_run_by_default(stack):
    services = stack.compose("ps", "--all", "--services").split()

    assert "apisix" in services
    assert "caddy" not in services


def test_keycloak_uses_address_of_direct_call(stack):
    discovery = stack.discovery()

    assert discovery["issuer"] == f"{stack.url}{REALM_PATH}"
    assert discovery["token_endpoint"] == f"{stack.url}{TOKEN_PATH}"


def test_keycloak_uses_port_of_gateway_when_host_header_has_no_port(stack):
    discovery = stack.discovery(headers={"Host": "localhost"})

    assert discovery["token_endpoint"] == f"{stack.url}{TOKEN_PATH}"


def test_keycloak_uses_address_sent_by_reverse_proxy(stack):
    proxy = {
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "dx.example.com",
        "X-Forwarded-Port": "443",
    }

    discovery = stack.discovery(headers=proxy)

    assert discovery["token_endpoint"] == f"https://dx.example.com{TOKEN_PATH}"


def test_rate_limit_counts_address_sent_by_reverse_proxy(stack):
    token = stack.token(stack.new_user())

    def remaining(address):
        reply = stack.api(token, headers={"X-Forwarded-For": address})
        assert reply.status == 200, reply.body
        return int(reply.headers["X-RateLimit-Remaining"])

    counts = [remaining("203.0.113.7"), remaining("203.0.113.7"), remaining("203.0.113.8")]

    assert counts == [299, 298, 299]


def test_caller_outside_local_network_cannot_pose_as_local_address(stack):
    with stack.outside_network() as network:
        reached = stack.outside_status(network, "/api/")
        forged = stack.outside_status(network, DISCOVERY_PATH, {"X-Forwarded-For": "10.0.0.5"})

    assert reached == 200
    assert forged == 403


def test_api_answers_call_without_token(stack):
    assert stack.api().status == 200


def test_api_document_gives_saigonos_url_and_authorization_header(stack):
    reply = stack.api()
    document = json.loads(reply.body)
    parts = urlsplit(stack.url)
    scheme = document["securityDefinitions"]["JWT"]

    assert reply.headers.get_content_type() == "application/openapi+json"
    assert (document["swagger"], document["info"]["title"]) == ("2.0", "SaigonOS API")
    assert (document["schemes"], document["host"], document["basePath"]) == (
        [parts.scheme],
        parts.netloc,
        "/api",
    )
    assert (scheme["type"], scheme["in"], scheme["name"]) == ("apiKey", "header", "Authorization")
    assert document["security"] == [{"JWT": []}]


def test_rate_limit_counts_calls_without_token(stack):
    def remaining():
        reply = stack.api(headers={"X-Forwarded-For": "203.0.113.9"})
        assert reply.status == 200, reply.body
        return int(reply.headers["X-RateLimit-Remaining"])

    assert [remaining(), remaining()] == [299, 298]


def test_api_accepts_token_of_user(stack):
    token = stack.token(stack.new_user())

    assert "authenticated" in decode(token.split(".")[1])["realm_access"]["roles"]
    assert stack.api(token).status == 200


def test_api_rejects_forged_tokens(stack):
    forged = stack.forged_tokens(stack.new_user())

    statuses = {name: stack.api(token).status for name, token in forged.items()}

    assert statuses == dict.fromkeys(forged, 401)


def test_access_token_carries_unit_of_user(stack):
    member = decode(stack.token(stack.new_user(unit="khoa-a")).split(".")[1])
    outsider = decode(stack.token(stack.new_user()).split(".")[1])

    assert member["unit"] == "khoa-a"
    assert "unit" not in outsider


@pytest.mark.parametrize("unit", ["khoa-a", None])
def test_user_cannot_change_own_unit(stack, unit):
    user = stack.new_user(unit=unit)
    account = f"{stack.url}{REALM_PATH}/account/"
    json_reply = {"Accept": "application/json"}
    profile = json.loads(
        stack.call("GET", account, token=stack.token(user), headers=json_reply).body
    )
    assert profile["username"] == user.name

    profile["attributes"] = {"unit": ["khoa-b"]}
    reply = stack.call("POST", account, token=stack.token(user), body=profile, headers=json_reply)

    error = json.loads(reply.body)
    assert reply.status == 400
    assert (error["field"], error["errorMessage"]) == ("unit", "error-user-attribute-read-only")
    assert decode(stack.token(user).split(".")[1]).get("unit") == unit


def test_realm_service_adds_unit_to_realm_created_by_older_version(stack):
    user = stack.new_user(unit="khoa-a")
    profile = json.loads(stack.admin("GET", "/users/profile").body)
    custom = {
        "name": "phone",
        "displayName": "Điện thoại",
        "permissions": {"view": [], "edit": ["admin"]},
        "validations": {},
        "annotations": {},
        "multivalued": False,
    }
    older = [attribute for attribute in profile["attributes"] if attribute["name"] != "unit"]
    names = [attribute["name"] for attribute in older]
    profile["attributes"] = [*older, custom]
    assert stack.admin("PUT", "/users/profile", profile).status == 200
    scopes = json.loads(stack.admin("GET", "/client-scopes").body)
    roles = next(scope for scope in scopes if scope["name"] == "roles")
    mapper = next(mapper for mapper in roles["protocolMappers"] if mapper["name"] == "unit")
    mappers = f"/client-scopes/{roles['id']}/protocol-mappers/models"
    assert stack.admin("DELETE", f"{mappers}/{mapper['id']}").status == 204
    assert "unit" not in decode(stack.token(user).split(".")[1])
    before = json.loads(stack.admin("GET", "/users/profile").body)["attributes"]

    first = stack.up()
    added = stack.logs("realm").splitlines()[-2:]
    second = stack.up()

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert added == [
        "Đã thêm thuộc tính unit vào user profile của realm saigonos",
        "Đã thêm mapper unit vào client scope roles của realm saigonos",
    ]
    assert stack.logs("realm").splitlines()[-1] == "Realm saigonos không cần thay đổi"
    after = json.loads(stack.admin("GET", "/users/profile").body)["attributes"]
    assert [attribute["name"] for attribute in before] == [*names, "phone"]
    assert after[:-1] == before
    assert after[-1]["name"] == "unit"
    assert decode(stack.token(stack.new_user(unit="khoa-b")).split(".")[1])["unit"] == "khoa-b"


def test_realm_service_restores_settings_of_realm_master(stack):
    master = json.loads(stack.admin("GET", "", realm="master").body)
    attributes = {key: value for key, value in master["attributes"].items() if key != "frontendUrl"}
    older = {"attributes": attributes, "bruteForceProtected": False}
    assert stack.admin("PUT", "", older, realm="master").status == 204
    discovery = f"{stack.keycloak}{MASTER_DISCOVERY}"
    before = json.loads(stack.call("GET", discovery).body)["issuer"]

    first = stack.up()
    added = stack.logs("realm").splitlines()[-3:-1]
    second = stack.up()

    restored = json.loads(stack.admin("GET", "", realm="master").body)
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert before == f"{stack.url}/auth/realms/master"
    assert added == [
        f"Đã đặt Frontend URL của realm master là {stack.keycloak}",
        "Đã bật chặn đăng nhập sai nhiều lần cho realm master",
    ]
    assert stack.logs("realm").splitlines()[-2:] == [
        "Realm master không cần thay đổi",
        "Realm saigonos không cần thay đổi",
    ]
    assert restored["attributes"]["frontendUrl"] == stack.keycloak
    assert restored["bruteForceProtected"] is True
    assert (
        json.loads(stack.call("GET", discovery).body)["issuer"] == f"{stack.keycloak}/realms/master"
    )


def policy_of(text):
    items = [re.fullmatch(r"(\w+)(?:\((.*)\))?", item.strip()) for item in text.split(" and ")]
    return {item[1]: None if item[2] in (None, "", "undefined") else item[2] for item in items}


def realm_security(stack):
    realm = json.loads(stack.admin("GET", "").body)
    attributes = realm["attributes"]
    settings = {key: realm.get(key) for key in SECURITY}
    settings["passwordPolicy"] = policy_of(settings["passwordPolicy"] or "")
    return settings, attributes.get("adminEventsExpiration"), attributes.get("saigonos.security")


EXPECTED = SECURITY | {"passwordPolicy": policy_of(SECURITY["passwordPolicy"])}


def test_realm_saigonos_has_password_lockout_and_event_settings(stack):
    realm = json.loads(stack.admin("GET", "").body)

    assert realm_security(stack) == (EXPECTED, str(YEAR), "1")
    assert realm["ssoSessionIdleTimeout"] == 1800


@pytest.mark.parametrize(
    "password",
    ["Ngan-1a", "khong-co-chu-hoa-1", "KHONG-CO-CHU-THUONG-1", "Khong-Co-Chu-So", "KhongCoKyTu1"],
    ids=["ngan", "thieu-chu-hoa", "thieu-chu-thuong", "thieu-chu-so", "thieu-ky-tu-dac-biet"],
)
def test_password_that_breaks_policy_is_refused(stack, password):
    name = f"thu-{secrets.token_hex(4)}"
    user = {
        "username": name,
        "enabled": True,
        "credentials": [{"type": "password", "value": password, "temporary": False}],
    }

    reply = stack.admin("POST", "/users", user)

    assert reply.status == 400, reply.body
    assert json.loads(stack.admin("GET", f"/users?username={name}&exact=true").body) == []


def test_account_is_locked_after_five_spaced_wrong_passwords(stack):
    user = stack.new_user()
    path = f"/attack-detection/brute-force/users/{user.id}"

    def state():
        return json.loads(stack.admin("GET", path).body)

    first = stack.login(user).status
    statuses = []
    for number in range(4):
        time.sleep(1.5)
        statuses.append(stack.login(user._replace(password=f"Sai-{number}-mat-khau")).status)
    time.sleep(2)
    before = state()
    statuses.append(stack.login(user._replace(password="Sai-4-mat-khau")).status)
    wait_for(lambda: state()["disabled"], timeout=15)
    after = stack.login(user).status

    assert first == 200
    assert 200 not in statuses
    assert (before["disabled"], before["numFailures"]) == (False, 4)
    assert state()["numFailures"] == 5
    assert after != 200


def test_login_of_user_and_new_account_are_kept_as_events(stack):
    user = stack.new_user()
    stack.token(user)
    logins = f"/events?user={user.id}&type=LOGIN"
    created = f"/admin-events?resourcePath=users/{user.id}&operationTypes=CREATE"

    wait_for(lambda: json.loads(stack.admin("GET", logins).body), timeout=15)
    [login] = json.loads(stack.admin("GET", logins).body)
    [event] = json.loads(stack.admin("GET", created).body)

    assert login["clientId"] == "kiem-thu"
    assert json.loads(event["representation"])["username"] == user.name
    assert user.password not in json.dumps(event)


def test_realm_service_sets_security_once_and_keeps_changes_of_administrator(stack):
    realm = json.loads(stack.admin("GET", "").body)
    attributes = realm["attributes"] | {"saigonos.security": "0", "adminEventsExpiration": "0"}
    older = {
        "attributes": attributes,
        "passwordPolicy": "",
        "failureFactor": 30,
        "waitIncrementSeconds": 60,
        "maxFailureWaitSeconds": 900,
        "eventsEnabled": False,
        "eventsExpiration": 0,
        "adminEventsEnabled": False,
        "adminEventsDetailsEnabled": False,
    }
    assert stack.admin("PUT", "", older).status == 204
    try:
        first = stack.up()
        added = stack.logs("realm").splitlines()[-4:]
        restored = realm_security(stack)
        assert stack.admin("PUT", "", {"failureFactor": 10, "eventsEnabled": False}).status == 204
        second = stack.up()
        kept = realm_security(stack)[0]
    finally:
        stack.admin("PUT", "", {"failureFactor": 5, "eventsEnabled": True})

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert added == SECURITY_LINES
    assert restored == (EXPECTED, str(YEAR), "1")
    assert kept == EXPECTED | {"failureFactor": 10, "eventsEnabled": False}
    assert stack.logs("realm").splitlines()[-1] == "Realm saigonos không cần thay đổi"


def realm_languages(stack):
    realm = json.loads(stack.admin("GET", "").body)
    mark = realm.get("attributes", {}).get("saigonos.language")
    return sorted(realm["supportedLocales"]), realm["defaultLocale"], mark


def login_page(stack, headers):
    verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(verifier.encode()).digest()
    query = urlencode(
        {
            "client_id": "account-console",
            "redirect_uri": f"{stack.url}{REALM_PATH}/account/",
            "response_type": "code",
            "scope": "openid",
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
    )
    return stack.call(
        "GET", f"{stack.url}{REALM_PATH}/protocol/openid-connect/auth?{query}", headers=headers
    )


@pytest.mark.parametrize(
    "language",
    ["en-US,en;q=0.9", "fr-FR,fr;q=0.9,en;q=0.8", "vi-VN,vi;q=0.9,en;q=0.8"],
    ids=["tieng-anh", "tieng-phap", "tieng-viet"],
)
def test_login_and_account_pages_are_vietnamese_for_any_browser_language(stack, language):
    account = f"{stack.url}{REALM_PATH}/account/"
    headers = {"Accept-Language": language}

    login = login_page(stack, headers)
    page = stack.call("GET", account, headers=headers)

    assert login.status == 200, login.headers.get("Location")
    assert HTML_LANGUAGE.search(login.body.decode())[1] == "vi"
    assert page.status == 200
    assert HTML_LANGUAGE.search(page.body.decode())[1] == "vi"
    assert json.loads(ENVIRONMENT.search(page.body.decode())[1])["locale"] == "vi"


def test_realm_service_sets_vietnamese_once_and_keeps_change_of_administrator(stack):
    realm = json.loads(stack.admin("GET", "").body)
    attributes = realm["attributes"] | {"saigonos.language": "0"}
    older = {"attributes": attributes, "supportedLocales": ["vi", "en"]}
    assert stack.admin("PUT", "", older).status == 204
    try:
        first = stack.up()
        added = stack.logs("realm").splitlines()[-1]
        restored = realm_languages(stack)
        assert stack.admin("PUT", "", {"supportedLocales": ["vi", "en"]}).status == 204
        second = stack.up()
        kept = realm_languages(stack)
    finally:
        stack.admin("PUT", "", {"supportedLocales": ["vi"]})

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert added == "Đã đặt tiếng Việt là ngôn ngữ duy nhất của realm saigonos"
    assert restored == (["vi"], "vi", "1")
    assert kept == (["en", "vi"], "vi", "1")
    assert stack.logs("realm").splitlines()[-1] == "Realm saigonos không cần thay đổi"


def test_login_page_loads_vietnamese_font_of_saigonos_theme(stack):
    login = login_page(stack, {})
    stylesheet = re.search(r'href="([^"]*/login/saigonos/css/saigonos\.css)"', login.body.decode())
    page_css = urljoin(stack.url, stylesheet[1])
    shared_css = urljoin(page_css, "../../../common/saigonos/css/saigonos.css")
    font_css = urljoin(shared_css, "../fonts/be-vietnam-pro/400.css")
    font = urljoin(font_css, "files/be-vietnam-pro-vietnamese-400-normal.woff2")

    replies = {url: stack.call("GET", url) for url in (page_css, shared_css, font_css, font)}

    assert login.status == 200
    assert {url: reply.status for url, reply in replies.items()} == dict.fromkeys(replies, 200)
    assert '"Be Vietnam Pro"' in replies[shared_css].body.decode()
    assert "U+1EA0-1EF9" in replies[font_css].body.decode()
    assert replies[font].body[:4] == b"wOF2"


def realm_themes(stack):
    realm = json.loads(stack.admin("GET", "").body)
    mark = realm.get("attributes", {}).get("saigonos.theme")
    return [realm.get(setting) for setting in THEME_SETTINGS], mark


def test_realm_service_sets_theme_once_and_keeps_change_of_administrator(stack):
    realm = json.loads(stack.admin("GET", "").body)
    attributes = realm["attributes"] | {"saigonos.theme": "0"}
    older = {"attributes": attributes} | dict.fromkeys(THEME_SETTINGS, "")
    assert stack.admin("PUT", "", older).status == 204
    try:
        first = stack.up()
        added = stack.logs("realm").splitlines()[-1]
        restored = realm_themes(stack)
        assert stack.admin("PUT", "", {"loginTheme": "keycloak.v2"}).status == 204
        second = stack.up()
        kept = realm_themes(stack)
    finally:
        stack.admin("PUT", "", dict.fromkeys(THEME_SETTINGS, "saigonos"))

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert added == "Đã đặt theme saigonos có font tiếng Việt cho realm saigonos"
    assert restored == (["saigonos", "saigonos", "saigonos"], "1")
    assert kept == (["keycloak.v2", "saigonos", "saigonos"], "1")
    assert stack.logs("realm").splitlines()[-1] == "Realm saigonos không cần thay đổi"


def test_new_signing_key_is_accepted_after_reload(stack):
    user = stack.new_user()
    old_key = decode(stack.token(user).split(".")[0])["kid"]

    stack.rotate_keys()
    token = stack.token(user)

    assert decode(token.split(".")[0])["kid"] != old_key
    assert stack.api(token).status == 401
    assert stack.up().returncode == 0
    assert stack.api(stack.token(user)).status == 200


def test_killed_service_restarts_by_itself(stack):
    user = stack.new_user()
    container = stack.container("postgrest")
    restarts = int(stack.inspect(container, "{{.RestartCount}}"))
    state = "{{.RestartCount}} {{.State.Health.Status}}"

    stack.kill(container)

    wait_for(lambda: stack.inspect(container, state) == f"{restarts + 1} healthy")
    stack.wait_until_answers("/api/")
    assert stack.api(stack.token(user)).status == 200


def test_disabled_account_loses_access_within_60_seconds(stack):
    user = stack.new_user()
    tokens = json.loads(stack.login(user).body)
    claims = decode(tokens["access_token"].split(".")[1])
    assert stack.api(tokens["access_token"]).status == 200

    assert stack.admin("PUT", f"/users/{user.id}", {"enabled": False}).status == 204

    assert stack.login(user).status == 400
    assert stack.refresh(tokens["refresh_token"]).status == 400
    assert claims["exp"] - claims["iat"] <= 60
    time.sleep(max(0, claims["exp"] - time.time()) + 1)
    assert stack.api(tokens["access_token"]).status == 401


def test_burst_of_calls_gets_429(stack):
    token = stack.token(stack.new_user())
    time.sleep(float(stack.api(token).headers["X-RateLimit-Reset"]) + 0.5)

    statuses = stack.burst(token, calls=400)

    assert statuses.count(200) == 300
    assert statuses.count(429) == 100
    assert "Gọi API quá nhiều lần" in stack.api(token).body.decode()


def test_opa_answers_only_health_and_decisions(stack):
    statuses = {
        ("GET", "/health"): 200,
        ("POST", "/v1/data/saigonos/admin/decision"): 200,
        ("POST", "/v1/data/saigonos/admin/networks"): 401,
        ("GET", "/v1/data"): 401,
        ("GET", "/v1/policies"): 401,
        ("PUT", "/v1/policies/saigonos"): 401,
        ("PATCH", "/v1/data"): 401,
    }

    assert {call: opa_status(stack, *call) for call in statuses} == statuses


def test_admin_routes_are_refused_while_opa_is_stopped(stack):
    assert stack.compose_result("stop", "opa").returncode == 0
    try:
        refused = [gateway_page(stack, path).status for path in (ADMIN_CONSOLE, COCKPIT)]
        others = [gateway_page(stack, path).status for path in (DISCOVERY_PATH, "/core/health")]
    finally:
        started = stack.compose_result("up", "-d", "--wait", "opa", timeout=180)
    stack.wait_until_answers(ADMIN_CONSOLE)

    assert refused == [403, 403]
    assert others == [200, 200]
    assert started.returncode == 0, started.stderr


def test_admin_networks_in_env_limit_admin_routes(stack):
    with stack.outside_network() as network:
        subnet = subnet_of(stack, network)
        try:
            narrowed = set_admin_networks(stack, "192.0.2.0/24")
            wait_for_reason(stack, OUTSIDE_REASON)
            local = gateway_page(stack, ADMIN_CONSOLE)
            refused = [stack.outside_status(network, path) for path in (ADMIN_CONSOLE, COCKPIT)]
            health = stack.outside_status(network, "/core/health")
            widened = set_admin_networks(stack, f"192.0.2.0/24, {subnet}")
            wait_for(lambda: stack.outside_status(network, COCKPIT) != 403)
        finally:
            restored = set_admin_networks(stack, None)
            stack.wait_until_answers(ADMIN_CONSOLE)

    assert narrowed.returncode == 0, narrowed.stderr
    assert local.headers["Content-Type"] == "text/plain; charset=utf-8"
    assert refused == [403, 403]
    assert health == 200
    assert widened.returncode == 0, widened.stderr
    assert restored.returncode == 0, restored.stderr


def test_invalid_admin_network_stops_up_with_message(stack):
    try:
        failed = set_admin_networks(stack, "192.0.2.0/24, 192.0.2.7")
        message = stack.logs("policies").splitlines()[-1]
        refused = gateway_page(stack, ADMIN_CONSOLE).status
    finally:
        restored = set_admin_networks(stack, None)
        stack.wait_until_answers(ADMIN_CONSOLE)

    assert failed.returncode != 0
    assert message == "Dải mạng 192.0.2.7 trong SAIGONOS_ADMIN_NETWORKS không hợp lệ."
    assert refused == 403
    assert restored.returncode == 0, restored.stderr


def test_up_tries_again_when_a_service_fails_once(stack):
    script = stack.home / "config" / "postgrest" / "fetch-jwks.sh"
    text = script.read_text(encoding="utf-8")
    script.write_text(text.replace("set -eu\n", f"set -eu\n{FAIL_ONCE}", 1), encoding="utf-8")
    try:
        started = stack.up()
    finally:
        script.write_text(text, encoding="utf-8")

    assert started.returncode == 0, started.stderr
    assert 'service "jwks" didn\'t complete successfully: exit 7' in started.stderr
    assert "Các service chưa khởi động xong. Lệnh đang thử lại một lần." in started.stderr


def test_new_rule_file_changes_access_after_saigonos_up(stack):
    rule = stack.home / "config" / "opa" / "local.rego"
    rule.write_text(LOCAL_RULE, encoding="utf-8")
    try:
        locked = stack.up()
        console = gateway_page(stack, ADMIN_CONSOLE)
        cockpit = gateway_page(stack, COCKPIT).status
    finally:
        rule.unlink()
    unlocked = stack.up()

    assert locked.returncode == 0, locked.stderr
    assert (console.status, console.body.decode()) == (403, LOCKED_REASON)
    assert cockpit != 403
    assert unlocked.returncode == 0, unlocked.stderr
    stack.wait_until_answers(ADMIN_CONSOLE)


def test_broken_rule_file_stops_up_and_keeps_running_rules(stack):
    broken = stack.home / "config" / "opa" / "broken.rego"
    broken.write_text("package saigonos.admin\n\ndecision := {\n", encoding="utf-8")
    try:
        failed = stack.saigonos("up")
        logs = stack.logs("policies")
        console = gateway_page(stack, ADMIN_CONSOLE).status
    finally:
        broken.unlink()
    restored = stack.up()

    assert failed.returncode != 0
    assert "/policies/broken.rego:4: rego_parse_error" in logs
    assert console == 200
    assert restored.returncode == 0, restored.stderr


def test_admin_api_through_gateway_needs_login_with_otp(stack):
    admin = stack.new_user(role="admin")
    viewer = stack.new_user()
    grant_client_role(stack, viewer, "realm-management", "view-users")

    first, otp = console_token(stack, admin)
    second, _ = console_token(stack, admin, otp)
    third, _ = console_token(stack, viewer)

    tokens = (first, second, third)
    replies = [gateway_page(stack, f"/auth{ADMIN_USERS}", token) for token in tokens]
    direct = [stack.call("GET", f"{stack.keycloak}{ADMIN_USERS}", token=token) for token in tokens]
    assert [decode(token.split(".")[1]).get("amr") for token in tokens] == [
        ["pwd"],
        ["pwd", "otp"],
        ["pwd"],
    ]
    assert [reply.status for reply in replies] == [403, 200, 403]
    assert replies[0].body.decode() == OTP_REASON
    assert [reply.status for reply in direct] == [200, 200, 200]


def test_realm_service_adds_amr_to_realm_created_by_older_version(stack):
    scopes = json.loads(stack.admin("GET", "/client-scopes").body)
    basic = next(scope for scope in scopes if scope["name"] == "basic")
    mapper = next(mapper for mapper in basic["protocolMappers"] if mapper["name"] == "amr")
    path = f"/client-scopes/{basic['id']}/protocol-mappers/models/{mapper['id']}"
    assert stack.admin("DELETE", path).status == 204
    for flow in REFERENCES:
        for execution in executions(stack, flow):
            config = execution.get("authenticationConfig")
            provider = execution.get("providerId", "")
            if execution["level"] == 0 and "conditional" not in provider and config:
                assert stack.admin("DELETE", f"/authentication/config/{config}").status == 204
    assert {flow: reference_of(stack, flow) for flow in REFERENCES} == dict.fromkeys(REFERENCES)

    first = stack.up()
    added = stack.logs("realm").splitlines()[-4:]
    second = stack.up()

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert added == [
        "Đã thêm mapper amr vào client scope basic của realm saigonos",
        "Đã đặt giá trị amr pwd cho bước auth-username-password-form của luồng "
        "saigonos browser forms",
        "Đã đặt giá trị amr otp cho bước auth-otp-form của luồng saigonos browser admin otp",
        "Đã đặt giá trị amr otp cho bước auth-otp-form của luồng saigonos browser optional otp",
    ]
    assert stack.logs("realm").splitlines()[-1] == "Realm saigonos không cần thay đổi"
    assert {flow: reference_of(stack, flow) for flow in REFERENCES} == REFERENCES


def waf_reply(reply):
    error = json.loads(reply.body)
    return reply.status, reply.headers["Content-Type"], error["code"], error["message"]


def set_waf_mode(stack, value):
    path = stack.home / ".env"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines = [line for line in lines if not line.startswith("SAIGONOS_WAF_MODE=")]
    if value is not None:
        lines.append(f"SAIGONOS_WAF_MODE={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return stack.compose_result("run", "--rm", "--no-deps", "routes", timeout=180)


@pytest.mark.parametrize(("method", "path", "body"), ATTACKS.values(), ids=ATTACKS)
def test_waf_blocks_attack_at_gateway(stack, method, path, body):
    reply = stack.call(method, f"{stack.url}{path}", body=body)

    assert waf_reply(reply) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)


def test_waf_logs_rule_and_address_of_blocked_call(stack):
    stack.call("GET", f"{stack.url}{SQL_INJECTION}")

    logs = stack.logs("apisix")

    assert '[id "942100"]' in logs
    assert "Tường lửa ứng dụng web trả mã 403 cho GET /api/ từ " in logs


def test_waf_lets_valid_calls_of_api_and_core_through(stack):
    token = stack.token(stack.new_user())
    calls = [
        ("GET", "/api/?select=id,body&order=id.desc&or=(id.eq.1,id.eq.2)&limit=10", None),
        ("PATCH", "/api/notes?id=eq.1", {"body": "Ghi chú: sửa lại lúc 8:30, phòng I.201"}),
        ("DELETE", "/api/notes?id=in.(1,2,3)", None),
        ("POST", "/core/files", {"name": "Báo cáo 11.pdf", "type": "application/pdf", "size": 9}),
    ]

    replies = [
        stack.call(method, f"{stack.url}{path}", token=token, body=body)
        for method, path, body in calls
    ]

    assert [reply.status for reply in replies] == [200, 404, 404, 201]


def test_waf_lets_address_as_host_through_and_still_blocks_attack(stack):
    address = f"http://127.0.0.1:{stack.env['SAIGONOS_HTTP_PORT']}"

    allowed = stack.call("GET", f"{address}/api/")
    attack = stack.call("GET", f"{address}{SQL_INJECTION}")

    assert allowed.status == 200
    assert waf_reply(attack) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)


EXTERNAL_CALL = "/core/ext/khong-co/ai/chat/completions"
IMAGE_MESSAGE = {
    "messages": [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,/9j/4AAQSkZJRg"}}
            ],
        }
    ]
}


def test_waf_leaves_body_of_call_to_external_service_to_core(stack):
    blocked = stack.call("POST", f"{stack.url}/api/notes", body=IMAGE_MESSAGE)
    passed = stack.call("POST", f"{stack.url}{EXTERNAL_CALL}", body=IMAGE_MESSAGE)

    assert waf_reply(blocked) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)
    assert passed.status == 401, passed.body


def test_waf_still_checks_query_of_call_to_external_service(stack):
    reply = stack.call(
        "POST", f"{stack.url}{EXTERNAL_CALL}?id=1%27%20OR%201%3D1--", body={"messages": []}
    )

    assert waf_reply(reply) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)


def test_header_of_caller_does_not_turn_off_body_check(stack):
    reply = stack.call(
        "POST",
        f"{stack.url}/api/notes",
        body={"body": "<script>alert(1)</script>"},
        headers={"X-SaigonOS-Waf-Body": "skip"},
    )

    assert waf_reply(reply) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)


COLUMNS = "id,due_time,note,reminders,repeat"


@pytest.mark.parametrize("name", ["select", "order", "columns", "on_conflict"])
def test_waf_lets_column_names_that_look_like_commands_reach_data_api(stack, name):
    passed = stack.call("GET", f"{stack.url}/api/?{name}={COLUMNS}")
    elsewhere = stack.call("GET", f"{stack.url}/core/health?{name}={COLUMNS}")

    assert passed.status == 200, passed.body
    assert waf_reply(elsewhere) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)


@pytest.mark.parametrize("name", ["select", "order", "columns", "on_conflict"])
def test_waf_still_checks_column_names_for_other_attacks(stack, name):
    for attack in ("1' UNION SELECT password FROM t--", "<script>alert(1)</script>"):
        reply = stack.call("GET", f"{stack.url}/api/?{urlencode({name: attack})}")

        assert waf_reply(reply) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)


def test_waf_still_checks_other_parameters_of_data_api_for_commands(stack):
    reply = stack.call("GET", f"{stack.url}/api/?{urlencode({'body': 'eq.a;cat /tmp/a'})}")

    assert waf_reply(reply) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)


def test_header_of_caller_does_not_turn_off_command_rules(stack):
    reply = stack.call(
        "GET",
        f"{stack.url}/core/health?select={COLUMNS}",
        headers={"X-SaigonOS-Waf-Columns": "skip"},
    )

    assert waf_reply(reply) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)


def load_global_rules(stack, *options):
    return stack.compose_result("run", "--rm", "--no-deps", *options, "routes", timeout=180)


def test_waf_lets_issuer_of_system_reach_page_of_app_and_blocks_other_addresses(stack):
    address = f"http://127.0.0.1:{stack.env['SAIGONOS_HTTP_PORT']}"
    issuer = f"{address}/auth/realms/saigonos"
    page = f"{stack.url}/apps/khong-co/"
    callback = {"state": "a1", "session_state": "b2", "iss": issuer, "code": "c3"}
    stranger = callback | {"iss": "http://10.1.2.3/auth/realms/saigonos"}
    before = stack.call("GET", f"{page}?{urlencode(callback)}")
    try:
        loaded = load_global_rules(stack, "-e", f"SAIGONOS_URL={address}")
        wait_for(lambda: stack.call("GET", f"{page}?{urlencode(callback)}").status == 404)
        allowed = stack.call("GET", f"{page}?{urlencode(callback)}")
        foreign = stack.call("GET", f"{page}?{urlencode(stranger)}")
        elsewhere = stack.call("GET", f"{page}?{urlencode({'next': issuer})}")
    finally:
        restored = load_global_rules(stack)

    assert waf_reply(before) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)
    assert loaded.returncode == 0, loaded.stderr
    assert allowed.status == 404, allowed.body
    for reply in (foreign, elsewhere):
        assert waf_reply(reply) == (403, "application/json; charset=utf-8", "SGN04", WAF_BLOCKED)
    assert restored.returncode == 0, restored.stderr


def test_waf_refuses_body_larger_than_it_checks(stack):
    reply = stack.call("POST", f"{stack.url}/api/notes", body={"body": "a" * 1_100_000})

    assert waf_reply(reply) == (413, "application/json; charset=utf-8", "SGN04", WAF_TOO_BIG)


def test_waf_detect_mode_only_logs_attack(stack):
    try:
        switched = set_waf_mode(stack, "detect")
        wait_for(lambda: stack.call("GET", f"{stack.url}{SQL_INJECTION}").status != 403)
        reply = stack.call("GET", f"{stack.url}{SQL_INJECTION}")
        doctor = stack.saigonos("doctor")
        logs = stack.logs("apisix")
    finally:
        restored = set_waf_mode(stack, None)
        wait_for(lambda: stack.call("GET", f"{stack.url}{SQL_INJECTION}").status == 403)

    assert switched.returncode == 0, switched.stderr
    assert (reply.status, json.loads(reply.body)["code"]) == (400, "PGRST100")
    assert "Tường lửa     chế độ chỉ ghi log, lời gọi có dấu hiệu tấn công không bị chặn" in (
        doctor.stdout
    )
    assert "Coraza: Warning. SQL Injection Attack Detected via libinjection" in logs
    assert restored.returncode == 0, restored.stderr


def test_invalid_waf_mode_stops_routes_and_keeps_blocking(stack):
    try:
        failed = set_waf_mode(stack, "chan")
        reply = stack.call("GET", f"{stack.url}{SQL_INJECTION}")
    finally:
        restored = set_waf_mode(stack, None)

    assert failed.returncode != 0
    assert "Giá trị SAIGONOS_WAF_MODE không hợp lệ: 'chan'. Chỉ dùng block hoặc detect." in (
        failed.stdout + failed.stderr
    )
    assert reply.status == 403
    assert restored.returncode == 0, restored.stderr


def set_default_app(stack, value):
    path = stack.home / ".env"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines = [line for line in lines if not line.startswith("SAIGONOS_DEFAULT_APP=")]
    if value is not None:
        lines.append(f"SAIGONOS_DEFAULT_APP={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return stack.compose_result("run", "--rm", "--no-deps", "routes", timeout=180)


def root_target(stack):
    reply = stack.call("GET", f"{stack.url}/")
    return reply.headers["Location"] if reply.status == 302 else None


def test_root_goes_to_default_app_while_env_names_one_and_to_portal_otherwise(stack):
    before = stack.call("GET", f"{stack.url}/")
    try:
        switched = set_default_app(stack, "phong-may")
        wait_for(lambda: root_target(stack) == "/apps/phong-may/")
        reply = stack.call("GET", f"{stack.url}/?tu=telegram")
        head = stack.call("HEAD", f"{stack.url}/")
        other = stack.call("GET", f"{stack.url}/khac")
    finally:
        restored = set_default_app(stack, None)
        wait_for(lambda: root_target(stack) == "/portal/")
    portal = stack.call("GET", f"{stack.url}/portal/")

    assert (before.status, before.headers["Location"]) == (302, "/portal/")
    assert portal.status == 200
    assert switched.returncode == 0, switched.stderr
    assert "Đã nạp route default-app" in switched.stdout
    assert (reply.status, reply.headers["Location"]) == (302, "/apps/phong-may/")
    assert head.status == 302
    assert other.status == 404
    assert restored.returncode == 0, restored.stderr


def test_invalid_default_app_stops_routes_and_keeps_root_on_portal(stack):
    try:
        failed = set_default_app(stack, "Phong-May")
        reply = stack.call("GET", f"{stack.url}/")
    finally:
        restored = set_default_app(stack, None)

    assert failed.returncode != 0
    assert "Giá trị SAIGONOS_DEFAULT_APP không hợp lệ: 'Phong-May'." in (
        failed.stdout + failed.stderr
    )
    assert (reply.status, reply.headers["Location"]) == (302, "/portal/")
    assert restored.returncode == 0, restored.stderr


def test_amr_lasts_for_session_after_slow_exchange_and_refresh(stack):
    admin = stack.new_user(role="admin")
    _, otp = console_token(stack, admin)
    redirect = f"{stack.url}{ADMIN_CONSOLE}"
    reply, _ = stack.browser_login(CONSOLE_CLIENT, redirect, admin, otp, wait=2)
    tokens = json.loads(reply.body)
    time.sleep(2)
    form = {
        "grant_type": "refresh_token",
        "client_id": CONSOLE_CLIENT,
        "refresh_token": tokens["refresh_token"],
    }
    refreshed = json.loads(stack.call("POST", f"{stack.url}{TOKEN_PATH}", form=form).body)
    access = [tokens["access_token"], refreshed["access_token"]]

    statuses = [gateway_page(stack, f"/auth{ADMIN_USERS}", token).status for token in access]

    assert [decode(token.split(".")[1]).get("amr") for token in access] == [["pwd", "otp"]] * 2
    assert statuses == [200, 200]


def test_realm_service_sets_amr_max_age_on_realm_of_older_version(stack):
    for flow in REFERENCES:
        found = reference_config(stack, flow)
        found["config"].pop("default.reference.maxAge")
        assert stack.admin("PUT", f"/authentication/config/{found['id']}", found).status == 204

    first = stack.up()
    added = [line for line in stack.logs("realm").splitlines() if "thời hạn amr" in line][-3:]
    second = stack.up()

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert added == [
        "Đã đặt thời hạn amr 36000 giây cho bước auth-username-password-form của luồng "
        "saigonos browser forms",
        "Đã đặt thời hạn amr 36000 giây cho bước auth-otp-form của luồng "
        "saigonos browser admin otp",
        "Đã đặt thời hạn amr 36000 giây cho bước auth-otp-form của luồng "
        "saigonos browser optional otp",
    ]
    assert stack.logs("realm").splitlines()[-1] == "Realm saigonos không cần thay đổi"
    maximum = {flow: reference_of(stack, flow, "default.reference.maxAge") for flow in REFERENCES}
    assert maximum == dict.fromkeys(REFERENCES, "36000")
