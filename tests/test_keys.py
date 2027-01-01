# SPDX-License-Identifier: Apache-2.0
import json

import pytest

from saigonos.doctor import (
    KEYS_NAME,
    NETWORKS_NAME,
    Check,
    network_checks,
    run_checks,
    service_key_checks,
    waiting_checks,
)
from saigonos.keys import (
    CHANNEL_SETTINGS,
    RESERVED_PREFIXES,
    SERVICE_KEYS,
    Moved,
    allowed,
    declared_keys,
    env_value,
    move_keys,
)
from saigonos.openbao import KEY_ID, UNSEAL_KEY, key_id, read_key
from saigonos_core.keystore import SETTINGS
from saigonos_core.manifest import RESERVED_KEY_PREFIXES, key_error

KEY = "NGHI_PHEP_AI_KEY"
IN_CORE = "compose exec -T -e KEYS_ON_CHANGE= core sh /saigonos/run.sh"


@pytest.fixture
def home(tmp_path, cli):
    path = tmp_path / "home"
    cli("init", "--home", path)
    return path


def add_app(home, name, services, folder=None):
    path = home / "apps" / (folder or name)
    path.mkdir(parents=True)
    manifest = {"name": name, "services": services}
    (path / "saigonos-app.json").write_text(json.dumps(manifest), encoding="utf-8")


def service(key=KEY, name="ai"):
    return {"name": name, "key": key}


def set_env(home, **values):
    with (home / ".env").open("a", encoding="utf-8") as env:
        env.writelines(f"{key}={value}\n" for key, value in values.items())


def env_text(home):
    return (home / ".env").read_text(encoding="utf-8")


def given(docker):
    return json.loads((docker.directory / "keystore.in").read_text(encoding="utf-8"))


def answer(docker, saved=(), problems=()):
    docker.reply("keystore", json.dumps({"saved": list(saved), "problems": list(problems)}))


def test_command_line_and_core_use_same_rule_for_key_names():
    keys = ["NGHI_PHEP_AI_KEY", "NGHI_PHEP_", "KPI_AI_KEY", "APISIX_ADMIN_KEY", "nghi_phep_x"]
    keys += ["SMTP_PASSWORD", "NGHI_PHEPX_KEY", "NGHI_PHEP_A-B"]

    assert RESERVED_PREFIXES == RESERVED_KEY_PREFIXES
    for app in ("nghi-phep", "smtp", "kpi"):
        for key in keys:
            valid_name = key.isupper() and "-" not in key
            assert allowed(app, key) == (valid_name and key_error(app, key) is None), (app, key)


def test_command_line_and_core_know_same_channel_settings():
    assert sorted(CHANNEL_SETTINGS) == sorted(
        name for fields in SETTINGS.values() for name in fields
    )


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("abc", "abc"),
        (" abc ", "abc"),
        ("abcd efgh # mật khẩu ứng dụng", "abcd efgh"),
        ("a#b", "a#b"),
        ('"sk-or-v1 abc" # ghi chú', "sk-or-v1 abc"),
        (r'"a\"b\\c"', r'a"b\c'),
        ("'a$b#c\\n'", "a$b#c\\n"),
        ('"a\\nb"', "a\nb"),
        ('""', ""),
        ("''", ""),
        ('"chưa đóng', '"chưa đóng'),
        ("", ""),
    ],
    ids=[
        "tran",
        "thua-trang",
        "ghi-chu",
        "co-thang",
        "ngoac-kep",
        "ky-tu-thoat",
        "ngoac-don",
        "xuong-dong",
        "kep-rong",
        "don-rong",
        "thieu-ngoac",
        "rong",
    ],
)
def test_value_is_read_like_compose_reads_env_file(raw, value):
    assert env_value(raw) == value


def test_up_moves_declared_keys_and_channel_settings_out_of_env(home, cli, docker):
    add_app(home, "nghi-phep", [service(), service("NGHI_PHEP_OLLAMA_KEY", "ollama")])
    add_app(home, "smtp", [service("SMTP_PASSWORD")])
    add_app(home, "kpi", [service("KPI_AI_KEY")], folder="khac")
    set_env(home, NGHI_PHEP_AI_KEY='"sk-or-v1 abc"', NGHI_PHEP_OLLAMA_KEY="", SMTP_HOST="may-chu")
    set_env(home, KPI_AI_KEY="y", TELEGRAM_API_URL="http://bot-api:8081")
    before = env_text(home)
    answer(docker, ["NGHI_PHEP_AI_KEY", "SMTP_HOST"])

    result = cli("up", "--home", home)

    assert result.exit_code == 0, result.output
    assert given(docker) == {
        "keys": [{"app": "nghi-phep", "key": "NGHI_PHEP_AI_KEY", "value": "sk-or-v1 abc"}],
        "settings": {"SMTP_HOST": "may-chu"},
    }
    assert "Đã chuyển từ file .env vào OpenBao: NGHI_PHEP_AI_KEY, SMTP_HOST." in result.output
    left = before.replace('NGHI_PHEP_AI_KEY="sk-or-v1 abc"\n', "").replace(
        "SMTP_HOST=may-chu\n", ""
    )
    assert env_text(home) == left
    prefix = f"{home.resolve()}: compose"
    assert docker.calls[:2] == [
        f"{prefix} run --rm -T core python -m saigonos_core.keystore import",
        f"{prefix} up -d --wait",
    ]


def test_apply_moves_key_of_new_app(home, cli, docker, tmp_path):
    source = tmp_path / "nghi-phep"
    source.mkdir()
    manifest = {"name": "nghi-phep", "services": [service()]}
    (source / "saigonos-app.json").write_text(json.dumps(manifest), encoding="utf-8")
    set_env(home, NGHI_PHEP_AI_KEY="sk-1")
    answer(docker, ["NGHI_PHEP_AI_KEY"])

    result = cli("apply", "--home", home, source)

    assert result.exit_code == 0, result.output
    assert docker.calls[-1].endswith(f"{IN_CORE} python -m saigonos_core.keystore import")
    assert "NGHI_PHEP_AI_KEY" not in env_text(home)


def test_up_without_keys_in_env_asks_nothing(home, cli, docker):
    add_app(home, "nghi-phep", [service()])
    before = env_text(home)

    result = cli("up", "--home", home)

    assert result.exit_code == 0
    assert not any("keystore" in call for call in docker.calls)
    assert env_text(home) == before


def test_answer_after_build_log_is_understood(home, docker):
    set_env(home, SMTP_HOST="may-chu")
    log = "#1 [internal] load build definition\n#2 DONE 0.0s\n"
    docker.reply("keystore", log + json.dumps({"saved": ["SMTP_HOST"], "problems": []}) + "\n")

    assert move_keys(home) == Moved(["SMTP_HOST"], [])
    assert "SMTP_HOST" not in env_text(home)


@pytest.mark.parametrize("output", ["", "#1 DONE", "[]"], ids=["rong", "log", "danh-sach"])
def test_answer_that_is_not_understood_keeps_env(home, cli, docker, output):
    set_env(home, SMTP_HOST="may-chu")
    docker.reply("keystore", output)

    result = cli("up", "--home", home)

    assert result.exit_code == 0
    assert "Chưa chuyển được khóa từ file .env vào OpenBao" in result.output
    assert "SMTP_HOST=may-chu" in env_text(home)


def test_every_line_of_moved_key_is_removed(home, docker):
    add_app(home, "nghi-phep", [service()])
    set_env(home, NGHI_PHEP_AI_KEY="cu")
    set_env(home, NGHI_PHEP_AI_KEY="moi")
    answer(docker, ["NGHI_PHEP_AI_KEY"])

    assert move_keys(home) == Moved(["NGHI_PHEP_AI_KEY"], [])
    assert given(docker)["keys"][0]["value"] == "moi"
    assert "NGHI_PHEP_AI_KEY" not in env_text(home)


def test_key_that_cannot_be_moved_stays_in_env_and_up_goes_on(home, cli, docker):
    set_env(home, SMTP_HOST="may-chu", TELEGRAM_BOT_TOKEN="1:a")
    answer(docker, ["TELEGRAM_BOT_TOKEN"], ["SMTP_HOST: thiếu địa chỉ người gửi"])

    result = cli("up", "--home", home)

    assert result.exit_code == 0
    assert "Chưa chuyển được từ file .env vào OpenBao SMTP_HOST: thiếu địa chỉ" in result.output
    assert "SMTP_HOST=may-chu\n" in env_text(home)
    assert "TELEGRAM_BOT_TOKEN" not in env_text(home)


def test_up_tells_when_openbao_cannot_be_reached_and_keeps_env(home, cli, docker):
    set_env(home, SMTP_HOST="may-chu")
    before = env_text(home)
    docker.reply("keystore", error="Không gọi được OpenBao", code=1)

    result = cli("up", "--home", home)

    assert result.exit_code == 0
    assert (
        "Chưa chuyển được khóa từ file .env vào OpenBao: Lệnh docker compose run" in result.output
    )
    assert docker.calls[-1].endswith("compose up -d --wait")
    assert env_text(home) == before


def calls_of(docker, home):
    prefix = f"{home.resolve()}: compose "
    return [call.removeprefix(prefix) for call in docker.calls]


def test_up_moves_passwords_of_services_before_anything_starts(home, cli, docker):
    before = env_text(home)
    set_env(home, POSTGRES_PASSWORD="cu-1", CORE_DB_PASSWORD='"cu 2"', GRAFANA_CLIENT_SECRET="")

    result = cli("up", "--home", home)

    assert result.exit_code == 0, result.output
    assert calls_of(docker, home) == ["run --rm -T secrets import", "up -d --wait"]
    given = (docker.directory / "secrets.in").read_text(encoding="utf-8")
    assert given == "POSTGRES_PASSWORD=cu-1\nCORE_DB_PASSWORD=cu 2\n"
    assert env_text(home) == f"{before}GRAFANA_CLIENT_SECRET=\n"
    assert "Đã chuyển 2 mật khẩu của các service từ file .env vào OpenBao." in result.output


def test_up_stops_when_passwords_cannot_be_moved(home, cli, docker):
    set_env(home, POSTGRES_PASSWORD="cu-1")
    before = env_text(home)
    docker.reply("secrets", code=1)

    result = cli("up", "--home", home)

    assert result.exit_code == 1
    assert "Chưa chuyển được mật khẩu của các service" in result.output
    assert calls_of(docker, home) == ["run --rm -T secrets import"]
    assert env_text(home) == before


def test_up_and_init_need_unseal_key_and_tell_what_to_do_when_it_is_lost(home, cli, docker):
    (home / UNSEAL_KEY).unlink()

    results = [
        cli(*command, "--home", home)
        for command in (("up",), ("init",), ("keys", "reset", "--yes"))
    ]

    for result in results:
        assert result.exit_code != 0
        assert "Không có file khóa mở OpenBao" in result.output
        assert "saigonos keys reset --new-openbao-key" in result.output
    assert docker.calls == []
    assert not (home / UNSEAL_KEY).exists()


def test_keys_list_tells_purpose_of_every_password(cli, docker):
    result = cli("keys", "list")

    assert result.exit_code == 0
    assert len(result.output.splitlines()) == len(SERVICE_KEYS)
    assert "CORE_DOWNLOAD_KEY" in result.output
    assert "Khóa ký đường dẫn tải file" in result.output
    assert docker.calls == []


def test_keys_show_prints_one_password(home, cli, docker):
    docker.reply("secrets", output="mat-khau-1\n")

    result = cli("keys", "show", "--home", home, "KEYCLOAK_ADMIN_PASSWORD")
    unknown = cli("keys", "show", "--home", home, "KHAC")

    assert (result.exit_code, result.output) == (0, "mat-khau-1\n")
    assert calls_of(docker, home) == ["run --rm -T --no-deps secrets show KEYCLOAK_ADMIN_PASSWORD"]
    assert unknown.exit_code == 2


def test_keys_rotate_changes_named_passwords_or_all(home, cli, docker):
    named = cli("keys", "rotate", "--home", home, "--yes", "CORE_DB_PASSWORD", "APISIX_ADMIN_KEY")
    every = cli("keys", "rotate", "--home", home, "--yes", "--all")
    nothing = cli("keys", "rotate", "--home", home, "--yes")
    both = cli("keys", "rotate", "--home", home, "--yes", "--all", "APISIX_ADMIN_KEY")
    asked = cli("keys", "rotate", "--home", home, "--all")

    assert (named.exit_code, every.exit_code) == (0, 0)
    assert calls_of(docker, home) == [
        "run --rm apps rotate CORE_DB_PASSWORD APISIX_ADMIN_KEY",
        "run --rm apps rotate",
    ]
    assert (nothing.exit_code, both.exit_code) == (2, 2)
    assert asked.exit_code == 1
    assert "Các service dùng mật khẩu này sẽ chạy lại." in asked.output


def reset_calls(home):
    account = f"saigonos-{key_id(read_key(home / UNSEAL_KEY))}"
    return [
        "up -d --wait postgres",
        "exec -T -e KEYS_ON_CHANGE= postgres sh /saigonos/run.sh sh /config/reset-passwords.sh",
        "run --rm -T -e KEYS_ON_CHANGE= keycloak bootstrap-admin user --optimized --no-prompt "
        f"--username={account} --password:env KC_BOOTSTRAP_ADMIN_PASSWORD",
        "up -d --wait",
    ]


def test_keys_reset_sets_holders_to_passwords_of_openbao(home, cli, docker):
    before = env_text(home), read_key(home / UNSEAL_KEY)

    result = cli("keys", "reset", "--home", home, "--yes")

    assert result.exit_code == 0, result.output
    assert calls_of(docker, home) == ["down", *reset_calls(home)]
    assert (env_text(home), read_key(home / UNSEAL_KEY)) == before


def test_keys_reset_with_new_key_starts_openbao_from_empty(home, cli, docker):
    volumes = {"volumes": {"openbao-data": {"name": "home_openbao-data"}}}
    docker.reply("config", output=json.dumps(volumes))
    before = read_key(home / UNSEAL_KEY)
    (home / UNSEAL_KEY).unlink()

    refused = cli("keys", "reset", "--home", home, "--new-openbao-key")
    assert (refused.exit_code, docker.calls) == (1, [])
    assert "cấu hình Telegram và email đã nhập trên console sẽ mất" in refused.output

    result = cli("keys", "reset", "--home", home, "--new-openbao-key", "--yes")

    assert result.exit_code == 0, result.output
    fresh = read_key(home / UNSEAL_KEY)
    assert fresh != before
    assert f"{KEY_ID}={key_id(fresh)}\n" in env_text(home)
    assert calls_of(docker, home)[:2] == ["down", "config --format json"]
    assert docker.calls[2].endswith(": volume rm --force home_openbao-data")
    assert calls_of(docker, home)[3:] == reset_calls(home)
    assert "Hãy giữ riêng một bản của file này" in result.output


def test_keys_reset_tells_reason_and_does_not_start_when_it_fails(home, cli, docker):
    docker.reply("exec", error="khong ket noi duoc", code=1)

    result = cli("keys", "reset", "--home", home, "--yes")

    assert result.exit_code == 1
    assert "Chưa đặt lại được mật khẩu: Lệnh docker compose exec" in result.output
    assert "up -d --wait" not in calls_of(docker, home)


def test_old_key_file_is_deleted_by_init(home, cli):
    (home / "app-keys.env").write_text("APP_KEY_X=1\n", encoding="utf-8")

    cli("init", "--home", home)

    assert not (home / "app-keys.env").exists()


def test_up_refuses_folder_that_is_not_working_folder(tmp_path, cli, docker):
    result = cli("up", "--home", tmp_path / "chua-co")

    assert result.exit_code == 1
    assert "Hãy chạy lệnh saigonos init trước." in result.output
    assert not (tmp_path / "chua-co").exists()


def test_broken_manifest_and_service_list_are_skipped(home):
    add_app(home, "nghi-phep", "khong-phai-danh-sach")
    add_app(home, "don-tu", [42, {"name": "ai"}, service("DON_TU_AI_KEY")])
    (home / "apps" / "hong").mkdir()
    (home / "apps" / "hong" / "saigonos-app.json").write_text("{", encoding="utf-8")

    assert [item.key for item in declared_keys(home / "apps")] == ["DON_TU_AI_KEY"]


def test_doctor_tells_whether_openbao_has_key_of_each_service(home):
    add_app(home, "nghi-phep", [service(), service("NGHI_PHEP_OLLAMA_KEY", "ollama")])
    set_env(home, NGHI_PHEP_OLLAMA_KEY="ol-1", CORE_DB_PASSWORD="cu")

    assert service_key_checks(home, {"nghi-phep": [KEY], "kpi": ["NGHI_PHEP_OLLAMA_KEY"]}) == [
        Check("Service nghi-phep/ai", True, "đang bật"),
        Check(
            "Service nghi-phep/ollama",
            True,
            "đang tắt vì chưa có khóa NGHI_PHEP_OLLAMA_KEY. Khóa được nhập trên console",
        ),
    ]
    assert waiting_checks(home) == [
        Check(
            KEYS_NAME,
            False,
            "CORE_DB_PASSWORD, NGHI_PHEP_OLLAMA_KEY còn nằm trong file .env. Hãy chạy saigonos up",
        )
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, []),
        ("", []),
        ("192.168.1.50, 10.0.0.0/24", [(True, "cho gọi tới 192.168.1.50, 10.0.0.0/24")]),
        ('"192.168.1.0/24"', [(True, "cho gọi tới 192.168.1.0/24")]),
        (
            "192.168.1.0/24 khong-phai 10.0.0.0/33",
            [
                (
                    False,
                    "SAIGONOS_SERVICE_NETWORKS có giá trị không phải dải mạng: "
                    "khong-phai, 10.0.0.0/33. Service core bỏ qua các giá trị này",
                )
            ],
        ),
        (
            "127.0.0.1, 192.168.1.0/24, 169.254.0.0/16",
            [
                (
                    False,
                    "lõi không gọi tới 127.0.0.1, 169.254.0.0/16 dù có trong "
                    "SAIGONOS_SERVICE_NETWORKS, vì đây là dải loopback, link-local hoặc multicast",
                )
            ],
        ),
    ],
    ids=["khong-dat", "trong", "hop-le", "co-ngoac", "sai", "luon-bi-chan"],
)
def test_doctor_checks_local_networks_that_services_may_reach(home, value, expected):
    if value is not None:
        set_env(home, SAIGONOS_SERVICE_NETWORKS=value)

    assert network_checks(home) == [Check(NETWORKS_NAME, *check) for check in expected]


def test_doctor_lists_network_check_after_service_checks(home, monkeypatch):
    set_env(home, SAIGONOS_SERVICE_NETWORKS="khong-phai")
    monkeypatch.setattr("saigonos.doctor.service_checks", lambda home: [])
    monkeypatch.setattr("saigonos.doctor.gateway_checks", lambda *args: [])
    monkeypatch.setattr("saigonos.doctor.app_checks", lambda *args: [])
    monkeypatch.setattr("saigonos.doctor.root_checks", lambda *args: [])

    assert [check.name for check in run_checks(home, "http://localhost:9080")] == [NETWORKS_NAME]
