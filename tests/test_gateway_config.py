# SPDX-License-Identifier: Apache-2.0
import json
import re
from importlib.resources import files

import pytest

from saigonos_core.app_gateway import wanted_route
from saigonos_core.manifest import Manifest
from saigonos_core.outbound import REPLY_TIMEOUT

APISIX = files("saigonos") / "stack" / "config" / "apisix"
CONFIG = (APISIX / "config.yaml").read_text(encoding="utf-8")
PLUGIN = (APISIX / "saigonos-waf.lua").read_text(encoding="utf-8")
COMPOSE = (files("saigonos") / "stack" / "compose.yaml").read_text(encoding="utf-8")
WAF = json.loads((APISIX / "global-rules" / "waf.json").read_text(encoding="utf-8"))
DIRECTIVES = WAF["plugins"]["coraza-filter"]["conf"]["directives_map"]["saigonos"]
GUARDED = Manifest.model_validate(
    {
        "name": "nghi-phep",
        "title": "Nghỉ phép",
        "version": "0.1.0",
        "roles": [{"name": "nghi-phep.quan-ly", "description": "Duyệt đơn"}],
        "access": [{"methods": ["POST"], "roles": ["nghi-phep.quan-ly"]}],
    }
)


def section(name):
    block = CONFIG.split(f"\n{name}:\n", 1)[1]
    lines = []
    for line in block.splitlines():
        if line and not line.startswith(" "):
            break
        lines.append(line)
    return lines


def enabled_plugins():
    return [line.removeprefix("  - ") for line in section("plugins") if line.startswith("  - ")]


def wasm_plugin():
    pairs = (line.strip().removeprefix("- ").split(": ", 1) for line in section("wasm")[1:])
    return dict(pair for pair in pairs if len(pair) == 2)


def used_plugins():
    used = set()
    for folder in ("routes", "global-rules"):
        for path in (APISIX / folder).iterdir():
            used |= set(json.loads(path.read_text(encoding="utf-8")).get("plugins", {}))
    return used | set(wanted_route(GUARDED)["plugins"])


def matches(rules, uri):
    for rule in rules:
        negated = len(rule) == 4
        _, *operator, pattern = rule
        assert operator[-1] == "~~"
        if bool(re.search(pattern, uri)) == negated:
            return False
    return True


def test_gateway_enables_exactly_the_plugins_that_routes_and_apps_use():
    assert set(enabled_plugins()) | {wasm_plugin()["name"]} == used_plugins()


def test_stream_plugins_are_turned_off():
    assert "stream_plugins: []" in CONFIG.splitlines()


def test_coraza_runs_in_rewrite_phase_right_after_plugin_that_hands_it_the_body():
    coraza = wasm_plugin()
    priority = int(re.search(r"priority = (\d+),", PLUGIN)[1])

    assert coraza["name"] == "coraza-filter"
    assert coraza["http_request_phase"] == "rewrite"
    assert int(coraza["priority"]) == priority - 1
    assert coraza["file"] == "/usr/local/apisix/wasm/coraza-proxy-wasm.wasm"
    assert 'ngx.var.wasm_process_req_body = "on"' in PLUGIN


@pytest.mark.parametrize(
    "uri",
    [
        "/api",
        "/api/",
        "/api/notes",
        "/apps/thu/",
        "/apps/thu/api/notes",
        "/core",
        "/core/files",
        "/core/public/phan-anh/phan_anh",
        "/core/public/phan-anh/phan_anh/result",
        "/core/public/phan-anh/phan_anh/files/khac",
        "/console/",
        "/console/api/jobs",
        "/console/api/packages/0b9c/parts/0/khac",
        "/console/api/drafts/7/logo/logo-1.png",
        "/portal/",
    ],
)
def test_waf_checks_paths_of_core(uri):
    for plugin in WAF["plugins"].values():
        assert matches(plugin["_meta"]["filter"], uri)


@pytest.mark.parametrize(
    "uri",
    [
        "/core/files/0b9c/content",
        "/core/public/phan-anh/phan_anh/files",
        "/console/api/packages/0b9c/parts/12",
        "/console/api/drafts/7/files/sheet/abc",
        "/console/api/drafts/7/logo",
        "/auth/realms/saigonos",
        "/auth/admin/saigonos/console/",
        "/operaton/app/cockpit/",
        "/realtime/connection/websocket",
        "/apisix",
        "/corex",
    ],
)
def test_waf_leaves_file_content_login_workflow_and_realtime_alone(uri):
    for plugin in WAF["plugins"].values():
        assert not matches(plugin["_meta"]["filter"], uri)


@pytest.mark.parametrize(
    ("uri", "skipped"),
    [
        ("/core/ext/tro-ly/ai/chat/completions", True),
        ("/core/ext/", True),
        ("/core/ext", False),
        ("/core/extra/ai", False),
        ("/core/files", False),
        ("/apps/thu/core/ext/ai", False),
        ("/api/core/ext/ai", False),
        ("/console/api/drafts", True),
        ("/console/api/drafts/12", True),
        ("/console/api/draftsman", False),
        ("/console/api/jobs", False),
        ("/apps/thu/console/api/drafts", False),
    ],
)
def test_waf_skips_body_only_of_external_calls_and_drafts_of_console(uri, skipped):
    pattern = re.search(r'local UNREAD = "([^"]+)"', PLUGIN)[1]

    assert bool(re.search(pattern, uri)) == skipped


@pytest.mark.parametrize(
    ("uri", "trusted"),
    [
        ("/api", True),
        ("/api/notes", True),
        ("/apps/thu/api", True),
        ("/apps/thu/api/rpc/gui-don", True),
        ("/apps/thu/", False),
        ("/apps/thu/apix", False),
        ("/apps/api/app.js", False),
        ("/apix", False),
        ("/core/files", False),
        ("/core/api/notes", False),
    ],
)
def test_waf_trusts_column_names_only_in_calls_to_data_api(uri, trusted):
    pattern = re.search(r'local DATA_API = "([^"]+)"', PLUGIN)[1]

    assert bool(re.search(pattern, uri)) == trusted


def test_waf_plugin_clears_headers_of_caller_before_marking_call():
    skip = PLUGIN.split("local function skip(ctx, header, pattern)\n", 1)[1].split("\nend\n", 1)[0]
    clear = "core.request.set_header(ctx, header, nil)"
    check = 'ngx.re.find(ngx.var.uri, pattern, "jo")'
    mark = 'core.request.set_header(ctx, header, "skip")'
    hand_over = PLUGIN.index('ngx.var.wasm_process_req_body = "on"')

    assert 'local BODY_CHECK = "X-SaigonOS-Waf-Body"' in PLUGIN
    assert 'local COLUMN_CHECK = "X-SaigonOS-Waf-Columns"' in PLUGIN
    assert skip.index(clear) < skip.index(check) < skip.index(mark)
    assert PLUGIN.index("    skip(ctx, BODY_CHECK, UNREAD)\n") < hand_over
    assert PLUGIN.index("    skip(ctx, COLUMN_CHECK, DATA_API)\n") < hand_over


def test_waf_turns_off_body_check_only_for_marked_calls_before_loading_crs():
    [rule] = [line for line in DIRECTIVES if "X-SaigonOS-Waf-Body" in line]

    assert rule == (
        'SecRule REQUEST_HEADERS:X-SaigonOS-Waf-Body "@streq skip" '
        '"id:1002,phase:1,pass,nolog,ctl:requestBodyAccess=Off"'
    )
    assert DIRECTIVES.index(rule) < DIRECTIVES.index("Include @owasp_crs/*.conf")


def test_waf_drops_only_command_rules_for_column_names_of_marked_calls_before_loading_crs():
    [rule] = [line for line in DIRECTIVES if "X-SaigonOS-Waf-Columns" in line]
    condition, actions = rule.rsplit(' "', 1)

    assert condition == 'SecRule REQUEST_HEADERS:X-SaigonOS-Waf-Columns "@streq skip"'
    assert actions.removesuffix('"').split(",") == [
        "id:1003",
        "phase:1",
        "pass",
        "nolog",
        "ctl:ruleRemoveTargetById=932000-932999;ARGS_GET:select",
        "ctl:ruleRemoveTargetById=932000-932999;ARGS_GET:order",
        "ctl:ruleRemoveTargetById=932000-932999;ARGS_GET:columns",
        "ctl:ruleRemoveTargetById=932000-932999;ARGS_GET:on_conflict",
    ]
    assert DIRECTIVES.index(rule) < DIRECTIVES.index("Include @owasp_crs/*.conf")


def test_waf_mode_and_engine_come_from_env():
    assert WAF["plugins"]["saigonos-waf"]["mode"] == "${SAIGONOS_WAF_MODE}"
    assert DIRECTIVES[1] == "SecRuleEngine ${SAIGONOS_WAF_ENGINE}"


def test_waf_loads_crs_after_its_setup_and_allows_methods_of_api():
    setup = DIRECTIVES.index("Include @crs-setup-conf")
    rules = DIRECTIVES.index("Include @owasp_crs/*.conf")
    methods = next(index for index, line in enumerate(DIRECTIVES) if "tx.allowed_methods" in line)

    assert DIRECTIVES[0] == "Include @recommended-conf"
    assert setup < methods < rules
    assert "GET HEAD POST OPTIONS PUT PATCH DELETE" in DIRECTIVES[methods]


def test_waf_removes_only_rule_against_address_as_host_after_loading_crs():
    removed = [line for line in DIRECTIVES if line.startswith("SecRuleRemove")]

    assert removed == ["SecRuleRemoveById 920350"]
    assert DIRECTIVES.index(removed[0]) > DIRECTIVES.index("Include @owasp_crs/*.conf")


def test_waf_skips_crs_rules_only_for_issuer_of_system_before_loading_crs():
    [exclusion] = [line for line in DIRECTIVES if "ARGS_GET:iss" in line]

    assert exclusion == (
        'SecRule ARGS_GET:iss "@streq ${SAIGONOS_WAF_ISSUER}" '
        '"id:1001,phase:1,pass,nolog,ctl:ruleRemoveTargetByTag=OWASP_CRS;ARGS_GET:iss"'
    )
    assert DIRECTIVES.index(exclusion) < DIRECTIVES.index("Include @owasp_crs/*.conf")


def test_routes_service_fills_issuer_of_system_into_waf_rule():
    loader = (APISIX / "load-routes.lua").read_text(encoding="utf-8")
    routes = COMPOSE.split("\n  routes:\n", 1)[1].split("\n\n", 1)[0]

    assert "SAIGONOS_URL: ${SAIGONOS_URL:?}" in routes
    assert (
        'SAIGONOS_WAF_ISSUER = (os.getenv("SAIGONOS_URL") or "") .. "/auth/realms/saigonos"'
        in loader
    )
    assert '"%${(SAIGONOS_[A-Z_]+)}", values' in loader


def test_coraza_and_plugin_share_one_body_limit():
    limit = int(re.search(r"local LIMIT = (\d+)", PLUGIN)[1])

    assert f"SecRequestBodyLimit {limit}" in DIRECTIVES
    assert f"SecRequestBodyInMemoryLimit {limit}" in DIRECTIVES
    assert "SecResponseBodyAccess Off" in DIRECTIVES


def test_routes_service_loads_global_rules_with_block_as_default_mode():
    routes = COMPOSE.split("\n  routes:\n", 1)[1].split("\n\n", 1)[0]

    assert "SAIGONOS_WAF_MODE: ${SAIGONOS_WAF_MODE:-block}" in routes
    assert "/config/routes/*.json /config/global-rules/*.json" in routes


def test_prometheus_counts_every_request_of_gateway():
    rule = json.loads((APISIX / "global-rules" / "prometheus.json").read_text(encoding="utf-8"))

    assert rule == {"plugins": {"prometheus": {}}}


def test_metrics_are_exported_inside_docker_networks_only_with_label_of_denial():
    attributes = "\n".join(section("plugin_attr"))

    assert "    export_addr:\n      ip: 0.0.0.0\n      port: 9091\n" in attributes
    assert "    refresh_interval: 5\n" in attributes
    assert "          - denied_by: $sent_http_x_saigonos_denied_by" in attributes
    assert "9091" not in COMPOSE


def test_core_route_waits_longer_than_core_waits_for_external_service():
    route = json.loads((APISIX / "routes" / "core.json").read_text(encoding="utf-8"))

    assert route["upstream"]["timeout"] == {"connect": 60, "send": 60, "read": 300}
    assert route["upstream"]["timeout"]["read"] > REPLY_TIMEOUT


def test_gateway_closes_idle_upstream_connections_before_core_does():
    gateway = re.search(r"\n    upstream:\n      keepalive_timeout: (\d+)s\n", CONFIG)
    dockerfile = (files("saigonos") / "stack" / "core" / "Dockerfile").read_text(encoding="utf-8")
    command = json.loads(dockerfile.split("\nCMD ", 1)[1])
    core = int(command[command.index("--timeout-keep-alive") + 1])

    assert gateway is not None
    assert int(gateway[1]) == 20
    assert core > int(gateway[1])


def test_waf_and_opa_mark_the_requests_they_refuse():
    policies = files("saigonos") / "stack" / "config" / "opa"

    assert 'core.response.set_header("X-SaigonOS-Denied-By", "waf")' in PLUGIN
    for name in ("admin.rego", "apps.rego"):
        assert '"X-SaigonOS-Denied-By": "opa"' in (policies / name).read_text(encoding="utf-8")


def test_console_route_checks_token_then_asks_opa_like_admin_pages():
    route = json.loads((APISIX / "routes" / "console.json").read_text(encoding="utf-8"))
    core = json.loads((APISIX / "routes" / "core.json").read_text(encoding="utf-8"))
    operaton = json.loads((APISIX / "routes" / "operaton.json").read_text(encoding="utf-8"))

    limited = route["plugins"]["limit-count"]["_meta"]

    assert route["uris"] == ["/console", "/console/*"]
    assert route["plugins"] == {
        "openid-connect": core["plugins"]["openid-connect"],
        "limit-count": {"_meta": limited} | core["plugins"]["limit-count"],
        "opa": operaton["plugins"]["opa"],
    }
    assert matches(limited["filter"], "/console/api/apps")
    assert not matches(limited["filter"], "/console/assets/console/js/app/main.js")
    assert route["upstream"]["nodes"] == {"core:8000": 1}


def test_grafana_route_follows_monitoring_profile_and_asks_opa_like_admin_pages():
    route = json.loads((APISIX / "routes" / "grafana.json").read_text(encoding="utf-8"))
    operaton = json.loads((APISIX / "routes" / "operaton.json").read_text(encoding="utf-8"))

    assert route["labels"] == {"saigonos.profile": "monitoring"}
    assert route["uris"] == ["/grafana", "/grafana/*"]
    assert route["enable_websocket"] is True
    assert route["plugins"] == {"opa": operaton["plugins"]["opa"]}
    assert route["upstream"]["nodes"] == {"grafana:3000": 1}


def test_root_route_redirects_to_default_app_or_portal():
    route = json.loads((APISIX / "routes" / "default-app.json").read_text(encoding="utf-8"))
    loader = (APISIX / "load-routes.lua").read_text(encoding="utf-8")
    routes = COMPOSE.split("\n  routes:\n", 1)[1].split("\n\n", 1)[0]

    assert route["uri"] == "/"
    assert route["plugins"] == {"redirect": {"uri": "${SAIGONOS_FIRST_PAGE}", "ret_code": 302}}
    assert "upstream" not in route
    assert "SAIGONOS_DEFAULT_APP: ${SAIGONOS_DEFAULT_APP:-}" in routes
    assert '"/apps/" .. default_app .. "/" or "/portal/"' in loader


def test_portal_route_serves_pages_without_asking_for_token():
    route = json.loads((APISIX / "routes" / "portal.json").read_text(encoding="utf-8"))

    assert route["uris"] == ["/portal", "/portal/*"]
    assert "plugins" not in route
    assert route["upstream"]["nodes"] == {"core:8000": 1}


def test_routes_and_realm_services_know_which_profiles_are_on():
    loader = (APISIX / "load-routes.lua").read_text(encoding="utf-8")
    realm = (files("saigonos") / "stack" / "config" / "keycloak" / "setup-realm.lua").read_text(
        encoding="utf-8"
    )

    assert 'labels["saigonos.profile"]' in loader
    assert 'send("DELETE", url)' in loader
    for script in (loader, realm):
        assert 'os.getenv("SAIGONOS_PROFILES")' in script
    for service in ("routes", "realm"):
        block = COMPOSE.split(f"\n  {service}:\n", 1)[1].split("\n\n", 1)[0]
        assert "SAIGONOS_PROFILES: ${COMPOSE_PROFILES:-}" in block
    template = files("saigonos") / "stack" / "config" / "openbao" / "agent" / "realm.ctmpl"
    assert "GRAFANA_CLIENT_SECRET='" in template.read_text(encoding="utf-8")
