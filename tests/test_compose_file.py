# SPDX-License-Identifier: Apache-2.0
import json
import re
from importlib.resources import files
from itertools import takewhile

import pytest

from saigonos.home import MONITORING_PROFILE, OPTIONAL_SERVICES
from saigonos.keys import SERVICE_KEYS
from saigonos.openbao import ROLES
from saigonos_core.database import POOL_SIZE

COMPOSE = (files("saigonos") / "stack" / "compose.yaml").read_text(encoding="utf-8")


def services():
    section = COMPOSE.split("\nservices:\n", 1)[1].split("\nvolumes:\n", 1)[0]
    blocks = {}
    name = None
    for line in section.splitlines():
        header = re.fullmatch(r"  ([a-z][a-z-]*):", line)
        if header:
            name = header[1]
            blocks[name] = []
        elif name:
            blocks[name].append(line.strip())
    return blocks


LONG_RUNNING = [name for name, lines in services().items() if "restart: unless-stopped" in lines]


def test_stack_lists_long_running_services():
    assert {"postgres", "keycloak", "seaweedfs", "clamav", "freshclam", "core"} <= set(LONG_RUNNING)


@pytest.mark.parametrize("name", LONG_RUNNING)
def test_long_running_service_has_healthcheck_that_compose_2_can_wait_for(name):
    lines = services()[name]
    checks = [line for line in lines if line.startswith("test:")]

    assert "healthcheck:" in lines
    assert len(checks) == 1
    assert "NONE" not in checks[0]
    assert "disable: true" not in lines


TIMEZONE = "TZ: ${SAIGONOS_TIMEZONE:-Asia/Ho_Chi_Minh}"
ZONEINFO = "- zoneinfo:/usr/share/zoneinfo:ro"
WITHOUT_ZONEINFO = (
    "apache/apisix",
    "postgrest/postgrest",
    "chrislusf/seaweedfs",
    "centrifugo/centrifugo",
    "wollomatic/socket-proxy",
)


def repository_of(name):
    images = image_of(name)
    return images[0].split()[1].rsplit(":", 1)[0] if images else None


@pytest.mark.parametrize("name", list(services()))
def test_service_uses_time_zone_of_system(name):
    assert services()[name].count(TIMEZONE) == 1


def test_long_running_services_without_zoneinfo_in_image_read_it_from_volume():
    wanted = sorted(name for name in LONG_RUNNING if repository_of(name) in WITHOUT_ZONEINFO)
    holders = sorted(name for name, lines in services().items() if ZONEINFO in lines)

    assert wanted == ["apisix", "centrifugo", "postgrest", "seaweedfs", "socket-proxy"]
    assert holders == wanted
    for name in wanted:
        lines = services()[name]
        assert lines[lines.index("zoneinfo:") + 1] == "condition: service_completed_successfully"


def test_zoneinfo_copies_time_zone_data_of_postgres_image():
    job = services()["zoneinfo"]
    writers = [name for name, lines in services().items() if "- zoneinfo:/zoneinfo" in lines]

    assert image_of("zoneinfo") == image_of("postgres")
    assert 'restart: "no"' in job
    assert "network_mode: none" in job
    assert "- ./config/zoneinfo/copy.sh:/config/copy.sh:ro" in job
    assert 'entrypoint: ["sh", "/config/copy.sh"]' in job
    assert writers == ["zoneinfo"]


def test_postgres_waits_for_time_zone_check_and_uses_time_zone_of_system():
    postgres = services()["postgres"]

    assert postgres[postgres.index("zoneinfo:") + 1] == "condition: service_completed_successfully"
    assert block("postgres", "command") == [
        "- postgres",
        "- -c",
        "- max_connections=100",
        "- -c",
        "- timezone=${SAIGONOS_TIMEZONE:-Asia/Ho_Chi_Minh}",
        "- -c",
        "- log_timezone=${SAIGONOS_TIMEZONE:-Asia/Ho_Chi_Minh}",
    ]


def test_apps_service_uses_build_of_core_and_runs_only_when_called():
    apps, core = services()["apps"], services()["core"]

    assert [line for line in apps if line.startswith("build:")] == ["build: ./core"]
    assert [line for line in core if line.startswith("build:")] == ["build: ./core"]
    assert 'profiles: ["apps"]' in apps
    assert "- ./apps:/apps:ro" in apps


def users_of(text):
    return [name for name, lines in services().items() if any(text in line for line in lines)]


def test_keys_that_admins_enter_are_only_in_openbao():
    assert users_of("SMTP_") == users_of("TELEGRAM_BOT_TOKEN") == users_of("env_file:") == []
    assert users_of("TELEGRAM_API_URL") == ["core"]


def test_each_service_gets_only_its_own_login_of_openbao():
    assert users_of("/unseal.key") == ["openbao"]
    assert users_of("/setup.secret") == ["openbao", "secrets"]
    assert users_of("/core.secret") == ["secrets", "core"]
    assert users_of("/agent.secret") == ["secrets", "agent"]
    assert users_of("/installer.secret") == ["secrets", "installer", "apps"]


def test_openbao_is_reached_only_from_its_internal_network():
    openbao = services()["openbao"]

    assert "ports:" not in openbao
    assert [name for name in services() if "- secrets" in block(name, "networks")] == [
        "openbao",
        "secrets",
        "agent",
        "core",
        "installer",
        "apps",
    ]
    assert "  secrets:\n    internal: true\n" in COMPOSE.split("\nnetworks:\n", 1)[1]
    for name in ("openbao", "secrets", "agent"):
        assert "read_only: true" in services()[name]
        assert 'cap_drop: ["ALL"]' in services()[name]
        assert 'security_opt: ["no-new-privileges:true"]' in services()[name]


KEY_GROUPS = {
    "apisix": ["apisix", "routes"],
    "centrifugo": ["centrifugo"],
    "core": ["core"],
    "database": ["postgres", "migrate", "databases"],
    "grafana": ["grafana"],
    "installer": ["installer", "apps"],
    "keycloak": ["keycloak"],
    "operaton": ["operaton"],
    "postgrest": ["jwks", "postgrest"],
    "processes": ["processes"],
    "realm": ["realm"],
    "seaweedfs": ["seaweedfs"],
}


def test_passwords_of_services_are_not_in_settings_of_any_container():
    names = re.findall(r"\$\{([A-Z][A-Z0-9_]*)", COMPOSE)

    assert [name for name in names if name in SERVICE_KEYS] == ["POSTGRES_PASSWORD"]
    assert "OLD_PASSWORDS: ${POSTGRES_PASSWORD:+1}" in services()["secrets"]


@pytest.mark.parametrize("group", KEY_GROUPS)
def test_each_service_reads_only_its_own_passwords_from_memory(group):
    volume = f"keys-{group}"
    folder = CONFIG / "openbao" / "agent"

    assert users_of(f"- {volume}:/run/saigonos:ro") == KEY_GROUPS[group]
    assert users_of(f"- {volume}:") == ["agent", *KEY_GROUPS[group]]
    assert f"- {volume}:/run/saigonos/{group}" in services()["agent"]
    assert f"\n  {volume}: *memory\n" in COMPOSE
    assert (folder / f"{group}.ctmpl").is_file()
    for name in KEY_GROUPS[group]:
        [entrypoint] = [line for line in services()[name] if line.startswith("entrypoint:")]
        assert '"/saigonos/run.sh"' in entrypoint
        assert "- ./config/openbao/run.sh:/saigonos/run.sh:ro" in services()[name]


def test_long_running_services_follow_changes_of_their_passwords():
    wrapped = {name for group in KEY_GROUPS.values() for name in group} & set(LONG_RUNNING)

    assert setting("postgres", "KEYS_ON_CHANGE") == "sh /config/passwords.sh"
    for name in wrapped - {"postgres", "installer"}:
        assert setting(name, "KEYS_ON_CHANGE") == "restart", name
        assert "init: true" in services()[name], name
    assert not [line for line in services()["installer"] if line.startswith("KEYS_ON_CHANGE")]


def test_passwords_stay_in_memory():
    memory = COMPOSE.split("x-memory: &memory\n", 1)[1].split("\n\n", 1)[0]

    assert "type: tmpfs" in memory
    assert "device: tmpfs" in memory


def test_openbao_opens_its_store_with_key_file_and_every_policy_is_set_up():
    config = files("saigonos") / "stack" / "config" / "openbao"
    server = (config / "server.hcl").read_text(encoding="utf-8")
    roles = {path.name.removesuffix(".hcl") for path in (config / "policies").iterdir()}

    assert 'current_key = "file:///run/openbao/unseal.key"' in server
    assert roles | {"setup"} == set(ROLES)


def test_core_reads_local_networks_that_external_services_may_reach():
    assert "SERVICE_NETWORKS: ${SAIGONOS_SERVICE_NETWORKS:-}" in services()["core"]


def test_only_services_that_install_apps_get_admin_secrets():
    folder = CONFIG / "openbao" / "agent"
    installer, core = (
        (folder / f"{name}.ctmpl").read_text(encoding="utf-8") for name in ("installer", "core")
    )

    for secret in ("POSTGRES_PASSWORD", "KEYCLOAK_ADMIN_PASSWORD", "APISIX_ADMIN_KEY"):
        assert f"services/{secret}" in installer
        assert f"services/{secret}" not in core


def test_installer_has_no_port_no_privileges_and_writes_only_apps_folder():
    installer = services()["installer"]

    assert "ports:" not in installer
    assert "env_file:" not in installer
    assert "read_only: true" in installer
    assert 'cap_drop: ["ALL"]' in installer
    assert 'security_opt: ["no-new-privileges:true"]' in installer
    assert "user: ${SAIGONOS_OWNER:?}" in installer
    assert block("installer", "volumes") == [
        "- ./apps:/apps",
        "- ./backups:/backups:ro",
        "- ./openbao/installer.secret:/run/openbao/installer.secret:ro",
        "- ./config/openbao/run.sh:/saigonos/run.sh:ro",
        "- keys-installer:/run/saigonos:ro",
    ]
    assert block("installer", "tmpfs") == ["- /tmp"]
    assert [name for name, lines in services().items() if "- ./apps:/apps" in lines] == [
        "installer"
    ]


def test_installer_and_apps_service_install_with_same_settings():
    def settings(name):
        lines = services()[name]
        return {line for line in lines if re.match(r"[A-Z_]+: ", line)}

    assert settings("installer") - settings("apps") == {
        "JWT_ISSUER: ${SAIGONOS_URL:?}/auth/realms/saigonos",
        "JWKS_URL: http://keycloak:8080/auth/realms/saigonos/protocol/openid-connect/certs",
    }
    assert settings("apps") - settings("installer") == {'KEYS_OPTIONAL: "true"'}


def image_of(name):
    return [line for line in services()[name] if line.startswith("image:")]


def test_opa_runs_pinned_image_without_asking_for_new_versions():
    opa = services()["opa"]

    assert re.fullmatch(r"image: openpolicyagent/opa:\d+\.\d+\.\d+", image_of("opa")[0])
    for flag in ("--skip-version-check", "--watch", "--authorization=basic", "--ignore=.*"):
        assert f"- {flag}" in opa


def test_opa_starts_only_after_rules_and_admin_networks_pass_check():
    opa, policies = services()["opa"], services()["policies"]
    needs = opa[opa.index("policies:") + 1]
    command = list(
        takewhile(lambda line: line.startswith("- "), policies[policies.index("command:") + 1 :])
    )
    setting = "SAIGONOS_ADMIN_NETWORKS: ${SAIGONOS_ADMIN_NETWORKS:-}"

    assert image_of("policies") == image_of("opa")
    assert command == [
        "- eval",
        "- --fail-defined",
        "- --format=raw",
        "- --ignore=.*",
        "- --data=/policies",
        "- data.saigonos.admin.config_errors[_]",
    ]
    assert "network_mode: none" in policies
    assert needs == "condition: service_completed_successfully"
    assert setting in policies
    assert setting in opa


def test_waf_service_fetches_pinned_coraza_and_checks_zip_and_wasm():
    waf = services()["waf"]
    version = next(line for line in waf if line.startswith("CORAZA_VERSION:"))

    assert image_of("waf") == image_of("jwks")
    assert 'restart: "no"' in waf
    assert re.fullmatch(r'CORAZA_VERSION: "\d+\.\d+\.\d+"', version)
    for key in ("CORAZA_ZIP_SHA256", "CORAZA_WASM_SHA256"):
        assert any(re.fullmatch(rf"{key}: [0-9a-f]{{64}}", line) for line in waf)
    assert [name for name, lines in services().items() if "- waf" in lines] == ["waf"]
    assert 'entrypoint: ["sh", "/config/fetch-coraza.sh"]' in waf


def test_apisix_waits_for_coraza_and_reads_it_read_only():
    apisix = services()["apisix"]
    holders = [name for name, lines in services().items() if any("- wasm:" in x for x in lines)]

    assert apisix[apisix.index("waf:") + 1] == "condition: service_completed_successfully"
    assert "- wasm:/usr/local/apisix/wasm:ro" in apisix
    assert "- wasm:/wasm" in services()["waf"]
    assert sorted(holders) == ["apisix", "waf"]


@pytest.mark.parametrize("name", list(services()))
def test_service_on_docker_network_ignores_search_domain_of_host(name):
    lines = services()[name]
    own_network = not any(line.startswith("network_mode:") for line in lines)

    assert lines.count("dns_search: .") == int(own_network)


def test_services_have_ten_minutes_to_start_and_thirty_seconds_to_answer_each_check():
    assert {setting(name, "start_period") for name in LONG_RUNNING} == {"600s"}
    assert {setting(name, "timeout") for name in LONG_RUNNING} == {"30s"}
    assert {setting(name, "start_interval") for name in LONG_RUNNING} <= {"1s", "2s", "3s"}


def test_apisix_starts_one_worker_per_cpu_up_to_four():
    apisix = services()["apisix"]
    config = (CONFIG / "apisix" / "config.yaml").read_text(encoding="utf-8")
    script = (CONFIG / "apisix" / "start.sh").read_text(encoding="utf-8").splitlines()

    start = '["sh", "/saigonos/run.sh", "bash", "/usr/local/apisix/saigonos/start.sh"]'
    assert f"entrypoint: {start}" in apisix
    assert "- ./config/apisix/start.sh:/usr/local/apisix/saigonos/start.sh:ro" in apisix
    assert "  worker_processes: ${{SAIGONOS_APISIX_WORKERS}}\n" in config
    assert script[-3:] == [
        "cpus=$(nproc)",
        "export SAIGONOS_APISIX_WORKERS=$((cpus < 4 ? cpus : 4))",
        "exec /docker-entrypoint.sh docker-start",
    ]


def test_keycloak_is_built_once_so_new_container_starts_without_building():
    keycloak = services()["keycloak"]
    dockerfile = (files("saigonos") / "stack" / "keycloak" / "Dockerfile").read_text("utf-8")
    bases = re.findall(r"^FROM (\S+)", dockerfile, re.MULTILINE)
    options = ("KC_DB=postgres", "KC_HTTP_RELATIVE_PATH=/auth", "KC_HEALTH_ENABLED=true")

    assert "build: ./keycloak" in keycloak
    assert "pull_policy: build" in keycloak
    assert 'command: ["start", "--optimized", "--import-realm"]' in keycloak
    keycloak_bases = [base for base in bases if base.startswith("quay.io/keycloak/keycloak:")]
    assert len(keycloak_bases) == 2
    assert len(set(keycloak_bases)) == 1
    assert "RUN /opt/keycloak/bin/kc.sh build\n" in dockerfile
    assert "COPY --from=build /opt/keycloak/ /opt/keycloak/\n" in dockerfile
    for option in (*options, "KC_METRICS_ENABLED=true"):
        assert option in dockerfile
        assert not any(line.startswith(f"{option.split('=')[0]}:") for line in keycloak)


def test_keycloak_theme_only_changes_font_downloaded_with_pinned_hash():
    stack = files("saigonos") / "stack"
    dockerfile = (stack / "keycloak" / "Dockerfile").read_text("utf-8")
    core = (stack / "core" / "Dockerfile").read_text("utf-8")
    themes = stack / "keycloak" / "themes" / "saigonos"
    shared = (themes / "common" / "resources" / "css" / "saigonos.css").read_text("utf-8")
    realm = json.loads((stack / "config" / "keycloak" / "realm.json").read_text("utf-8"))
    target = "/opt/keycloak/themes/saigonos/common/resources/fonts/be-vietnam-pro/"

    assert re.search(r"^ARG BE_VIETNAM_PRO_VERSION=\d+\.\d+\.\d+$", dockerfile, re.MULTILINE)
    assert re.search(r"^ARG BE_VIETNAM_PRO_SHA256=[0-9a-f]{64}$", dockerfile, re.MULTILINE)
    assert "sha256sum -c -" in dockerfile
    assert f"COPY --from=font /font/ {target}\n" in dockerfile
    assert re.findall(r"^FROM (\S+) AS font$", dockerfile, re.MULTILINE) == re.findall(
        r"^FROM (\S+)$", core, re.MULTILINE
    )
    assert '"Be Vietnam Pro"' in shared
    for kind, parent in (
        ("login", "keycloak.v2"),
        ("account", "keycloak.v3"),
        ("admin", "keycloak.v2"),
    ):
        properties = (themes / kind / "theme.properties").read_text("utf-8")
        css = (themes / kind / "resources" / "css" / "saigonos.css").read_text("utf-8")
        assert f"parent={parent}\n" in properties
        assert "css/saigonos.css" in properties
        assert '@import url("../../../common/saigonos/css/saigonos.css");' in css
    assert {realm[key] for key in ("loginTheme", "accountTheme", "adminTheme")} == {"saigonos"}
    assert (realm["supportedLocales"], realm["defaultLocale"]) == (["vi"], "vi")


def test_only_apisix_shares_internal_network_with_opa():
    networks = COMPOSE.split("\nnetworks:\n", 1)[1]

    assert sorted(name for name, lines in services().items() if "- policy" in lines) == [
        "apisix",
        "opa",
    ]
    assert "  policy:\n    internal: true\n" in networks


MONITORING = OPTIONAL_SERVICES[MONITORING_PROFILE]


def block(name, key):
    lines = services()[name]
    if f"{key}:" not in lines:
        return []
    return list(takewhile(lambda line: line.startswith("- "), lines[lines.index(f"{key}:") + 1 :]))


def test_monitoring_profile_has_exactly_the_optional_services():
    profiled = [name for name, lines in services().items() if 'profiles: ["monitoring"]' in lines]

    assert sorted(profiled) == sorted(MONITORING)


@pytest.mark.parametrize("name", MONITORING)
def test_monitoring_service_is_pinned_and_publishes_no_port(name):
    lines = services()[name]
    images = image_of(name)

    assert "ports:" not in lines
    if images:
        assert re.fullmatch(r"image: [a-z./-]+:v?\d+\.\d+\.\d+(-musl)?", images[0])
    else:
        assert "build: ./core" in lines


def test_only_socket_proxy_holds_docker_socket_read_only_and_without_privileges():
    proxy = services()["socket-proxy"]
    holders = [name for name, lines in services().items() if any("docker.sock" in x for x in lines)]

    assert holders == ["socket-proxy"]
    assert "- /var/run/docker.sock:/var/run/docker.sock:ro" in proxy
    assert 'cap_drop: ["ALL"]' in proxy
    assert "read_only: true" in proxy
    assert 'security_opt: ["no-new-privileges:true"]' in proxy
    assert block("socket-proxy", "networks") == ["- docker"]
    assert not any(line.startswith("- -allowPOST") or "allowGET=.*" in line for line in proxy)


def test_docker_and_monitoring_networks_are_internal():
    networks = COMPOSE.split("\nnetworks:\n", 1)[1]

    assert "  monitoring:\n    internal: true\n" in networks
    assert "  docker:\n    internal: true\n" in networks
    assert sorted(name for name, lines in services().items() if "- docker" in lines) == sorted(
        name for name in ("socket-proxy", "alloy", "exporter") if name in services()
    )


def test_log_collector_runs_as_user_of_its_image_without_capabilities():
    alloy = services()["alloy"]

    assert 'user: "473:473"' in alloy
    assert 'cap_drop: ["ALL"]' in alloy
    assert "- --disable-reporting" in alloy


def test_loki_reports_nothing_and_checks_readiness_with_static_busybox():
    tools, loki = services()["tools"], services()["loki"]
    config = (files("saigonos") / "stack" / "config" / "loki" / "config.yaml").read_text("utf-8")

    assert 'restart: "no"' in tools
    assert "network_mode: none" in tools
    assert loki[loki.index("tools:") + 1] == "condition: service_completed_successfully"
    assert "- tools:/tools:ro" in loki
    assert "/tools/busybox" in next(line for line in loki if line.startswith("test:"))
    assert "analytics:\n  reporting_enabled: false\n" in config
    assert "retention_period: 168h" in config


def test_grafana_sends_nothing_outside_and_allows_only_keycloak_login():
    grafana = services()["grafana"]
    settings = (
        "GF_ANALYTICS_REPORTING_ENABLED",
        "GF_ANALYTICS_CHECK_FOR_UPDATES",
        "GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES",
        "GF_ANALYTICS_FEEDBACK_LINKS_ENABLED",
        "GF_NEWS_NEWS_FEED_ENABLED",
        "GF_PLUGINS_PLUGIN_ADMIN_ENABLED",
        "GF_PUBLIC_DASHBOARDS_ENABLED",
        "GF_SNAPSHOTS_EXTERNAL_ENABLED",
        "GF_CLOUD_MIGRATION_ENABLED",
        "GF_AUTH_BASIC_ENABLED",
    )

    for setting in settings:
        assert f'{setting}: "false"' in grafana
    for setting in (
        "GF_PLUGINS_PREINSTALL_DISABLED",
        "GF_PLUGINS_PUBLIC_KEY_RETRIEVAL_DISABLED",
        "GF_SECURITY_DISABLE_GRAVATAR",
        "GF_SECURITY_DISABLE_INITIAL_ADMIN_CREATION",
        "GF_AUTH_DISABLE_LOGIN_FORM",
        "GF_AUTH_GENERIC_OAUTH_ROLE_ATTRIBUTE_STRICT",
        "GF_AUTH_GENERIC_OAUTH_USE_PKCE",
    ):
        assert f'{setting}: "true"' in grafana
    assert "GF_SERVER_ROOT_URL: ${SAIGONOS_URL:?}/grafana/" in grafana


def test_grafana_logs_only_warnings_so_queries_of_dashboard_do_not_flood_logs():
    grafana = services()["grafana"]

    assert "GF_LOG_LEVEL: warn" in grafana
    assert "GF_LOG_FILTERS: search-manifest-watcher:error" in grafana


CONFIG = files("saigonos") / "stack" / "config"
SUPERUSER_RESERVED = 3
ADMIN_HEADROOM = 10
EXTRA_CONNECTIONS = {"authenticator": 2, "core_service": 2}


def setting(name, key):
    [line] = [line for line in services()[name] if line.startswith(f"{key}:")]
    return line.split(":", 1)[1].strip().strip('"')


def connection_limits():
    limits = {}
    for migration in sorted(path.name for path in (CONFIG / "postgres" / "migrations").iterdir()):
        text = (CONFIG / "postgres" / "migrations" / migration).read_text(encoding="utf-8")
        limits |= {
            role: int(limit)
            for role, limit in re.findall(r"^ALTER ROLE (\w+) CONNECTION LIMIT (\d+);$", text, re.M)
        }
    return limits


def test_connection_pools_fit_limits_of_roles_and_max_connections():
    operaton = (CONFIG / "operaton" / "production.yml").read_text(encoding="utf-8")
    centrifugo = (CONFIG / "openbao" / "agent" / "centrifugo.ctmpl").read_text(encoding="utf-8")
    pools = {
        "keycloak": int(setting("keycloak", "KC_DB_POOL_MAX_SIZE")),
        "authenticator": int(setting("postgrest", "PGRST_DB_POOL")),
        "operaton": int(re.search(r"\n      maximum-pool-size: (\d+)\n", operaton)[1]),
        "core_service": POOL_SIZE,
        "centrifugo": int(re.search(r"\?pool_max_conns=(\d+)", centrifugo)[1]),
    }
    limits = connection_limits()
    [maximum] = [line for line in block("postgres", "command") if "max_connections=" in line]

    assert set(limits) == set(pools)
    for role, pool in pools.items():
        assert pool + EXTRA_CONNECTIONS.get(role, 0) < limits[role], role
    assert sum(limits.values()) + SUPERUSER_RESERVED + ADMIN_HEADROOM <= int(maximum.split("=")[1])


def test_prometheus_keeps_seven_days_and_reads_metrics_of_services():
    prometheus = services()["prometheus"]
    scrape = (CONFIG / "prometheus" / "prometheus.yml").read_text(encoding="utf-8")
    targets = re.findall(r'- targets: \["([^"]+)"\]', scrape)

    assert "- --storage.tsdb.retention.time=7d" in prometheus
    assert targets == [
        "127.0.0.1:9090",
        "exporter:9100",
        "apisix:9091",
        "keycloak:9000",
        "centrifugo:9000",
        "postgrest:3001",
        "etcd:2379",
        "loki:3100",
        "core:9100",
    ]
    keycloak = (files("saigonos") / "stack" / "keycloak" / "Dockerfile").read_text("utf-8")
    assert "KC_METRICS_ENABLED=true" in keycloak
    assert "PGRST_ADMIN_SERVER_HOST: 0.0.0.0" in services()["postgrest"]
    centrifugo = (CONFIG / "centrifugo" / "config.yaml").read_text(encoding="utf-8")
    assert "prometheus:\n  enabled: true\n" in centrifugo


def test_recorded_totals_start_at_zero_only_while_gateway_answers():
    rules = (CONFIG / "prometheus" / "rules.yml").read_text(encoding="utf-8")
    records = re.findall(r"- record: (\S+)\n\s+expr: (.+)", rules)

    assert [name for name, _ in records] == [
        "saigonos:http_requests:total",
        "saigonos:http_client_errors:total",
        "saigonos:http_server_errors:total",
        "saigonos:waf_denied:total",
        "saigonos:opa_denied:total",
    ]
    for _, expression in records:
        assert expression.endswith(' or sum(up{job="apisix"} == 1) * 0')
    for _, expression in records[:3]:
        assert 'route!="grafana"' in expression
    assert '{denied_by="waf"}' in records[3][1]
    assert '{denied_by="opa"}' in records[4][1]


def test_alloy_ships_logs_of_this_project_only_with_service_label():
    config = (CONFIG / "alloy" / "config.alloy").read_text(encoding="utf-8")

    assert config.count('host             = "tcp://socket-proxy:2375"') == 1
    assert config.count('host          = "tcp://socket-proxy:2375"') == 1
    assert '"com.docker.compose.project=" + sys.env("COMPOSE_PROJECT")' in config
    assert 'values = ["running", "exited"]' in config
    assert 'target_label  = "service"' in config
    assert 'url = "http://loki:3100/loki/api/v1/push"' in config
    assert "COMPOSE_PROJECT: ${COMPOSE_PROJECT_NAME}" in services()["alloy"]


def test_prometheus_starts_after_every_service_it_reads():
    prometheus = services()["prometheus"]
    scrape = (CONFIG / "prometheus" / "prometheus.yml").read_text(encoding="utf-8")
    hosts = {target.split(":")[0] for target in re.findall(r'- targets: \["([^"]+)"\]', scrape)}

    for host in hosts - {"127.0.0.1"}:
        assert prometheus[prometheus.index(f"{host}:") + 1] == "condition: service_healthy"


def test_dashboard_reads_only_provisioned_sources_and_existing_metrics():
    grafana = services()["grafana"]
    dashboard = json.loads((CONFIG / "grafana" / "dashboards" / "saigonos.json").read_text("utf-8"))
    rules = (CONFIG / "prometheus" / "rules.yml").read_text(encoding="utf-8")
    sources = (CONFIG / "grafana" / "provisioning" / "datasources" / "datasources.yaml").read_text(
        encoding="utf-8"
    )
    known = {"apisix_http_status", "saigonos_service_up", "saigonos_service_memory_bytes"}
    known |= {"saigonos_service_cpu_seconds_total", "saigonos_host_cpus"}
    known |= {"saigonos_host_disk_used_bytes", "saigonos_host_disk_available_bytes"}
    known |= {"saigonos_lake_failed_checks_total", "saigonos_lake_files", "saigonos_lake_bytes"}
    known |= set(re.findall(r"- record: (\S+)", rules))

    for panel in dashboard["panels"]:
        assert f"uid: {panel['datasource']['uid']}" in sources
        for target in panel["targets"]:
            if panel["datasource"]["type"] == "prometheus":
                assert (
                    set(re.findall(r"saigonos[:_][a-z_:]+|apisix_[a-z_]+", target["expr"])) <= known
                )
    assert (
        "GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH: /etc/grafana/dashboards/saigonos.json"
        in grafana
    )
    assert "- ./config/grafana/dashboards:/etc/grafana/dashboards:ro" in grafana
