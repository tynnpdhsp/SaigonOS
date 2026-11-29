# SPDX-License-Identifier: Apache-2.0
import json
import stat

import pytest

from saigonos import compose
from saigonos.doctor import Check, service_key_checks
from saigonos.keys import RESERVED_PREFIXES, allowed, declared_keys
from saigonos_core.manifest import RESERVED_KEY_PREFIXES, key_error

KEY = "NGHI_PHEP_AI_KEY"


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


def key_file(home):
    return (home / "app-keys.env").read_text(encoding="utf-8")


def test_command_line_and_core_use_same_rule_for_key_names():
    keys = ["NGHI_PHEP_AI_KEY", "NGHI_PHEP_", "KPI_AI_KEY", "APISIX_ADMIN_KEY", "nghi_phep_x"]
    keys += ["SMTP_PASSWORD", "NGHI_PHEPX_KEY", "NGHI_PHEP_A-B"]

    assert RESERVED_PREFIXES == RESERVED_KEY_PREFIXES
    for app in ("nghi-phep", "smtp", "kpi"):
        for key in keys:
            valid_name = key.isupper() and "-" not in key
            assert allowed(app, key) == (valid_name and key_error(app, key) is None), (app, key)


def test_init_creates_private_and_empty_key_file(home):
    mode = stat.S_IMODE((home / "app-keys.env").stat().st_mode)

    assert key_file(home) == ""
    assert mode == 0o600


def test_up_gives_core_only_keys_that_apps_declare_and_env_sets(home, cli, docker):
    add_app(home, "nghi-phep", [service(), service("NGHI_PHEP_OLLAMA_KEY", "ollama")])
    add_app(home, "smtp", [service("SMTP_PASSWORD")])
    add_app(home, "kpi", [service("KPI_AI_KEY")], folder="khac")
    set_env(home, NGHI_PHEP_AI_KEY='"sk-or-v1 abc"', NGHI_PHEP_OLLAMA_KEY="", SMTP_PASSWORD="x")
    set_env(home, KPI_AI_KEY="y")

    result = cli("up", "--home", home)

    assert result.exit_code == 0, result.output
    assert key_file(home) == 'APP_KEY_NGHI_PHEP_AI_KEY="sk-or-v1 abc"\n'
    assert stat.S_IMODE((home / "app-keys.env").stat().st_mode) == 0o600
    assert docker.calls[0] == f"{home.resolve()}: compose up -d --wait"


def test_up_keeps_key_file_that_has_not_changed(home, cli, docker):
    add_app(home, "nghi-phep", [service()])
    set_env(home, NGHI_PHEP_AI_KEY="sk-1")
    cli("up", "--home", home)
    before = (home / "app-keys.env").stat()

    cli("up", "--home", home)

    after = (home / "app-keys.env").stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


def test_up_refuses_folder_that_is_not_working_folder(tmp_path, cli, docker):
    result = cli("up", "--home", tmp_path / "chua-co")

    assert result.exit_code == 1
    assert "Hãy chạy lệnh saigonos init trước." in result.output
    assert not (tmp_path / "chua-co").exists()


def test_compose_command_creates_missing_key_file(home, docker):
    (home / "app-keys.env").unlink()

    compose.command(home, "down")

    assert key_file(home) == ""


def test_broken_manifest_and_service_list_are_skipped(home):
    add_app(home, "nghi-phep", "khong-phai-danh-sach")
    add_app(home, "don-tu", [42, {"name": "ai"}, service("DON_TU_AI_KEY")])
    (home / "apps" / "hong").mkdir()
    (home / "apps" / "hong" / "saigonos-app.json").write_text("{", encoding="utf-8")

    assert [item.key for item in declared_keys(home / "apps")] == ["DON_TU_AI_KEY"]


def test_doctor_tells_whether_core_holds_key_of_each_service(home, cli, docker):
    add_app(home, "nghi-phep", [service(), service("NGHI_PHEP_OLLAMA_KEY", "ollama")])
    set_env(home, NGHI_PHEP_AI_KEY="sk-1")
    cli("up", "--home", home)
    off = service_key_checks(home)
    set_env(home, NGHI_PHEP_OLLAMA_KEY="ol-1")

    waiting = service_key_checks(home)

    assert off == [
        Check("Dịch vụ nghi-phep/ai", True, "đang bật"),
        Check(
            "Dịch vụ nghi-phep/ollama",
            True,
            "đang tắt vì file .env chưa có khóa NGHI_PHEP_OLLAMA_KEY",
        ),
    ]
    assert waiting[1] == Check(
        "Dịch vụ nghi-phep/ollama",
        False,
        "file .env đã có khóa NGHI_PHEP_OLLAMA_KEY nhưng service core chưa nhận. "
        "Hãy chạy saigonos up",
    )
