# SPDX-License-Identifier: Apache-2.0
import json
import random
import re
import time

import pytest
from console_api import Console

from saigonos import compose
from saigonos.keys import SERVICE_KEYS

pytestmark = pytest.mark.integration

CHOSEN = 'Tu-chon "1" $5 #x'


def wait_for(condition, message, timeout=120):
    deadline = time.monotonic() + timeout
    while not (found := condition()):
        assert time.monotonic() < deadline, message
        time.sleep(1)
    return found


def running(stack):
    rows = compose.containers(stack.home)
    return {name: row for name, row in rows.items() if row["State"] == "running"}


def started_at(stack):
    return {
        name: stack.inspect(row["ID"], "{{.State.StartedAt}}")
        for name, row in running(stack).items()
    }


def works(stack):
    wait_for(
        lambda: all(row["Health"] == "healthy" for row in running(stack).values()),
        "Có service chưa đạt healthcheck",
        timeout=180,
    )
    result = stack.saigonos("doctor")
    if result.returncode != 0:
        time.sleep(5)
        result = stack.saigonos("doctor")
    assert result.returncode == 0, result.stdout


def values_of(stack):
    stack.passwords.clear()
    return {name: stack.password(name) for name in SERVICE_KEYS}


def connects(stack, role, password):
    command = ("psql", "--host=postgres", f"--username={role}", "--dbname=saigonos")
    options = ("-e", f"PGPASSWORD={password}", "postgres", *command, "--command=SELECT 1")
    return stack.compose_result("exec", "-T", *options).returncode == 0


def test_passwords_are_random_and_stay_out_of_env_settings_and_disk(stack):
    values = values_of(stack)
    env = (stack.home / ".env").read_text(encoding="utf-8")
    containers = stack.compose("ps", "--all", "--quiet").split()
    settings = stack.run_docker("inspect", *containers).stdout
    options = ("run", "--rm", "-T", "backup", "-C", "/openbao", "-cf", "-", ".")
    store = stack.compose_result(*options)
    volumes = json.loads(stack.compose("config", "--format", "json"))["volumes"]
    memory = [volume["name"] for name, volume in volumes.items() if name.startswith("keys-")]

    assert all(re.fullmatch(r"[A-Za-z0-9]{32}", value) for value in values.values())
    assert len(set(values.values())) == len(SERVICE_KEYS)
    assert store.returncode == 0, store.stderr
    for name, value in values.items():
        assert name not in env
        assert value not in settings, name
        assert value not in store.stdout, name
    assert len(memory) == 12
    for name in memory:
        options = stack.run_docker("volume", "inspect", "--format", "{{.Options.type}}", name)
        assert options.stdout.strip() == "tmpfs"


def test_one_changed_password_restarts_only_service_that_uses_it(stack):
    old, before = stack.password("POSTGREST_DB_PASSWORD"), started_at(stack)

    result = stack.saigonos("keys", "rotate", "--yes", "POSTGREST_DB_PASSWORD")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Đã đổi POSTGREST_DB_PASSWORD: PostgREST đăng nhập PostgreSQL" in result.stdout
    wait_for(
        lambda: started_at(stack).get("postgrest") not in (None, before["postgrest"]),
        "PostgREST chưa chạy lại",
    )
    works(stack)
    after = started_at(stack)
    assert {name for name in before if after[name] != before[name]} == {"postgrest"}
    stack.passwords.clear()
    assert connects(stack, "authenticator", stack.password("POSTGREST_DB_PASSWORD"))
    assert not connects(stack, "authenticator", old)
    assert stack.api(stack.token(stack.new_user())).status == 200


def test_console_changes_every_password_while_system_keeps_working(stack):
    user, old, key = stack.new_user(), values_of(stack), stack.s3_key
    console = Console(stack)
    job = console.json("POST", "jobs", {"action": "rotate", "keys": list(SERVICE_KEYS)})["id"]

    state = f"SELECT status FROM core.app_jobs WHERE id = {job}"
    status = wait_for(
        lambda: (found := stack.sql(state)[0][0]) not in ("waiting", "running") and found,
        "Yêu cầu đổi mật khẩu chưa xong",
    )

    lines = stack.sql(f"SELECT array_to_string(lines, ' ') FROM core.app_jobs WHERE id = {job}")
    assert status == "done", lines
    fresh = values_of(stack)
    assert all(fresh[name] != old[name] for name in SERVICE_KEYS)
    assert not any(value in lines[0][0] for value in (*old.values(), *fresh.values()))
    time.sleep(10)
    works(stack)
    refused = stack.master_login("admin", old["KEYCLOAK_ADMIN_PASSWORD"])
    assert json.loads(refused.body)["error"] == "invalid_grant"
    assert stack.s3("GET", "/clean/khong-co", key)[0] == 403
    assert stack.s3("GET", "/clean/khong-co", stack.s3_key)[0] == 404
    assert stack.api(stack.token(user)).status == 200
    shown = console.json("GET", "keys")["passwords"]
    assert {item["name"] for item in shown if item["changed_name"]} == set(SERVICE_KEYS)
    assert [stack.saigonos("audit", "verify").returncode] == [0]


def test_system_comes_back_after_machine_restarts_services_in_any_order(stack):
    containers = [row["ID"] for row in running(stack).values()]
    stack.compose("stop", "--timeout", "20")
    random.shuffle(containers)

    stack.run_docker("start", *containers)

    wait_for(lambda: len(running(stack)) == len(containers), "Có service chưa chạy lại")
    works(stack)


def test_reset_replaces_password_changed_by_hand_with_chosen_one(stack):
    admin = json.loads(stack.admin("GET", "/users?username=admin&exact=true", realm="master").body)
    password = {"type": "password", "temporary": False, "value": "Doi-Bang-Tay-1"}
    path = f"/users/{admin[0]['id']}/reset-password"
    assert stack.admin("PUT", path, password, realm="master").status == 204

    started = stack.saigonos("up")
    told = stack.logs("realm")
    with (stack.home / ".env").open("a", encoding="utf-8") as env:
        env.write(f"KEYCLOAK_ADMIN_PASSWORD='{CHOSEN}'\n")
    reset = stack.ready(stack.saigonos("keys", "reset", "--yes"))

    assert started.returncode != 0
    assert "Hãy chạy saigonos keys reset để đặt lại." in told
    assert reset.returncode == 0, reset.stdout + reset.stderr
    works(stack)
    stack.passwords.clear()
    assert stack.password("KEYCLOAK_ADMIN_PASSWORD") == CHOSEN
    users = json.loads(stack.admin("GET", "/users", realm="master").body)
    assert [user["username"] for user in users] == ["admin"]


def test_lost_key_is_replaced_and_data_stays(stack):
    user, before = stack.new_user(), values_of(stack)
    (stack.home / "openbao" / "unseal.key").unlink()
    refused = stack.saigonos("up")

    reset = stack.ready(stack.saigonos("keys", "reset", "--new-openbao-key", "--yes"))

    assert refused.returncode == 1
    assert "saigonos keys reset --new-openbao-key" in refused.stderr
    assert reset.returncode == 0, reset.stdout + reset.stderr
    after = values_of(stack)
    assert all(after[name] != before[name] for name in SERVICE_KEYS)
    works(stack)
    assert stack.api(stack.token(user)).status == 200
