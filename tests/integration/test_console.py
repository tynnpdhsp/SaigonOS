# SPDX-License-Identifier: Apache-2.0
import gzip
import io
import json
import re
import secrets
import tarfile
import time
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "phong-may"
APP = "phong-may"
TEACHER = "phong-may.giao-vien"
CLIENT = "console"
DENIED = "Chỉ tài khoản quản trị mới vào được trang này."
NEEDS_OTP = "Trang quản trị cần đăng nhập bằng mật khẩu và mã OTP."
REFUSED = "Không xác nhận được yêu cầu này do quản trị viên đã đăng nhập bằng OTP gửi."
USERS = "/auth/admin/realms/saigonos/users"
FRESH = 40
ODD = "Chọn; DROP TABLE phong -- <script>"


class Console:
    def __init__(self, stack):
        self.stack = stack
        self.user = stack.new_user(role="admin")
        redirect = f"{stack.url}/console/"
        first, otp = stack.browser_login(CLIENT, redirect, self.user)
        assert first.status == 200, first.body
        self.without_otp = json.loads(first.body)["access_token"]
        reply, _ = stack.browser_login(CLIENT, redirect, self.user, otp)
        self.keep(reply)

    def keep(self, reply):
        assert reply.status == 200, reply.body
        self.tokens = json.loads(reply.body)
        self.at = time.monotonic()

    @property
    def token(self):
        if time.monotonic() - self.at > FRESH:
            form = {
                "grant_type": "refresh_token",
                "client_id": CLIENT,
                "refresh_token": self.tokens["refresh_token"],
            }
            url = f"{self.stack.url}/auth/realms/saigonos/protocol/openid-connect/token"
            self.keep(self.stack.call("POST", url, form=form))
        return self.tokens["access_token"]

    def call(self, method, path, body=None, content=None, token=None):
        return self.stack.call(
            method,
            f"{self.stack.url}/console/api/{path}",
            token=token or self.token,
            body=body,
            content=content,
        )

    def json(self, method, path, body=None):
        reply = self.call(method, path, body)
        assert 200 <= reply.status < 300, reply.body
        return json.loads(reply.body)

    def upload(self, content, name="goi.tar.gz"):
        package = self.json("POST", "packages", {"name": name, "size": len(content)})
        for part, at in enumerate(range(0, len(content), package["part_size"])):
            piece = content[at : at + package["part_size"]]
            reply = self.call("PUT", f"packages/{package['id']}/parts/{part}", content=piece)
            assert reply.status == 204, reply.body
        return package["id"]

    def run(self, timeout=90, **job):
        return self.wait(self.json("POST", "jobs", job)["id"], timeout)

    def wait(self, job_id, timeout=90):
        deadline = time.monotonic() + timeout
        while (job := self.json("GET", f"jobs/{job_id}"))["status"] in ("waiting", "running"):
            assert time.monotonic() < deadline, job
            time.sleep(0.5)
        return job

    def draft(self, **wanted):
        return self.json("GET", f"drafts/{self.json('POST', 'drafts', wanted)['id']}")

    def publish(self, draft):
        body = {"revision": draft["revision"], "manifest": draft["manifest"]}
        saved = self.json("PUT", f"drafts/{draft['id']}", body)
        assert saved["problems"] == []
        package = self.json("POST", f"drafts/{draft['id']}/package")["id"]
        plan = self.run(action="check", package_id=package)["plan"]
        assert plan["problems"] == []
        job = self.run(action="install", package_id=package)
        assert job["status"] == "done", job["lines"]
        assert self.call("DELETE", f"drafts/{draft['id']}").status == 204
        return plan

    def app(self, name):
        return next((app for app in self.json("GET", "apps") if app["name"] == name), None)


def package_of(folder, **extra):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        archive.add(folder, arcname=folder.name)
        for name, content in extra.items():
            info = tarfile.TarInfo(f"{folder.name}/ui/{name}.bin")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return output.getvalue()


@pytest.fixture(scope="module")
def console(stack):
    return Console(stack)


def page_status(stack, path):
    return stack.call("GET", f"{stack.url}{path}").status


def wait_for(found, message, timeout=30):
    deadline = time.monotonic() + timeout
    while not found():
        assert time.monotonic() < deadline, message
        time.sleep(0.5)


def test_only_admin_can_log_in_to_console(stack):
    user = stack.new_user()
    with pytest.raises(AssertionError) as error:
        stack.browser_login(CLIENT, f"{stack.url}/console/", user)

    assert DENIED in str(error.value)


def test_gateway_and_core_refuse_calls_without_admin_and_otp(stack, console):
    teacher = stack.token(stack.new_user())
    url = f"{stack.url}/console/api/apps"

    without_otp = stack.call("GET", url, token=console.without_otp)
    other = stack.call("GET", url, token=teacher)

    assert stack.call("GET", url).status == 401
    assert stack.call("GET", url, token="khong-phai-token").status == 401
    assert (without_otp.status, without_otp.body.decode()) == (403, NEEDS_OTP)
    assert other.status == 403
    assert DENIED in other.body.decode()


def test_page_of_console_is_served_with_strict_policy(stack):
    page = stack.call("GET", f"{stack.url}/console/")
    script = re.search(rb'src="(/console/assets/[^"]+)"', page.body)[1].decode()

    assert page.status == 200
    assert "default-src 'none'" in page.headers["Content-Security-Policy"]
    assert page_status(stack, script) == 200
    assert page_status(stack, "/console/ung-dung") == 200


def test_admin_installs_updates_and_removes_sample_app(stack, console):
    package = console.upload(package_of(EXAMPLE, lon=secrets.token_bytes(3 * 1024 * 1024)))

    early = console.call("POST", "jobs", {"action": "install", "package_id": package})
    plan = console.run(action="check", package_id=package)
    installed = console.run(action="install", package_id=package)

    assert early.status == 409
    assert (plan["status"], plan["plan"]["problems"]) == ("done", [])
    assert plan["plan"]["sql"][0] == "0001_phong.sql"
    assert {role["new"] for role in plan["plan"]["roles"]} == {True}
    assert installed["status"] == "done", installed["lines"]
    assert installed["lines"][-1].startswith("Đã cài đặt ứng dụng phong-may ")
    app = console.app(APP)
    assert (app["installed"], app["ui"], len(app["roles"])) == (True, True, 4)
    assert page_status(stack, f"/apps/{APP}/") == 200
    assert (stack.home / "apps" / APP / "ui" / "lon.bin").stat().st_size == 3 * 1024 * 1024
    assert stack.saigonos("doctor").returncode == 0

    again = console.upload(package_of(EXAMPLE))
    update = console.run(action="check", package_id=again)["plan"]
    assert update["installed"] == app["version"]
    assert (update["sql"], {role["new"] for role in update["roles"]}) == ([], {False})
    assert console.run(action="install", package_id=again)["status"] == "done"
    assert not (stack.home / "apps" / APP / "ui" / "lon.bin").exists()

    removed = console.run(action="remove", app=APP)
    assert removed["status"] == "done", removed["lines"]
    assert console.app(APP)["installed"] is False
    assert page_status(stack, f"/apps/{APP}/") == 404
    assert not (stack.home / "apps" / APP).exists()
    assert stack.sql("SELECT count(*) FROM phong_may.phong") != [["0"]]
    history = [(job["action"], job["status"]) for job in console.json("GET", "jobs")[:3]]
    assert history == [("remove", "done"), ("install", "done"), ("install", "done")]


def test_admin_assigns_role_of_app_with_token_of_console(stack, console):
    stack.admin("POST", "/roles", {"name": TEACHER})
    user = stack.new_user()
    path = f"{stack.url}{USERS}/{user.id}/role-mappings/realm"
    role = json.loads(
        stack.call(
            "GET", f"{stack.url}/auth/admin/realms/saigonos/roles/{TEACHER}", token=console.token
        ).body
    )

    given = stack.call("POST", path, token=console.token, body=[role])
    listed = json.loads(stack.call("GET", path, token=console.token).body)
    taken = stack.call("DELETE", path, token=console.token, body=[role])

    assert (given.status, taken.status) == (204, 204)
    assert TEACHER in {item["name"] for item in listed}


def test_package_with_problems_changes_nothing(stack, console, tmp_path):
    folder = tmp_path / "hong"
    folder.mkdir()
    (folder / "saigonos-app.json").write_text('{"name": "hong"}', encoding="utf-8")
    package = console.upload(package_of(folder))

    plan = console.run(action="check", package_id=package)["plan"]
    install = console.call("POST", "jobs", {"action": "install", "package_id": package})

    assert any("version" in problem for problem in plan["problems"])
    assert install.status == 409
    assert console.app("hong") is None


def app_rows(stack, user, method, path, body=None):
    url = f"{stack.url}/apps/thiet-bi-moi/api/{path}"
    token = stack.app_token(user, "thiet-bi-moi")
    keep = {"Prefer": "return=representation"}
    return stack.call(method, url, token=token, body=body, headers=keep)


def test_app_is_built_from_template_changed_and_reopened(stack, console):
    draft = console.draft(template="thiet-bi", title="Thiết bị mới")
    rooms = draft["manifest"]["entities"][1]
    rooms["fields"][1]["hint"] = ODD
    first = console.publish(draft)
    user = stack.new_user(role="thiet-bi-moi.quan-ly")
    wait_for(lambda: app_rows(stack, user, "GET", "phong").status == 200, "Chưa có API")
    added = app_rows(stack, user, "POST", "phong", {"ma": "P1", "ten": "Phòng Đào tạo"})

    again = console.draft(app="thiet-bi-moi")
    again["manifest"]["entities"][1]["fields"][2] = {
        **{"name": "suc_chua", "title": "Sức chứa", "type": "integer"},
        **{"required": True, "default": 20},
    }
    second = console.publish(again)
    [row] = json.loads(app_rows(stack, user, "GET", "phong?select=ma,suc_chua").body)
    versions = console.json("GET", "apps/thiet-bi-moi/versions")
    old = console.draft(app="thiet-bi-moi", version=versions[1]["id"])

    assert (first["version"], first["model"][0]) == (
        "1.0.0",
        "Thêm bảng Thiết bị (thiet_bi) có 8 trường.",
    )
    assert added.status == 201
    assert (second["installed"], second["version"]) == ("1.0.0", "1.1.0")
    assert second["model"] == [
        "Thêm trường Sức chứa (suc_chua) vào bảng Phòng.",
        "Bỏ trường Tầng (tang) khỏi bảng Phòng, dữ liệu đã nhập được giữ lại.",
    ]
    assert row == {"ma": "P1", "suc_chua": 20}
    assert [version["version"] for version in versions] == ["1.1.0", "1.0.0"]
    assert {version["installed_name"] for version in versions} != {None}
    assert old["manifest"]["entities"][1]["fields"][1]["hint"] == ODD
    assert [field["name"] for field in old["published"]["hidden"]["fields"]["phong"]] == ["tang"]
    assert console.call("DELETE", f"drafts/{old['id']}").status == 204


def test_package_of_built_app_installs_with_command(stack, console, tmp_path):
    package = console.call("GET", "apps/thiet-bi-moi/package")
    with zipfile.ZipFile(io.BytesIO(package.body)) as archive:
        (tmp_path / "saigonos-app.json").write_bytes(archive.read("saigonos-app.json"))

    applied = stack.saigonos("apply", str(tmp_path))

    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert applied.stdout.endswith("Không có gì thay đổi.\n")
    assert console.app("thiet-bi-moi")["editable"] is True


ASSETS = {
    "name": "tai_san",
    "title": "Tài sản",
    "fields": [
        {"name": "ma", "title": "Mã", "required": True, "unique": True},
        {"name": "ten", "title": "Tên", "required": True},
        {"name": "so_luong", "title": "Số lượng", "type": "integer", "default": 2},
        {"name": "gap_doi", "title": "Gấp đôi", "type": "formula", "formula": "so_luong * 2"},
    ],
    "access": [{"roles": ["tai-san-moi.quan-ly"], "allow": ["read", "create"]}],
    "rows_from": {"sheet": "abc", "file": "tai-san.xlsx", "count": 1000, "columns": {"ma": 0}},
}


def test_app_is_built_from_sheet_together_with_its_rows(stack, console):
    rows = [{"ma": f"TS-{number:04}", "ten": f"{ODD} {number}"} for number in range(1000)]
    rows[0]["so_luong"] = 7
    draft = console.draft(title="Tài sản mới")
    draft["manifest"]["entities"] = [ASSETS]
    files = f"drafts/{draft['id']}/files"
    for name in ("sheet/abc", "data/tai_san"):
        content = gzip.compress(json.dumps(rows).encode())
        assert console.call("PUT", f"{files}/{name}", content=content).status == 204
    assert console.json("GET", f"{files}/sheet/abc") == rows

    plan = console.publish(draft)
    table = "tai_san_moi.tai_san"
    first = stack.sql(f"SELECT ma, so_luong, gap_doi FROM {table} ORDER BY id LIMIT 2")
    logged = "SELECT count(*) FROM core.audit_log WHERE table_schema = 'tai_san_moi'"

    assert plan["model"] == [
        "Thêm bảng Tài sản (tai_san) có 4 trường.",
        "Thêm 1.000 dòng có sẵn vào bảng Tài sản.",
    ]
    assert [[ma, int(count), float(double)] for ma, count, double in first] == [
        ["TS-0000", 7, 14.0],
        ["TS-0001", 2, 4.0],
    ]
    assert stack.sql(logged) == [["1000"]]

    again = console.draft(app="tai-san-moi")
    again["manifest"]["entities"][0]["fields"][1]["title"] = "Tên tài sản"
    console.publish(again)
    assert stack.sql(f"SELECT count(*) FROM {table}") == [["1000"]]


def test_rows_that_break_a_rule_leave_no_table_behind(stack, console):
    draft = console.draft(title="Tài sản sai")
    rule = {
        **{"name": "it_nhat", "kind": "check", "message": "Mỗi tài sản có ít nhất một cái."},
        "check": [{"field": "so_luong", "op": ">=", "value": 1}],
    }
    access = [{"roles": ["tai-san-sai.quan-ly"], "allow": ["read"]}]
    draft["manifest"]["entities"] = [ASSETS | {"rules": [rule], "access": access}]
    rows = [{"ma": "TS-1", "ten": "Bàn"}, {"ma": "TS-2", "ten": "Ghế", "so_luong": 0}]
    path = f"drafts/{draft['id']}"
    content = gzip.compress(json.dumps(rows).encode())
    assert console.call("PUT", f"{path}/files/data/tai_san", content=content).status == 204
    console.json("PUT", path, {"revision": 1, "manifest": draft["manifest"]})
    package = console.json("POST", f"{path}/package")["id"]
    assert console.run(action="check", package_id=package)["plan"]["problems"] == []

    job = console.run(action="install", package_id=package)

    assert job["status"] == "failed"
    assert job["lines"][-1].startswith(
        "Dòng 2 (TS-2) không thêm được vào bảng Tài sản: Mỗi tài sản có ít nhất một cái."
    )
    assert stack.sql("SELECT to_regclass('tai_san_sai.tai_san') IS NULL") == [["t"]]
    assert console.call("DELETE", path).status == 204


def test_account_made_on_console_is_known_to_core(stack, console):
    name = f"tk-{secrets.token_hex(4)}"
    account = {
        **{"username": name, "firstName": "Hà", "lastName": "Đặng Thị Thu", "enabled": True},
        "attributes": {"unit": ["Phòng Kế toán"]},
        "credentials": [{"type": "password", "value": "Kt7v-Gq4w-Ck7h", "temporary": True}],
    }
    made = stack.call("POST", f"{stack.url}{USERS}", token=console.token, body=account)
    asked = console.call("POST", "people/sync")
    query = f"SELECT full_name, unit, active FROM core.people WHERE username = '{name}'"

    assert (made.status, asked.status) == (201, 202)
    known = [["Đặng Thị Thu Hà", "Phòng Kế toán", "t"]]
    wait_for(lambda: stack.sql(query) == known, "Chưa đồng bộ tài khoản mới", timeout=20)
    assert "Phòng Kế toán" in console.json("GET", "units")


def test_drafts_stay_out_of_reach_of_others(stack, console):
    url = f"{stack.url}/console/api/drafts"

    assert stack.call("GET", url, token=console.without_otp).status == 403
    assert stack.call("POST", url, token=stack.token(stack.new_user()), body={}).status == 403
    for table in ("app_drafts", "app_draft_files", "app_versions"):
        query = f"SELECT has_table_privilege('authenticated', 'core.{table}', 'SELECT')"
        assert stack.sql(query) == [["f"]]


def test_job_written_without_token_of_admin_is_refused(stack, console):
    [[job_id]] = stack.sql(
        "INSERT INTO core.app_jobs (action, app, requested_by) "
        "VALUES ('remove', 'phong-may', 'ke-gia-mao') RETURNING id"
    )[:1]

    job = console.wait(int(job_id))

    assert job["status"] == "failed"
    assert job["lines"][0].startswith(REFUSED)


def test_tokens_leave_database_and_never_reach_audit_log(stack, console):
    console.run(action="remove", app="khong-co")

    assert stack.sql("SELECT count(*) FROM core.app_job_tokens") == [["0"]]
    query = "SELECT count(*) FROM core.audit_log WHERE new_row::text LIKE '%eyJ%'"
    assert stack.sql(query) == [["0"]]
    actors = "SELECT DISTINCT actor FROM core.audit_log WHERE table_name = 'app_jobs'"
    assert [console.user.id] in stack.sql(f"{actors} AND operation = 'INSERT'")


def test_core_service_role_cannot_run_or_read_jobs_of_installer(stack):
    for table, right in (
        ("app_job_tokens", "SELECT"),
        ("app_jobs", "UPDATE"),
        ("app_package_parts", "UPDATE"),
        ("installer_state", "UPDATE"),
    ):
        query = f"SELECT has_table_privilege('core_service', 'core.{table}', '{right}')"
        assert stack.sql(query) == [["f"]]


def test_system_page_lists_working_services_and_backups(stack, console):
    bundle = stack.home / "backups" / "saigonos-20261230-010000.tar.gz"
    bundle.write_bytes(b"goi")
    try:
        wait_for(
            lambda: console.json("GET", "system")["backups"],
            "Service installer chưa ghi danh sách bản sao lưu",
            timeout=45,
        )
        system = console.json("GET", "system")
    finally:
        bundle.unlink()

    assert {service["name"] for service in system["services"] if not service["ok"]} == set()
    assert {"installer", "clamav", "operaton"} <= {item["name"] for item in system["services"]}
    assert system["backups"][0]["size"] == 3
    assert 0 < system["disk_free"] < system["disk_total"]


def test_installer_stopped_in_the_middle_closes_its_job(stack, console):
    stack.compose("stop", "installer")
    [[job_id]] = stack.sql(
        "INSERT INTO core.app_jobs (action, app, status, requested_by) "
        "VALUES ('remove', 'phong-may', 'running', 'x') RETURNING id"
    )[:1]
    stack.compose("up", "-d", "--wait", "installer")

    job = console.wait(int(job_id))

    assert (job["status"], job["lines"][0][:35]) == (
        "failed",
        "Service installer đã dừng giữa chừn",
    )
