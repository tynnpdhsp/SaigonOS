-- SPDX-License-Identifier: Apache-2.0
local http = require("resty.http")
local cjson = require("cjson")

cjson.decode_array_with_array_mt(true)

local REALM = "saigonos"
local MASTER = "master"
local SCOPE = "roles"
local BASIC_SCOPE = "basic"
local REFERENCE = "default.reference.value"
local MAX_AGE = "default.reference.maxAge"
local DEFAULT_SESSION_MAX = 36000
local ATTRIBUTE = {
    name = "unit",
    displayName = "Đơn vị",
    permissions = { view = { "admin", "user" }, edit = { "admin" } },
    validations = { length = { max = 255 } },
    multivalued = false,
}
local MAPPER = {
    name = "unit",
    protocol = "openid-connect",
    protocolMapper = "oidc-usermodel-attribute-mapper",
    config = {
        ["user.attribute"] = "unit",
        ["claim.name"] = "unit",
        ["jsonType.label"] = "String",
        ["access.token.claim"] = "true",
        ["id.token.claim"] = "true",
        ["userinfo.token.claim"] = "true",
        ["introspection.token.claim"] = "true",
    },
}
local AUDIENCE_MAPPER = {
    name = "audience saigonos",
    protocol = "openid-connect",
    protocolMapper = "oidc-audience-mapper",
    config = {
        ["included.custom.audience"] = "saigonos",
        ["access.token.claim"] = "true",
        ["id.token.claim"] = "false",
        ["introspection.token.claim"] = "true",
    },
}
local AMR_MAPPER = {
    name = "amr",
    protocol = "openid-connect",
    protocolMapper = "oidc-amr-mapper",
    config = {
        ["access.token.claim"] = "true",
        ["id.token.claim"] = "true",
        ["lightweight.claim"] = "true",
    },
}
local REFERENCES = {
    {
        flow = "saigonos browser forms",
        provider = "auth-username-password-form",
        alias = "saigonos password reference",
        value = "pwd",
    },
    {
        flow = "saigonos browser admin otp",
        provider = "auth-otp-form",
        alias = "saigonos admin otp reference",
        value = "otp",
    },
    {
        flow = "saigonos browser optional otp",
        provider = "auth-otp-form",
        alias = "saigonos optional otp reference",
        value = "otp",
    },
}

local OPERATON = "operaton"
local GRAFANA = "grafana"
local CONSOLE = "console"
local PORTAL = "portal"
local ADMIN_API_SCOPE = "kc-admin-api"
local MONITORING = "monitoring"
local PROFILE = "saigonos.profile"
local OPERATON_FLOW = "saigonos operaton"
local NOT_ADMIN_FLOW = "saigonos operaton not admin"
local ADMIN_ONLY = "saigonos-operaton-admin-only"
local ADMIN_ONLY_TEXTS = {
    { locale = "vi", text = "Chỉ tài khoản quản trị mới vào được trang này." },
    { locale = "en", text = "Only administrator accounts can open this page." },
}
local OPERATON_STEPS = {
    {
        provider = "auth-username-password-form",
        requirement = "REQUIRED",
        config_alias = OPERATON_FLOW .. " password reference",
        config = { [REFERENCE] = "pwd" },
    },
    { flow = NOT_ADMIN_FLOW, requirement = "CONDITIONAL" },
    {
        parent = NOT_ADMIN_FLOW,
        provider = "conditional-user-role",
        requirement = "REQUIRED",
        config_alias = NOT_ADMIN_FLOW .. " role",
        config = { condUserRole = "admin", negate = "true" },
    },
    {
        parent = NOT_ADMIN_FLOW,
        provider = "deny-access-authenticator",
        requirement = "REQUIRED",
        config_alias = NOT_ADMIN_FLOW .. " message",
        config = { denyErrorMessage = ADMIN_ONLY },
    },
    {
        provider = "auth-otp-form",
        requirement = "REQUIRED",
        config_alias = OPERATON_FLOW .. " otp reference",
        config = { [REFERENCE] = "otp" },
    },
}
local SECURITY_MARK = "saigonos.security"
local LANGUAGE_MARK = "saigonos.language"
local LANGUAGE = "vi"
local OLD_LANGUAGES = { LANGUAGE, "en" }
local THEME_MARK = "saigonos.theme"
local THEME = "saigonos"
local THEME_SETTINGS = { "loginTheme", "accountTheme", "adminTheme" }
local EVENTS_KEPT = 365 * 24 * 3600
local PASSWORD_POLICY = "length(8) and upperCase(1) and lowerCase(1) and digits(1) "
    .. "and specialChars(1) and notUsername and forceExpiredPasswordChange(90)"
local LOCKOUT = {
    failureFactor = { 30, 5 },
    waitIncrementSeconds = { 60, 900 },
    maxFailureWaitSeconds = { 900, 900 },
}
local GROUPS_MAPPER = {
    name = "groups",
    protocol = "openid-connect",
    protocolMapper = "oidc-usermodel-realm-role-mapper",
    config = {
        ["claim.name"] = "groups",
        ["multivalued"] = "true",
        ["jsonType.label"] = "String",
        ["access.token.claim"] = "false",
        ["id.token.claim"] = "true",
        ["userinfo.token.claim"] = "true",
        ["introspection.token.claim"] = "false",
    },
}

local ADMIN_USERNAME = os.getenv("KEYCLOAK_ADMIN_USERNAME")
local RECOVERY_USERNAME = os.getenv("KEYCLOAK_RECOVERY_USERNAME")
local keycloak_url = os.getenv("KEYCLOAK_URL")
local admin_password = os.getenv("KEYCLOAK_ADMIN_PASSWORD")
local master_frontend_url = os.getenv("MASTER_FRONTEND_URL")
local saigonos_url = os.getenv("SAIGONOS_URL")
local operaton_secret = os.getenv("OPERATON_CLIENT_SECRET")
local grafana_secret = os.getenv("GRAFANA_CLIENT_SECRET")
local profiles = {}
for profile in (os.getenv("SAIGONOS_PROFILES") or ""):gmatch("[^,%s]+") do
    profiles[profile] = true
end
local token

local function fail(message)
    io.stderr:write(message, "\n")
    os.exit(1)
end

local function send(method, path, body, content_type)
    local headers = { ["Content-Type"] = content_type or "application/json" }
    if token then
        headers["Authorization"] = "Bearer " .. token
    end
    local response, err = http.new():request_uri(keycloak_url .. path, {
        method = method,
        body = body,
        headers = headers,
    })
    if not response then
        fail("Không kết nối được Keycloak: " .. err)
    end
    return response
end

local function call(method, path, data)
    local admin_path = "/admin/realms/" .. path
    local response = send(method, admin_path, data and cjson.encode(data))
    if response.status >= 300 then
        fail("Keycloak từ chối lời gọi " .. method .. " " .. admin_path .. ": " .. response.body)
    end
    return response.body ~= "" and cjson.decode(response.body) or nil
end

local function find(items, name)
    for _, item in ipairs(items or {}) do
        if item.name == name then
            return item
        end
    end
end

local function try_log_in(username)
    token = nil
    local form = ngx.encode_args({
        grant_type = "password",
        client_id = "admin-cli",
        username = username,
        password = admin_password,
    })
    local path = "/realms/master/protocol/openid-connect/token"
    local response = send("POST", path, form, "application/x-www-form-urlencoded")
    if response.body:find('"invalid_grant"', 1, true) then
        return false
    end
    if response.status ~= 200 then
        fail("Không đăng nhập được realm master của Keycloak: " .. response.body)
    end
    token = cjson.decode(response.body).access_token
    return true
end

local function log_in()
    if not try_log_in(ADMIN_USERNAME) then
        fail(
            "Keycloak từ chối mật khẩu của tài khoản admin trong realm master. "
                .. "Mật khẩu này khác giá trị KEYCLOAK_ADMIN_PASSWORD trong OpenBao. "
                .. "Hãy chạy saigonos keys reset để đặt lại."
        )
    end
end

local function master_user(username)
    return call("GET", MASTER .. "/users?exact=true&username=" .. ngx.escape_uri(username))[1]
end

-- Tài khoản tạm do lệnh saigonos keys reset tạo, chỉ dùng để đặt lại mật khẩu của admin
local function recover_admin()
    if not try_log_in(RECOVERY_USERNAME) then
        return
    end
    local admin = master_user(ADMIN_USERNAME)
    if not admin then
        fail("Realm " .. MASTER .. " của Keycloak không có tài khoản " .. ADMIN_USERNAME)
    end
    local credential = { type = "password", temporary = false, value = admin_password }
    call("PUT", MASTER .. "/users/" .. admin.id .. "/reset-password", credential)
    call("DELETE", MASTER .. "/attack-detection/brute-force/users/" .. admin.id)
    print("Đã đặt lại mật khẩu của tài khoản " .. ADMIN_USERNAME .. " theo giá trị trong OpenBao")
end

local function drop_recovery_account()
    local account = master_user(RECOVERY_USERNAME)
    if account then
        call("DELETE", MASTER .. "/users/" .. account.id)
    end
end

local function secure_master()
    local master = call("GET", MASTER)
    local attributes = master.attributes or {}
    local changes = {}
    local messages = {}
    if attributes.frontendUrl ~= master_frontend_url then
        attributes.frontendUrl = master_frontend_url
        changes.attributes = attributes
        table.insert(messages, "Đã đặt Frontend URL của realm " .. MASTER .. " là " .. master_frontend_url)
    end
    if not master.bruteForceProtected then
        changes.bruteForceProtected = true
        table.insert(messages, "Đã bật chặn đăng nhập sai nhiều lần cho realm " .. MASTER)
    end
    if next(changes) == nil then
        print("Realm " .. MASTER .. " không cần thay đổi")
        return
    end
    call("PUT", MASTER, changes)
    for _, message in ipairs(messages) do
        print(message)
    end
    if changes.attributes then
        log_in()
    end
end

local function unset(value)
    return value == nil or value == cjson.null or value == "" or value == 0 or value == "0"
end

local function secure_realm()
    local realm = call("GET", REALM)
    local attributes = realm.attributes or {}
    if attributes[SECURITY_MARK] == "1" then
        return false
    end
    local changes = {}
    local messages = {}
    if unset(realm.passwordPolicy) then
        changes.passwordPolicy = PASSWORD_POLICY
        table.insert(messages, "Đã đặt chính sách mật khẩu cho realm " .. REALM)
    end
    local lockout = false
    for key, values in pairs(LOCKOUT) do
        if realm[key] == nil or realm[key] == values[1] then
            changes[key] = values[2]
            lockout = true
        end
    end
    if lockout then
        table.insert(messages, "Đã đặt khóa tạm 15 phút sau 5 lần đăng nhập sai cho realm " .. REALM)
    end
    if not realm.eventsEnabled and unset(realm.eventsExpiration) then
        changes.eventsEnabled = true
        changes.eventsExpiration = EVENTS_KEPT
        table.insert(messages, "Đã bật lưu sự kiện đăng nhập trong 365 ngày cho realm " .. REALM)
    end
    if not realm.adminEventsEnabled and unset(attributes.adminEventsExpiration) then
        changes.adminEventsEnabled = true
        changes.adminEventsDetailsEnabled = true
        attributes.adminEventsExpiration = tostring(EVENTS_KEPT)
        table.insert(messages, "Đã bật lưu sự kiện quản trị trong 365 ngày cho realm " .. REALM)
    end
    attributes[SECURITY_MARK] = "1"
    changes.attributes = attributes
    call("PUT", REALM, changes)
    for _, message in ipairs(messages) do
        print(message)
    end
    return #messages > 0
end

local function same_items(list, wanted)
    if type(list) ~= "table" or #list ~= #wanted then
        return false
    end
    local seen = {}
    for _, item in ipairs(list) do
        seen[item] = true
    end
    for _, item in ipairs(wanted) do
        if not seen[item] then
            return false
        end
    end
    return true
end

local function set_language()
    local realm = call("GET", REALM)
    local attributes = realm.attributes or {}
    if attributes[LANGUAGE_MARK] == "1" then
        return false
    end
    local older = realm.internationalizationEnabled == true
        and realm.defaultLocale == LANGUAGE
        and same_items(realm.supportedLocales, OLD_LANGUAGES)
    attributes[LANGUAGE_MARK] = "1"
    local changes = { attributes = attributes }
    if older then
        changes.supportedLocales = { LANGUAGE }
    end
    call("PUT", REALM, changes)
    if older then
        print("Đã đặt tiếng Việt là ngôn ngữ duy nhất của realm " .. REALM)
    end
    return older
end

local function set_theme()
    local realm = call("GET", REALM)
    local attributes = realm.attributes or {}
    if attributes[THEME_MARK] == "1" then
        return false
    end
    attributes[THEME_MARK] = "1"
    local changes = { attributes = attributes }
    local changed = false
    for _, setting in ipairs(THEME_SETTINGS) do
        if unset(realm[setting]) then
            changes[setting] = THEME
            changed = true
        end
    end
    call("PUT", REALM, changes)
    if changed then
        print("Đã đặt theme " .. THEME .. " có font tiếng Việt cho realm " .. REALM)
    end
    return changed
end

local function add_attribute()
    local profile = call("GET", REALM .. "/users/profile")
    if find(profile.attributes, ATTRIBUTE.name) then
        return false
    end
    table.insert(profile.attributes, ATTRIBUTE)
    call("PUT", REALM .. "/users/profile", profile)
    print("Đã thêm thuộc tính " .. ATTRIBUTE.name .. " vào user profile của realm " .. REALM)
    return true
end

local function find_scope(name)
    local scope = find(call("GET", REALM .. "/client-scopes"), name)
    if not scope then
        fail("Realm " .. REALM .. " không có client scope " .. name)
    end
    return scope
end

local function add_mapper(scope)
    if find(scope.protocolMappers, MAPPER.name) then
        return false
    end
    call("POST", REALM .. "/client-scopes/" .. scope.id .. "/protocol-mappers/models", MAPPER)
    print("Đã thêm mapper " .. MAPPER.name .. " vào client scope " .. SCOPE .. " của realm " .. REALM)
    return true
end

local function flow_path(alias)
    return REALM .. "/authentication/flows/" .. ngx.escape_uri(alias)
end

local function find_flow()
    for _, flow in ipairs(call("GET", REALM .. "/authentication/flows")) do
        if flow.alias == OPERATON_FLOW then
            return flow
        end
    end
end

local function step_matches(step, execution)
    local name = step.flow and execution.displayName or execution.providerId
    if
        execution.level ~= (step.parent and 1 or 0)
        or execution.requirement ~= step.requirement
        or (step.flow ~= nil) ~= (execution.authenticationFlow == true)
        or name ~= (step.flow or step.provider)
    then
        return false
    end
    if not step.config then
        return true
    end
    if not execution.authenticationConfig then
        return false
    end
    local config = call("GET", REALM .. "/authentication/config/" .. execution.authenticationConfig)
    for key, value in pairs(step.config) do
        if (config.config or {})[key] ~= value then
            return false
        end
    end
    return true
end

local function flow_matches()
    local executions = call("GET", flow_path(OPERATON_FLOW) .. "/executions")
    if #executions ~= #OPERATON_STEPS then
        return false
    end
    for index, step in ipairs(OPERATON_STEPS) do
        if not step_matches(step, executions[index]) then
            return false
        end
    end
    return true
end

local function build_flow()
    call("POST", REALM .. "/authentication/flows", {
        alias = OPERATON_FLOW,
        description = "Đăng nhập Operaton, chỉ dành cho vai trò admin và bắt buộc OTP",
        providerId = "basic-flow",
        topLevel = true,
        builtIn = false,
    })
    for _, step in ipairs(OPERATON_STEPS) do
        local parent = step.parent or OPERATON_FLOW
        if step.flow then
            call("POST", flow_path(parent) .. "/executions/flow", {
                alias = step.flow,
                description = "Từ chối người dùng không có vai trò admin",
                provider = "registration-page-form",
                type = "basic-flow",
            })
        else
            call("POST", flow_path(parent) .. "/executions/execution", { provider = step.provider })
        end
        local executions = call("GET", flow_path(parent) .. "/executions")
        local execution = executions[#executions]
        execution.requirement = step.requirement
        call("PUT", flow_path(parent) .. "/executions", execution)
        if step.config then
            call("POST", REALM .. "/authentication/executions/" .. execution.id .. "/config", {
                alias = step.config_alias,
                config = step.config,
            })
        end
    end
    local flow = find_flow()
    if not flow or not flow_matches() then
        fail("Không tạo được luồng đăng nhập " .. OPERATON_FLOW .. " của realm " .. REALM)
    end
    return flow.id
end

local function add_texts()
    local added = false
    for _, entry in ipairs(ADMIN_ONLY_TEXTS) do
        local path = REALM .. "/localization/" .. entry.locale
        if call("GET", path)[ADMIN_ONLY] == nil then
            local key_path = "/admin/realms/" .. path .. "/" .. ADMIN_ONLY
            local response = send("PUT", key_path, entry.text, "text/plain; charset=utf-8")
            if response.status >= 300 then
                fail("Keycloak từ chối việc thêm thông báo " .. ADMIN_ONLY .. ": " .. response.body)
            end
            print("Đã thêm thông báo " .. ADMIN_ONLY .. " (" .. entry.locale .. ") vào realm " .. REALM)
            added = true
        end
    end
    return added
end

local function find_client(client_id)
    local clients = call("GET", REALM .. "/clients?clientId=" .. client_id)
    return clients[1]
end

local function operaton_settings(flow_id)
    return {
        protocol = "openid-connect",
        publicClient = false,
        clientAuthenticatorType = "client-secret",
        secret = operaton_secret,
        standardFlowEnabled = true,
        implicitFlowEnabled = false,
        directAccessGrantsEnabled = false,
        serviceAccountsEnabled = false,
        rootUrl = saigonos_url .. "/operaton",
        baseUrl = "/app/",
        redirectUris = { saigonos_url .. "/operaton/login/oauth2/code/" .. OPERATON },
        webOrigins = setmetatable({}, cjson.array_mt),
        attributes = { ["pkce.code.challenge.method"] = "S256" },
        authenticationFlowBindingOverrides = { browser = flow_id },
    }
end

local function grafana_settings(flow_id)
    return {
        protocol = "openid-connect",
        publicClient = false,
        clientAuthenticatorType = "client-secret",
        secret = grafana_secret,
        standardFlowEnabled = true,
        implicitFlowEnabled = false,
        directAccessGrantsEnabled = false,
        serviceAccountsEnabled = false,
        rootUrl = saigonos_url .. "/grafana",
        baseUrl = "/",
        redirectUris = { saigonos_url .. "/grafana/login/generic_oauth" },
        webOrigins = setmetatable({}, cjson.array_mt),
        attributes = {
            ["pkce.code.challenge.method"] = "S256",
            ["post.logout.redirect.uris"] = saigonos_url .. "/grafana/login",
            [PROFILE] = MONITORING,
        },
        authenticationFlowBindingOverrides = { browser = flow_id },
    }
end

local function page_settings(path, flow_id)
    local page = saigonos_url .. path
    return {
        protocol = "openid-connect",
        publicClient = true,
        standardFlowEnabled = true,
        implicitFlowEnabled = false,
        directAccessGrantsEnabled = false,
        serviceAccountsEnabled = false,
        fullScopeAllowed = false,
        rootUrl = page,
        baseUrl = page,
        redirectUris = { page },
        webOrigins = setmetatable({}, cjson.array_mt),
        attributes = {
            ["pkce.code.challenge.method"] = "S256",
            ["post.logout.redirect.uris"] = page,
        },
        authenticationFlowBindingOverrides = flow_id and { browser = flow_id },
    }
end

local function console_settings(flow_id)
    return page_settings("/console/", flow_id)
end

local function portal_settings()
    return page_settings("/portal/")
end

local ADMIN_CLIENTS = {
    {
        client_id = OPERATON,
        name = "Operaton",
        description = "Cockpit, Tasklist và Admin của Operaton",
        settings = operaton_settings,
        mapper = GROUPS_MAPPER,
    },
    {
        client_id = GRAFANA,
        name = "Grafana",
        description = "Bảng theo dõi, metrics và log của hệ thống",
        settings = grafana_settings,
        profile = MONITORING,
        mapper = GROUPS_MAPPER,
    },
    {
        client_id = CONSOLE,
        name = "SaigonOS",
        description = "Console quản trị của lõi",
        settings = console_settings,
        realm_roles = { "authenticated", "admin" },
        client_scope = ADMIN_API_SCOPE,
    },
}

local PORTAL_CLIENT = {
    client_id = PORTAL,
    name = "SaigonOS",
    description = "Trang cổng liệt kê các ứng dụng của người đăng nhập",
    settings = portal_settings,
    realm_roles = { "authenticated" },
}

local function differs(current, wanted)
    if type(wanted) ~= "table" then
        return current ~= wanted
    end
    if type(current) ~= "table" then
        return true
    end
    if getmetatable(wanted) == cjson.array_mt or #wanted > 0 then
        return cjson.encode(current) ~= cjson.encode(wanted)
    end
    for key, value in pairs(wanted) do
        if differs(current[key], value) then
            return true
        end
    end
    return false
end

local function setup_mapper(scope, wanted)
    local path = REALM .. "/client-scopes/" .. scope.id .. "/protocol-mappers/models"
    local name = wanted.name
    local mapper = find(scope.protocolMappers, name)
    if not mapper then
        call("POST", path, wanted)
        print("Đã thêm mapper " .. name .. " vào client scope " .. scope.name .. " của realm " .. REALM)
        return true
    end
    local kind = wanted.protocolMapper
    if mapper.protocolMapper == kind and not differs(mapper.config, wanted.config) then
        return false
    end
    call("PUT", path .. "/" .. mapper.id, {
        id = mapper.id,
        name = name,
        protocol = wanted.protocol,
        protocolMapper = kind,
        config = wanted.config,
    })
    print("Mapper " .. name .. " của client scope " .. scope.name .. " đã bị thay đổi nên được đặt lại")
    return true
end

local function session_max_age()
    local realm = call("GET", REALM)
    return tostring(realm.ssoSessionMaxLifespan or DEFAULT_SESSION_MAX)
end

local function setup_reference(reference, max_age)
    local execution
    for _, item in ipairs(call("GET", flow_path(reference.flow) .. "/executions")) do
        if item.level == 0 and item.providerId == reference.provider then
            execution = item
        end
    end
    if not execution then
        fail("Luồng đăng nhập " .. reference.flow .. " của realm " .. REALM .. " không có bước " .. reference.provider)
    end
    local wanted = { [REFERENCE] = reference.value, [MAX_AGE] = max_age }
    local label = reference.provider .. " của luồng " .. reference.flow
    if not execution.authenticationConfig then
        call("POST", REALM .. "/authentication/executions/" .. execution.id .. "/config", {
            alias = reference.alias,
            config = wanted,
        })
        print("Đã đặt giá trị amr " .. reference.value .. " cho bước " .. label)
        return true
    end
    local path = REALM .. "/authentication/config/" .. execution.authenticationConfig
    local current = call("GET", path)
    local config = current.config or {}
    if config[REFERENCE] == reference.value and config[MAX_AGE] == max_age then
        return false
    end
    if config[REFERENCE] ~= reference.value then
        print("Giá trị amr của bước " .. label .. " đã bị thay đổi nên được đặt lại")
    end
    if config[MAX_AGE] ~= max_age then
        print("Đã đặt thời hạn amr " .. max_age .. " giây cho bước " .. label)
    end
    config[REFERENCE] = reference.value
    config[MAX_AGE] = max_age
    call("PUT", path, { id = current.id, alias = current.alias, config = config })
    return true
end

local function setup_references(max_age)
    local changed = false
    for _, reference in ipairs(REFERENCES) do
        changed = setup_reference(reference, max_age) or changed
    end
    for _, step in ipairs(OPERATON_STEPS) do
        if step.config and step.config[REFERENCE] then
            step.config[MAX_AGE] = max_age
        end
    end
    return changed
end

local function setup_flow()
    local flow = find_flow()
    if flow and flow_matches() then
        return flow.id, false
    end
    for _, spec in ipairs(ADMIN_CLIENTS) do
        local client = find_client(spec.client_id)
        if client then
            call("PUT", REALM .. "/clients/" .. client.id, {
                enabled = false,
                authenticationFlowBindingOverrides = { browser = "" },
            })
        end
    end
    if flow then
        call("DELETE", REALM .. "/authentication/flows/" .. flow.id)
        print("Luồng đăng nhập " .. OPERATON_FLOW .. " đã bị thay đổi nên được tạo lại")
    end
    local flow_id = build_flow()
    print("Đã tạo luồng đăng nhập " .. OPERATON_FLOW .. " của realm " .. REALM)
    return flow_id, true
end

local function setup_roles(path, wanted)
    local missing, extra, names = {}, {}, {}
    for _, name in ipairs(wanted) do
        names[name] = true
    end
    for _, role in ipairs(call("GET", path)) do
        if names[role.name] then
            names[role.name] = nil
        else
            table.insert(extra, role)
        end
    end
    for name in pairs(names) do
        table.insert(missing, call("GET", REALM .. "/roles/" .. name))
    end
    if #extra > 0 then
        call("DELETE", path, extra)
    end
    if #missing > 0 then
        call("POST", path, missing)
    end
    return #extra + #missing > 0
end

local function setup_token(spec)
    if not spec.realm_roles then
        return false
    end
    local path = REALM .. "/clients/" .. find_client(spec.client_id).id
    local changed = setup_roles(path .. "/scope-mappings/realm", spec.realm_roles)
    if spec.client_scope and not find(call("GET", path .. "/default-client-scopes"), spec.client_scope) then
        call("PUT", path .. "/default-client-scopes/" .. find_scope(spec.client_scope).id)
        changed = true
    end
    if changed then
        print("Đã đặt role và client scope trong access token của client " .. spec.client_id)
    end
    return changed
end

local function setup_client(spec, flow_id, rebuilt)
    local client = find_client(spec.client_id)
    local changed = rebuilt
    local settings = spec.settings(flow_id)
    if changed or not client then
        settings.enabled = true
    end
    if not client then
        settings.clientId = spec.client_id
        settings.name = spec.name
        settings.description = spec.description
        settings.protocolMappers = spec.mapper and { spec.mapper }
        call("POST", REALM .. "/clients", settings)
        print("Đã tạo client " .. spec.client_id .. " của realm " .. REALM)
        return true
    end

    if settings.secret then
        client.secret = call("GET", REALM .. "/clients/" .. client.id .. "/client-secret").value
    end
    if not changed then
        for key, value in pairs(settings) do
            if differs(client[key], value) then
                changed = true
                break
            end
        end
    end
    if changed then
        call("PUT", REALM .. "/clients/" .. client.id, settings)
        print("Đã cập nhật client " .. spec.client_id .. " của realm " .. REALM)
    end
    if spec.mapper and not find(client.protocolMappers, spec.mapper.name) then
        call("POST", REALM .. "/clients/" .. client.id .. "/protocol-mappers/models", spec.mapper)
        print("Đã thêm mapper " .. spec.mapper.name .. " vào client " .. spec.client_id)
        changed = true
    end
    return changed
end

local function remove_client(spec)
    local client = find_client(spec.client_id)
    if not client or (client.attributes or {})[PROFILE] ~= spec.profile then
        return false
    end
    call("DELETE", REALM .. "/clients/" .. client.id)
    print("Đã xóa client " .. spec.client_id .. " vì profile " .. spec.profile .. " đang tắt")
    return true
end

local function setup_admin_clients()
    local flow_id, changed = setup_flow()
    local rebuilt = changed
    for _, spec in ipairs(ADMIN_CLIENTS) do
        if spec.profile and not profiles[spec.profile] then
            changed = remove_client(spec) or changed
        else
            changed = setup_client(spec, flow_id, rebuilt) or changed
            changed = setup_token(spec) or changed
        end
    end
    return changed
end

if not try_log_in(ADMIN_USERNAME) then
    recover_admin()
    log_in()
end
drop_recovery_account()
secure_master()
local changed = secure_realm()
changed = set_language() or changed
changed = set_theme() or changed
changed = add_attribute() or changed
local scope = find_scope(SCOPE)
changed = add_mapper(scope) or changed
changed = setup_mapper(scope, AUDIENCE_MAPPER) or changed
changed = setup_mapper(find_scope(BASIC_SCOPE), AMR_MAPPER) or changed
changed = setup_references(session_max_age()) or changed
changed = add_texts() or changed
changed = setup_admin_clients() or changed
changed = setup_client(PORTAL_CLIENT) or changed
changed = setup_token(PORTAL_CLIENT) or changed
if not changed then
    print("Realm " .. REALM .. " không cần thay đổi")
end
