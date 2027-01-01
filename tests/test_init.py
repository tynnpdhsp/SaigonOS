# SPDX-License-Identifier: Apache-2.0
import os
import re
import stat
from importlib.resources import files

import pytest
from click.testing import CliRunner

from saigonos.cli import main
from saigonos.home import (
    BYTECODE_FOLDER,
    GLOB_SPECIALS,
    SECRET_KEYS,
    SHIPPED_FILE,
    copy_tree,
    origin_pattern,
)
from saigonos.openbao import KEY_ID, UNSEAL_KEY, key_id

STACK = files("saigonos").joinpath("stack")
SETTING_KEYS = [
    "SAIGONOS_URL",
    "CENTRIFUGO_ALLOWED_ORIGIN",
    "SAIGONOS_HTTP_HOST",
    "SAIGONOS_HTTP_PORT",
    "SAIGONOS_ADMIN_PORT",
    "SAIGONOS_KEYCLOAK_PORT",
    "SAIGONOS_SEAWEEDFS_PORT",
    "SAIGONOS_CENTRIFUGO_PORT",
    "SAIGONOS_MAX_FILE_SIZE",
    "SAIGONOS_OWNER",
    *SECRET_KEYS,
    "OPENBAO_KEY_ID",
]
HTTPS_URL = "https://dx.example.com"


@pytest.fixture
def home(tmp_path):
    return tmp_path / "home"


@pytest.fixture
def strict_umask():
    previous = os.umask(0o077)
    yield
    os.umask(previous)


def init(*args):
    return CliRunner().invoke(main, ["init", *map(str, args)])


def read_env(home):
    lines = (home / ".env").read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def append_env(home, line):
    env_file = home / ".env"
    env_file.write_text(f"{env_file.read_text(encoding='utf-8')}{line}\n", encoding="utf-8")


def stack_files(directory=STACK, prefix=""):
    for entry in directory.iterdir():
        if entry.name == BYTECODE_FOLDER:
            continue
        if entry.is_dir():
            yield from stack_files(entry, f"{prefix}{entry.name}/")
        else:
            yield f"{prefix}{entry.name}", entry.read_bytes()


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_init_copies_stack_files(home):
    result = init("--home", home)

    shipped = dict(stack_files())
    assert result.exit_code == 0
    assert "compose.yaml" in shipped
    assert "config/apisix/routes/api.json" in shipped
    assert {name: (home / name).read_bytes() for name in shipped} == shipped
    assert f"Thư mục làm việc: {home}\n" in result.output


@pytest.mark.parametrize(
    ("path", "kept"),
    [
        ("config/operaton/processes", "nghi-phep.bpmn"),
        ("apps", "nghi-phep/saigonos-app.json"),
    ],
    ids=["thu-muc-bpmn", "thu-muc-ung-dung"],
)
def test_init_creates_work_folder_and_keeps_its_files(home, path, kept):
    folder = home / path

    init("--home", home)
    created = sorted(folder.iterdir())
    (folder / kept).parent.mkdir(exist_ok=True)
    (folder / kept).write_text("{}", encoding="utf-8")
    result = init("--home", home)

    assert result.exit_code == 0
    assert created == []
    assert mode(folder) == 0o755
    assert (folder / kept).read_text(encoding="utf-8") == "{}"


def test_init_copies_source_of_core_service(home):
    init("--home", home)

    shipped = dict(stack_files())
    assert {"core/requirements.txt", "core/saigonos_core/main.py"} <= shipped.keys()
    assert (home / "core" / "saigonos_core" / "main.py").is_file()


def test_bytecode_folders_are_not_copied(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    (source / "core" / BYTECODE_FOLDER).mkdir(parents=True)
    (source / "core" / BYTECODE_FOLDER / "main.cpython-312.pyc").write_bytes(b"")
    (source / "core" / "main.py").write_text("", encoding="utf-8")
    target.mkdir()

    copy_tree(source, target)

    copied = sorted(path.relative_to(target).as_posix() for path in target.rglob("*"))
    assert copied == ["core", "core/main.py"]


def test_init_writes_env_with_defaults_and_random_secrets(home):
    result = init("--home", home)

    env = read_env(home)
    generated = [env[key] for key in SECRET_KEYS]
    assert list(env) == SETTING_KEYS
    assert env["SAIGONOS_URL"] == "http://localhost:9080"
    assert env["CENTRIFUGO_ALLOWED_ORIGIN"] == "http://localhost:9080"
    assert env["SAIGONOS_HTTP_HOST"] == "127.0.0.1"
    assert env["SAIGONOS_HTTP_PORT"] == "9080"
    assert env["SAIGONOS_ADMIN_PORT"] == "9180"
    assert env["SAIGONOS_KEYCLOAK_PORT"] == "9280"
    assert env["SAIGONOS_SEAWEEDFS_PORT"] == "9380"
    assert env["SAIGONOS_CENTRIFUGO_PORT"] == "9480"
    assert env["SAIGONOS_MAX_FILE_SIZE"] == "10"
    assert all(re.fullmatch(r"[A-Za-z0-9]{32}", value) for value in generated)
    assert len(set(generated)) == len(generated)
    assert not (home / ".env.tmp").exists()
    assert "Địa chỉ truy cập: http://localhost:9080\n" in result.output
    assert "Địa chỉ lắng nghe: 127.0.0.1:9080\n" in result.output
    assert f"Đã tạo {len(SECRET_KEYS)} mật khẩu ngẫu nhiên" in result.output


def test_env_defines_exactly_the_variables_required_by_compose(home):
    init("--home", home)

    compose = (home / "compose.yaml").read_text(encoding="utf-8")
    required = set(re.findall(r"\$\{(\w+):\?\}", compose))
    assert required | {KEY_ID} == set(read_env(home))


def test_env_has_account_that_owns_work_folder(home):
    init("--home", home)
    append_env(home, "SAIGONOS_OWNER=1:1")

    init("--home", home)

    assert read_env(home)["SAIGONOS_OWNER"] == f"{os.getuid()}:{os.getgid()}"


def test_env_is_private_and_config_is_readable_under_strict_umask(home, strict_umask):
    init("--home", home)

    private = home / "openbao"
    paths = [path for path in home.rglob("*") if path.name != ".env" and path.parent != private]
    assert mode(home / ".env") == 0o600
    assert mode(home / "backups") == mode(private) == 0o700
    assert {mode(path) for path in private.iterdir()} == {0o444}
    folders = [path for path in paths if path.is_dir() and path.name not in {"backups", "openbao"}]
    assert {mode(path) for path in folders} == {0o755}
    assert {mode(path) for path in paths if path.is_file()} == {0o644}


def test_init_again_keeps_env_and_restores_stack_files(home):
    init("--home", home)
    env_file = home / ".env"
    env_file.write_text(
        f"# ghi chú\n{env_file.read_text(encoding='utf-8')}EXTRA=1\n", encoding="utf-8"
    )
    before = env_file.read_text(encoding="utf-8")
    (home / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    extra_route = home / "config" / "apisix" / "routes" / "extra.json"
    extra_route.write_text("{}", encoding="utf-8")

    result = init("--home", home)

    assert result.exit_code == 0
    assert env_file.read_text(encoding="utf-8") == before
    assert (home / "compose.yaml").read_bytes() == STACK.joinpath("compose.yaml").read_bytes()
    assert extra_route.exists()
    assert "Các mật khẩu trong file .env được giữ nguyên." in result.output


def test_init_removes_files_dropped_by_new_version_and_keeps_files_of_others(home):
    init("--home", home)
    record = home / SHIPPED_FILE
    gone = ["config/loki/old/rules.yaml", "core/saigonos_core/web/console/js/old.js"]
    for name in [*gone, "config/apisix/routes/extra.json"]:
        (home / name).parent.mkdir(exist_ok=True)
        (home / name).write_text("", encoding="utf-8")
    outside = home.parent / "outside.txt"
    outside.write_text("", encoding="utf-8")
    lost = "config/loki/never-there.yaml"
    listed = [*record.read_text(encoding="utf-8").splitlines(), *gone, "../outside.txt", lost]
    record.write_text("\n".join(listed) + "\n", encoding="utf-8")

    result = init("--home", home)

    assert result.exit_code == 0
    assert [name for name in gone if (home / name).exists()] == []
    assert not (home / "config" / "loki" / "old").exists()
    assert (home / "config" / "loki" / "config.yaml").is_file()
    assert (home / "config" / "apisix" / "routes" / "extra.json").is_file()
    assert outside.is_file()
    assert record.read_text(encoding="utf-8").splitlines() == sorted(dict(stack_files()))


def test_init_over_version_without_list_removes_only_old_code_of_core(home):
    init("--home", home)
    (home / SHIPPED_FILE).unlink()
    old = home / "core" / "saigonos_core" / "old" / "gone.py"
    old.parent.mkdir()
    old.write_text("", encoding="utf-8")
    extra = home / "config" / "extra.yaml"
    extra.write_text("", encoding="utf-8")

    result = init("--home", home)

    assert result.exit_code == 0
    assert not old.parent.exists()
    assert extra.is_file()
    assert (home / "core" / "saigonos_core" / "main.py").is_file()


def test_init_fills_only_missing_and_empty_values(home):
    kept = "da-co"
    home.mkdir()
    (home / ".env").write_text(
        f"POSTGRES_PASSWORD={kept}\nKEYCLOAK_DB_PASSWORD=\nSAIGONOS_ADMIN_PORT=9999\n",
        encoding="utf-8",
    )

    result = init("--home", home)

    env = read_env(home)
    assert set(env) == set(SETTING_KEYS)
    assert env["POSTGRES_PASSWORD"] == kept
    assert len(env["KEYCLOAK_DB_PASSWORD"]) == 32
    assert env["SAIGONOS_ADMIN_PORT"] == "9999"
    assert f"Đã tạo {len(SECRET_KEYS) - 1} mật khẩu ngẫu nhiên" in result.output


@pytest.mark.parametrize(
    "line",
    [
        "CENTRIFUGO_ALLOWED_ORIGIN=http://localhost:9080",
        "SAIGONOS_HTTP_HOST=127.0.0.1",
        "SAIGONOS_KEYCLOAK_PORT=9280",
        "SAIGONOS_SEAWEEDFS_PORT=9380",
        "SAIGONOS_CENTRIFUGO_PORT=9480",
        "SAIGONOS_MAX_FILE_SIZE=10",
    ],
)
def test_init_adds_setting_missing_from_env_of_older_version(home, line):
    init("--home", home)
    env_file = home / ".env"
    older = [
        kept
        for kept in env_file.read_text(encoding="utf-8").splitlines()
        if kept.partition("=")[0] != line.partition("=")[0]
    ]
    env_file.write_text("\n".join(older) + "\n", encoding="utf-8")

    result = init("--home", home)

    assert result.exit_code == 0
    assert env_file.read_text(encoding="utf-8").splitlines() == [*older, line]


def test_options_set_url_and_ports(home):
    options = ["--url", "https://DX.example.com/", "--http-port", 8000, "--admin-port", 9999]
    options += ["--keycloak-port", 9998, "--seaweedfs-port", 9997, "--centrifugo-port", 9996]

    result = init("--home", home, *options)

    env = read_env(home)
    assert env["SAIGONOS_URL"] == "https://dx.example.com"
    assert env["SAIGONOS_HTTP_PORT"] == "8000"
    assert env["SAIGONOS_ADMIN_PORT"] == "9999"
    assert env["SAIGONOS_KEYCLOAK_PORT"] == "9998"
    assert env["SAIGONOS_SEAWEEDFS_PORT"] == "9997"
    assert env["SAIGONOS_CENTRIFUGO_PORT"] == "9996"
    assert "Địa chỉ truy cập: https://dx.example.com\n" in result.output


@pytest.mark.parametrize(
    ("url", "saved"),
    [
        ("https://dx.example.com:443", "https://dx.example.com"),
        ("http://DX.example.com:80/", "http://dx.example.com"),
        ("http://[2001:DB8::1]:80", "http://[2001:db8::1]"),
        ("https://dx.example.com:80", "https://dx.example.com:80"),
        ("http://dx.example.com:443", "http://dx.example.com:443"),
        ("https://dx.example.com:8443", "https://dx.example.com:8443"),
    ],
    ids=["https-443", "http-80", "ipv6-80", "https-80", "http-443", "https-8443"],
)
def test_url_drops_only_default_port_of_its_scheme(home, url, saved):
    result = init("--home", home, "--url", url)

    assert result.exit_code == 0
    assert read_env(home)["SAIGONOS_URL"] == saved


@pytest.mark.parametrize(
    ("url", "saved"),
    [
        ("http://[2001:0DB8:0:0:0:0:0:0001]:9080", "http://[2001:db8::1]:9080"),
        ("https://[0:0:0:0:0:0:0:1]", "https://[::1]"),
        ("http://localhost:09080", "http://localhost:9080"),
    ],
    ids=["ipv6-day-du", "ipv6-loopback", "cong-co-so-0-o-dau"],
)
def test_url_is_written_as_browser_writes_origin(home, url, saved):
    result = init("--home", home, "--url", url)

    assert result.exit_code == 0
    assert read_env(home)["SAIGONOS_URL"] == saved


def test_max_file_size_is_kept_until_set_again(home):
    init("--home", home, "--max-file-size", 25)
    kept = read_env(home)["SAIGONOS_MAX_FILE_SIZE"]

    init("--home", home)
    again = read_env(home)["SAIGONOS_MAX_FILE_SIZE"]
    init("--home", home, "--max-file-size", 100)

    assert (kept, again) == ("25", "25")
    assert read_env(home)["SAIGONOS_MAX_FILE_SIZE"] == "100"


def test_default_app_is_kept_until_set_again_and_empty_value_turns_it_off(home):
    first = init("--home", home, "--default-app", "kpi")
    kept = init("--home", home)
    env_kept = read_env(home)["SAIGONOS_DEFAULT_APP"]
    changed = init("--home", home, "--default-app", "phong-may")
    env_changed = read_env(home)["SAIGONOS_DEFAULT_APP"]
    off = init("--home", home, "--default-app", "")

    assert first.exit_code == 0, first.output
    assert "Ứng dụng mặc định: kpi\n" in first.output
    assert "Ứng dụng mặc định: kpi\n" in kept.output
    assert (env_kept, env_changed) == ("kpi", "phong-may")
    assert "Ứng dụng mặc định: phong-may\n" in changed.output
    assert off.exit_code == 0, off.output
    assert read_env(home)["SAIGONOS_DEFAULT_APP"] == ""
    assert "Ứng dụng mặc định" not in off.output


def test_default_app_is_not_written_until_asked(home):
    result = init("--home", home)

    assert result.exit_code == 0
    assert "SAIGONOS_DEFAULT_APP" not in read_env(home)
    assert "Ứng dụng mặc định" not in result.output


@pytest.mark.parametrize("name", ["KPI", "kpi-", "-kpi", "a--b", "1kpi", "kpi/x", "kpi app"])
def test_default_app_that_is_not_an_app_name_is_rejected(home, name):
    result = init("--home", home, "--default-app", name)

    assert result.exit_code == 2
    assert "Invalid value for '--default-app'" in result.output
    assert "tên ứng dụng chỉ gồm chữ thường không dấu, chữ số và dấu gạch ngang" in result.output
    assert not home.exists()


@pytest.mark.parametrize("size", ["0", "101", "-1", "abc", "1.5"])
def test_max_file_size_outside_range_is_rejected(home, size):
    result = init("--home", home, "--max-file-size", size)

    assert result.exit_code == 2
    assert "Invalid value for '--max-file-size'" in result.output
    assert not home.exists()


@pytest.mark.parametrize(
    ("options", "message", "option"),
    [
        (
            ["--keycloak-port", 9080],
            "Cổng 9080 của Keycloak trùng với cổng HTTP của API Gateway.",
            "--keycloak-port",
        ),
        (
            ["--keycloak-port", 9180],
            "Cổng 9180 của Keycloak trùng với cổng quản trị của APISIX.",
            "--keycloak-port",
        ),
        (
            ["--caddy", "--url", HTTPS_URL, "--keycloak-port", 80],
            "Cổng 80 của Keycloak trùng với cổng HTTP của Caddy.",
            "--keycloak-port",
        ),
        (
            ["--caddy", "--url", HTTPS_URL, "--keycloak-port", 443],
            "Cổng 443 của Keycloak trùng với cổng HTTPS của Caddy.",
            "--keycloak-port",
        ),
        (
            ["--seaweedfs-port", 9080],
            "Cổng 9080 của SeaweedFS trùng với cổng HTTP của API Gateway.",
            "--seaweedfs-port",
        ),
        (
            ["--seaweedfs-port", 9180],
            "Cổng 9180 của SeaweedFS trùng với cổng quản trị của APISIX.",
            "--seaweedfs-port",
        ),
        (
            ["--seaweedfs-port", 9280],
            "Cổng 9280 của SeaweedFS trùng với cổng của Keycloak.",
            "--seaweedfs-port",
        ),
        (
            ["--http-port", 9380],
            "Cổng 9380 của SeaweedFS trùng với cổng HTTP của API Gateway.",
            "--seaweedfs-port",
        ),
        (
            ["--caddy", "--url", HTTPS_URL, "--seaweedfs-port", 80],
            "Cổng 80 của SeaweedFS trùng với cổng HTTP của Caddy.",
            "--seaweedfs-port",
        ),
        (
            ["--caddy", "--url", HTTPS_URL, "--seaweedfs-port", 443],
            "Cổng 443 của SeaweedFS trùng với cổng HTTPS của Caddy.",
            "--seaweedfs-port",
        ),
        (
            ["--centrifugo-port", 9080],
            "Cổng 9080 của Centrifugo trùng với cổng HTTP của API Gateway.",
            "--centrifugo-port",
        ),
        (
            ["--centrifugo-port", 9180],
            "Cổng 9180 của Centrifugo trùng với cổng quản trị của APISIX.",
            "--centrifugo-port",
        ),
        (
            ["--centrifugo-port", 9280],
            "Cổng 9280 của Centrifugo trùng với cổng của Keycloak.",
            "--centrifugo-port",
        ),
        (
            ["--centrifugo-port", 9380],
            "Cổng 9380 của Centrifugo trùng với cổng của SeaweedFS.",
            "--centrifugo-port",
        ),
        (
            ["--seaweedfs-port", 9480],
            "Cổng 9480 của Centrifugo trùng với cổng của SeaweedFS.",
            "--centrifugo-port",
        ),
        (
            ["--http-port", 9480],
            "Cổng 9480 của Centrifugo trùng với cổng HTTP của API Gateway.",
            "--centrifugo-port",
        ),
        (
            ["--caddy", "--url", HTTPS_URL, "--centrifugo-port", 80],
            "Cổng 80 của Centrifugo trùng với cổng HTTP của Caddy.",
            "--centrifugo-port",
        ),
        (
            ["--caddy", "--url", HTTPS_URL, "--centrifugo-port", 443],
            "Cổng 443 của Centrifugo trùng với cổng HTTPS của Caddy.",
            "--centrifugo-port",
        ),
    ],
    ids=[
        "keycloak-trung-http",
        "keycloak-trung-admin",
        "keycloak-trung-caddy-http",
        "keycloak-trung-caddy-https",
        "seaweedfs-trung-http",
        "seaweedfs-trung-admin",
        "seaweedfs-trung-keycloak",
        "http-trung-seaweedfs",
        "seaweedfs-trung-caddy-http",
        "seaweedfs-trung-caddy-https",
        "centrifugo-trung-http",
        "centrifugo-trung-admin",
        "centrifugo-trung-keycloak",
        "centrifugo-trung-seaweedfs",
        "seaweedfs-trung-centrifugo",
        "http-trung-centrifugo",
        "centrifugo-trung-caddy-http",
        "centrifugo-trung-caddy-https",
    ],
)
def test_port_used_by_another_service_is_rejected(home, options, message, option):
    result = init("--home", home, *options)

    assert result.exit_code == 2
    assert message in result.output
    assert f"Hãy chọn cổng khác bằng tùy chọn {option}." in result.output
    assert not home.exists()


def test_url_follows_http_port_until_set_explicitly(home):
    init("--home", home, "--http-port", 8000)
    assert read_env(home)["SAIGONOS_URL"] == "http://localhost:8000"

    init("--home", home, "--http-port", 80)
    assert read_env(home)["SAIGONOS_URL"] == "http://localhost"

    init("--home", home, "--url", "https://dx.example.com")
    init("--home", home, "--http-port", 8001)
    env = read_env(home)
    assert env["SAIGONOS_URL"] == "https://dx.example.com"
    assert env["SAIGONOS_HTTP_PORT"] == "8001"


@pytest.mark.parametrize(
    ("url", "pattern"),
    [
        ("https://dx-1.example.com:8443", "https://dx-1.example.com:8443"),
        ("http://[2001:db8::1]:9080", r"http://\[2001:db8::1\]:9080"),
        (f"http://a{GLOB_SPECIALS},!-b", r"http://a\*\?\\\[\]\{\},!-b"),
    ],
    ids=["ten-mien", "ipv6", "ky-tu-dac-biet"],
)
def test_origin_pattern_escapes_only_glob_characters(url, pattern):
    assert origin_pattern(url) == pattern


def test_allowed_origin_of_centrifugo_follows_url(home):
    init("--home", home, "--http-port", 8000)
    assert read_env(home)["CENTRIFUGO_ALLOWED_ORIGIN"] == "http://localhost:8000"

    init("--home", home, "--url", "http://[2001:db8::1]:9080")
    assert read_env(home)["CENTRIFUGO_ALLOWED_ORIGIN"] == r"http://\[2001:db8::1\]:9080"

    init("--home", home)
    assert read_env(home)["CENTRIFUGO_ALLOWED_ORIGIN"] == r"http://\[2001:db8::1\]:9080"


def test_init_writes_allowed_origin_again_from_url_in_env(home):
    init("--home", home)
    env_file = home / ".env"
    text = env_file.read_text(encoding="utf-8").replace(
        "SAIGONOS_URL=http://localhost:9080", "SAIGONOS_URL=https://[::1]"
    )
    env_file.write_text(text.replace("ORIGIN=http://localhost:9080", "ORIGIN=*"), encoding="utf-8")

    result = init("--home", home)

    assert result.exit_code == 0
    assert read_env(home)["CENTRIFUGO_ALLOWED_ORIGIN"] == r"https://\[::1\]"


def test_http_host_is_kept_until_set_again(home):
    result = init("--home", home, "--http-host", "192.168.1.10")
    assert read_env(home)["SAIGONOS_HTTP_HOST"] == "192.168.1.10"
    assert "Địa chỉ lắng nghe: 192.168.1.10:9080\n" in result.output

    result = init("--home", home, "--http-port", 8000)
    assert read_env(home)["SAIGONOS_HTTP_HOST"] == "192.168.1.10"
    assert "Địa chỉ lắng nghe: 192.168.1.10:8000\n" in result.output

    result = init("--home", home, "--http-host", "0:0:0:0:0:0:0:1")
    assert read_env(home)["SAIGONOS_HTTP_HOST"] == "::1"
    assert "Địa chỉ lắng nghe: [::1]:8000\n" in result.output


def test_caddy_option_enables_compose_profile(home):
    result = init("--home", home, "--url", HTTPS_URL, "--caddy")

    assert result.exit_code == 0
    assert set(read_env(home)) == {*SETTING_KEYS, "COMPOSE_PROFILES"}
    assert read_env(home)["COMPOSE_PROFILES"] == "caddy"
    assert "Caddy: bật\n" in result.output


def test_caddy_stays_enabled_until_turned_off(home):
    init("--home", home, "--url", HTTPS_URL, "--caddy")
    before = (home / ".env").read_text(encoding="utf-8")

    result = init("--home", home)
    assert (home / ".env").read_text(encoding="utf-8") == before
    assert "Caddy: bật\n" in result.output

    result = init("--home", home, "--no-caddy")
    assert read_env(home)["COMPOSE_PROFILES"] == ""
    assert "Caddy" not in result.output


def test_no_caddy_option_adds_nothing_to_env_without_caddy(home):
    result = init("--home", home, "--no-caddy")

    assert result.exit_code == 0
    assert list(read_env(home)) == SETTING_KEYS


def test_caddy_option_keeps_other_compose_profiles(home):
    init("--home", home, "--url", HTTPS_URL)
    append_env(home, "COMPOSE_PROFILES=khac")

    init("--home", home, "--caddy")
    assert read_env(home)["COMPOSE_PROFILES"] == "khac,caddy"

    init("--home", home, "--no-caddy")
    assert read_env(home)["COMPOSE_PROFILES"] == "khac"


def test_monitoring_option_enables_compose_profile(home):
    result = init("--home", home, "--monitoring")

    assert result.exit_code == 0
    assert set(read_env(home)) == {*SETTING_KEYS, "COMPOSE_PROFILES"}
    assert read_env(home)["COMPOSE_PROFILES"] == "monitoring"
    assert "Giám sát: bật\n" in result.output


def test_monitoring_stays_enabled_until_turned_off(home):
    init("--home", home, "--monitoring")
    before = (home / ".env").read_text(encoding="utf-8")

    result = init("--home", home)
    assert (home / ".env").read_text(encoding="utf-8") == before
    assert "Giám sát: bật\n" in result.output

    result = init("--home", home, "--no-monitoring")
    assert read_env(home)["COMPOSE_PROFILES"] == ""
    assert "Giám sát" not in result.output


def test_monitoring_and_caddy_are_switched_separately(home):
    init("--home", home, "--url", HTTPS_URL, "--caddy", "--monitoring")
    assert read_env(home)["COMPOSE_PROFILES"] == "caddy,monitoring"

    init("--home", home, "--no-caddy")
    assert read_env(home)["COMPOSE_PROFILES"] == "monitoring"

    init("--home", home, "--caddy", "--no-monitoring")
    assert read_env(home)["COMPOSE_PROFILES"] == "caddy"


def test_caddy_accepts_gateway_listening_on_all_addresses(home):
    result = init("--home", home, "--url", HTTPS_URL, "--caddy", "--http-host", "0.0.0.0")

    assert result.exit_code == 0
    assert read_env(home)["COMPOSE_PROFILES"] == "caddy"


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ([], "địa chỉ truy cập phải có dạng https://tên-máy"),
        (["--url", "http://dx.example.com"], "địa chỉ truy cập phải có dạng https://tên-máy"),
        (
            ["--url", HTTPS_URL, "--http-host", "192.168.1.10"],
            "phải lắng nghe trên địa chỉ 127.0.0.1",
        ),
        (["--url", HTTPS_URL, "--http-host", "::"], "phải lắng nghe trên địa chỉ 127.0.0.1"),
        (["--url", HTTPS_URL, "--http-port", 80], "Cổng HTTP 80 của API Gateway trùng"),
        (["--url", HTTPS_URL, "--http-port", 443], "Cổng HTTP 443 của API Gateway trùng"),
        (
            ["--url", f"{HTTPS_URL}:8443", "--http-port", 8443],
            "Cổng HTTP 8443 của API Gateway trùng",
        ),
    ],
    ids=[
        "url-mac-dinh",
        "url-http",
        "lang-nghe-dia-chi-lan",
        "lang-nghe-moi-dia-chi",
        "cong-80",
        "cong-443",
        "cong-cua-url",
    ],
)
def test_caddy_option_rejects_settings_that_cannot_work(home, options, message):
    result = init("--home", home, "--caddy", *options)

    assert result.exit_code == 2
    assert message in result.output
    assert not home.exists()


def test_settings_are_checked_again_while_caddy_is_enabled(home):
    init("--home", home, "--url", HTTPS_URL, "--caddy")
    before = (home / ".env").read_text(encoding="utf-8")

    result = init("--home", home, "--url", "http://localhost:9080")

    assert result.exit_code == 2
    assert "tắt Caddy bằng tùy chọn --no-caddy" in result.output
    assert (home / ".env").read_text(encoding="utf-8") == before


def test_caddy_http_port_in_env_is_compared_with_gateway_port(home):
    init("--home", home, "--url", HTTPS_URL)
    append_env(home, "CADDY_HTTP_PORT=8081")

    assert init("--home", home, "--caddy", "--http-port", 8081).exit_code == 2
    assert init("--home", home, "--caddy", "--http-port", 80).exit_code == 0


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (
            "SAIGONOS_URL=https://dx.example.com:abc",
            "địa chỉ truy cập phải có dạng https://tên-máy",
        ),
        ("SAIGONOS_HTTP_HOST=localhost", "phải lắng nghe trên địa chỉ 127.0.0.1"),
    ],
    ids=["url-sai-cong", "host-localhost"],
)
def test_caddy_option_rejects_invalid_values_written_by_hand(home, line, message):
    init("--home", home, "--url", HTTPS_URL)
    append_env(home, line)

    result = init("--home", home, "--caddy")

    assert result.exit_code == 2
    assert message in result.output
    assert "COMPOSE_PROFILES" not in read_env(home)


@pytest.mark.parametrize("port", [7085, 9090, 9091, 9180, 9443])
def test_http_port_used_inside_gateway_container_is_rejected(home, port):
    result = init("--home", home, "--http-port", port)

    assert result.exit_code == 2
    assert f"Cổng HTTP {port} trùng với một cổng mà APISIX dùng bên trong container." in (
        result.output
    )
    assert "Các cổng này gồm 7085, 9090, 9091, 9180 và 9443." in result.output
    assert not home.exists()


def test_http_port_kept_from_older_version_is_checked(home):
    init("--home", home)
    append_env(home, "SAIGONOS_HTTP_PORT=9443")
    before = (home / ".env").read_text(encoding="utf-8")

    result = init("--home", home)

    assert result.exit_code == 2
    assert "Hãy chọn cổng khác bằng tùy chọn --http-port." in result.output
    assert (home / ".env").read_text(encoding="utf-8") == before


@pytest.mark.parametrize("host", ["localhost", "256.0.0.1", "127.0.0.1:9080", "10.0.0.0/8", ""])
def test_invalid_http_host_is_rejected(home, host):
    result = init("--home", home, "--http-host", host)

    assert result.exit_code == 2
    assert "Invalid value for '--http-host'" in result.output
    assert not home.exists()


@pytest.mark.parametrize(
    "url",
    [
        "dx.example.com",
        "ftp://dx.example.com",
        "http://",
        "http://dx.example.com/app",
        "http://dx.example.com?a=1",
        "http://dx.example.com#a",
        "http://user@dx.example.com",
        "http://dx.example.com:abc",
        "http://dx.example.com:0",
        "http://[::1",
        "http://[v1.fe]",
    ],
)
def test_invalid_url_is_rejected(home, url):
    result = init("--home", home, "--url", url)

    assert result.exit_code == 2
    assert "Invalid value for '--url'" in result.output
    assert not home.exists()


@pytest.mark.parametrize(
    "option",
    ["--http-port", "--admin-port", "--keycloak-port", "--seaweedfs-port", "--centrifugo-port"],
)
@pytest.mark.parametrize("port", ["0", "65536", "abc"])
def test_invalid_port_is_rejected(home, option, port):
    result = init("--home", home, option, port)

    assert result.exit_code == 2
    assert not home.exists()


def test_home_comes_from_environment_variable(home, monkeypatch):
    monkeypatch.setenv("SAIGONOS_HOME", str(home))

    result = init()

    assert result.exit_code == 0
    assert (home / ".env").exists()
    assert result.output.endswith("Để khởi động, chạy lệnh: saigonos up\n")


def test_default_home_is_in_user_home_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    result = init()

    assert result.exit_code == 0
    assert (tmp_path / "saigonos" / "compose.yaml").exists()
    assert result.output.endswith("Để khởi động, chạy lệnh: saigonos up\n")


def test_start_hint_repeats_home_given_on_command_line(tmp_path):
    home = tmp_path / "thư mục"

    result = init("--home", home)

    assert result.output.endswith(f"Để khởi động, chạy lệnh: saigonos up --home '{home}'\n")


def test_unwritable_home_is_reported(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")

    result = init("--home", blocker / "home")

    assert result.exit_code == 1
    assert "Không ghi được vào" in result.output


def key_of(home):
    return (home / UNSEAL_KEY).read_text(encoding="ascii")


def test_init_creates_unseal_key_and_asks_to_keep_a_copy(home):
    result = init("--home", home)

    key = key_of(home)
    assert re.fullmatch("[0-9a-f]{64}", key)
    assert read_env(home)[KEY_ID] == key_id(key)
    assert key not in (home / ".env").read_text(encoding="utf-8") + result.output
    assert (
        f"Đã tạo file khóa mở OpenBao {home / UNSEAL_KEY}. Hãy giữ riêng một bản" in result.output
    )
    secrets = {(home / "openbao" / f"{role}.secret").read_text() for role in ("setup", "core")}
    assert len(secrets | {key}) == 3


def test_init_again_keeps_unseal_key_and_login_secrets(home):
    init("--home", home)
    before = {path.name: path.read_bytes() for path in (home / "openbao").iterdir()}

    result = init("--home", home)

    assert {path.name: path.read_bytes() for path in (home / "openbao").iterdir()} == before
    assert "Đã tạo file khóa" not in result.output


def test_login_secrets_come_back_from_unseal_key_alone(home):
    init("--home", home)
    before = {path.name: path.read_bytes() for path in (home / "openbao").iterdir()}
    for name in ("setup.secret", "core.secret"):
        (home / "openbao" / name).unlink()
    (home / UNSEAL_KEY).chmod(0o644)
    (home / UNSEAL_KEY).write_text(key_of(home) + "\n", encoding="ascii")

    assert init("--home", home).exit_code == 0

    assert {path.name: path.read_bytes() for path in (home / "openbao").iterdir()} == before


@pytest.mark.parametrize(
    ("text", "detail"),
    [
        (None, "Không có file khóa mở OpenBao"),
        ("f" * 64, "không phải khóa của hệ thống này"),
        ("khong-phai-khoa", "không phải file khóa mở OpenBao"),
        ("khóa", "không phải file khóa mở OpenBao"),
    ],
    ids=["mat-file", "khoa-khac", "khong-phai-khoa", "co-dau"],
)
def test_init_refuses_missing_or_other_unseal_key(home, text, detail):
    init("--home", home)
    env = (home / ".env").read_bytes()
    (home / UNSEAL_KEY).unlink()
    if text is not None:
        (home / UNSEAL_KEY).write_text(text, encoding="utf-8")

    result = init("--home", home)

    assert result.exit_code == 2
    assert detail in result.output
    assert (home / ".env").read_bytes() == env
    assert (home / UNSEAL_KEY).exists() == (text is not None)
