# SPDX-License-Identifier: Apache-2.0
import json
import re
import shutil
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "thiet-bi"
APP = "thiet-bi"
MANAGER = "thiet-bi.quan-ly"
STAFF = "thiet-bi.nhan-vien"
PLACES = ["Phòng Đào tạo", "Phòng Dự án", "Phòng Kế toán", "Phòng Ăn"]
IN_ORDER = ["Phòng Ăn", "Phòng Dự án", "Phòng Đào tạo", "Phòng Kế toán"]
KEEP = {"Prefer": "return=representation"}
VIEW = """
CREATE VIEW so_thiet_bi WITH (security_invoker = true) AS
SELECT phong.ten, count(thiet_bi.id) AS so_luong
FROM phong LEFT JOIN thiet_bi ON thiet_bi.phong = phong.id
GROUP BY phong.ten;
GRANT SELECT ON so_thiet_bi TO thiet_bi_user;
"""


def call(stack, user, method, path, body=None):
    url = f"{stack.url}/apps/{APP}/api/{path}"
    return stack.call(method, url, token=stack.app_token(user, APP), body=body, headers=KEEP)


def rows(stack, user, table, **query):
    reply = call(stack, user, "GET", f"{table}?{urlencode(query)}")
    assert reply.status == 200, reply.body
    return json.loads(reply.body)


def add(stack, user, table, **values):
    reply = call(stack, user, "POST", f"{table}?select=id", values)
    assert reply.status == 201, reply.body
    return json.loads(reply.body)[0]["id"]


def refusal(reply):
    error = json.loads(reply.body)
    return reply.status, error["code"], re.findall(r'constraint "([^"]+)"', error["message"])


def install(stack, folder, *options):
    result = stack.saigonos("apply", *options, str(folder))
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


@pytest.fixture(scope="module")
def devices(stack, tmp_path_factory):
    folder = tmp_path_factory.mktemp("mo-hinh") / APP
    shutil.copytree(EXAMPLE, folder)
    output = install(stack, folder)
    people = SimpleNamespace(
        folder=folder,
        output=output,
        manager=stack.new_user(role=MANAGER),
        staff=stack.new_user(role=STAFF),
        other=stack.new_user(role=STAFF),
        nobody=stack.new_user(),
    )
    deadline = time.monotonic() + 30
    while call(stack, people.manager, "GET", "phong").status != 200:
        assert time.monotonic() < deadline, "Chưa có API"
        time.sleep(0.5)
    people.rooms = {
        name: add(stack, people.manager, "phong", ma=f"P{index}", ten=name)
        for index, name in enumerate(PLACES)
    }
    people.printer = add(
        stack,
        people.manager,
        "thiet_bi",
        **{"ma": "TB-1", "ten": "Máy in Ánh Dương", "loai": "may_in"},
        **{"phong": people.rooms["Phòng Kế toán"], "ghi_chu": "Còn bảo hành"},
    )
    yield people
    removed = stack.saigonos("remove", APP, "--purge", "--yes")
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert stack.sql(f"SELECT count(*) FROM core.app_models WHERE app = '{APP}'") == [["0"]]


def test_app_of_one_file_is_installed_and_second_time_changes_nothing(stack, devices):
    for line in (
        "Thêm bảng Thiết bị (thiet_bi) có 8 trường.",
        f"Đã tạo realm role {STAFF}.",
        "Đã cài đặt ứng dụng thiet-bi 0.1.0.",
    ):
        assert f"{line}\n" in devices.output

    assert install(stack, devices.folder).endswith("Không có gì thay đổi.\n")
    assert install(stack, devices.folder, "--check").endswith(
        "Kế hoạch cài đặt: bảng, file SQL và role không có gì thay đổi.\n"
    )


def test_pages_of_app_come_from_core(stack, devices):
    page = stack.call("GET", f"{stack.url}/apps/{APP}/du-lieu/thiet_bi")
    script = re.search(rb'src="([^"]+)"></script>', page.body)[1].decode()
    model = stack.call("GET", f"{stack.url}/apps/{APP}/model.json")

    assert (page.status, stack.call("GET", f"{stack.url}{script}").status) == (200, 200)
    assert "<title>Quản lý thiết bị</title>" in page.body.decode()
    assert "default-src 'none'" in page.headers["Content-Security-Policy"]
    names = [entity["name"] for entity in json.loads(model.body)["entities"]]
    assert names == ["thiet_bi", "phong", "bao_hong"]


def test_rows_are_searched_without_accents_and_sorted_in_vietnamese(stack, devices):
    found = rows(stack, devices.staff, "thiet_bi", search_text="ilike.*may in anh*", select="ma")
    places = rows(stack, devices.staff, "phong", order="ten", select="ten")

    assert found == [{"ma": "TB-1"}]
    assert [place["ten"] for place in places] == IN_ORDER


def test_row_shows_who_made_it_and_the_row_it_points_to(stack, devices):
    [row] = rows(
        stack,
        devices.staff,
        "thiet_bi",
        id=f"eq.{devices.printer}",
        select="owner,owner_name,tinh_trang,place:phong!thiet_bi_phong_ref(ten)",
    )

    assert row == {
        **{"owner": devices.manager.id, "owner_name": "Thử Người", "tinh_trang": "tot"},
        "place": {"ten": "Phòng Kế toán"},
    }


def test_each_role_has_only_declared_rights(stack, devices):
    denied = call(stack, devices.staff, "POST", "phong", {"ma": "P9", "ten": "Phòng lạ"})
    untouched = call(stack, devices.staff, "PATCH", "thiet_bi?select=id", {"ten": "Đổi tên"})
    own = {"tom_tat": "Kẹt giấy", "thiet_bi": devices.printer, "phat_hien_luc": "2026-12-30T08:00Z"}
    report = add(stack, devices.staff, "bao_hong", **own)
    signed = call(stack, devices.staff, "POST", "bao_hong", own | {"owner": devices.other.id})

    assert refusal(denied)[:2] == (403, "42501")
    assert (untouched.status, json.loads(untouched.body)) == (200, [])
    assert refusal(signed)[:2] == (403, "42501")
    assert [row["id"] for row in rows(stack, devices.staff, "bao_hong")] == [report]
    assert rows(stack, devices.other, "bao_hong") == []
    assert report in [row["id"] for row in rows(stack, devices.manager, "bao_hong")]
    assert rows(stack, devices.nobody, "thiet_bi") == []


def test_broken_rule_is_named_in_error(stack, devices):
    device = {"ma": "TB-2", "ten": "Máy chiếu", "loai": "may_chieu"}

    def tried(**changes):
        return refusal(call(stack, devices.manager, "POST", "thiet_bi", device | changes))

    assert tried(ma="TB-1") == (409, "23505", ["thiet_bi_ma_unique"])
    assert tried(loai="tu_lanh") == (400, "23514", ["thiet_bi_loai_choice"])
    assert tried(gia=-1) == (400, "23514", ["thiet_bi_gia_range"])
    assert tried(ten=" Máy chiếu") == (400, "23514", ["thiet_bi_ten_text"])
    assert tried(phong=999_999) == (409, "23503", ["thiet_bi_phong_ref"])
    assert tried(ten=None)[:2] == (400, "23502")
    used = devices.rooms["Phòng Kế toán"]
    assert refusal(call(stack, devices.manager, "DELETE", f"phong?id=eq.{used}")) == (
        409,
        "23503",
        ["thiet_bi_phong_ref"],
    )


def test_every_change_of_row_reaches_audit_log(stack, devices):
    room = add(stack, devices.manager, "phong", ma="P8", ten="Phòng tạm")
    first = rows(stack, devices.manager, "phong", id=f"eq.{room}")[0]["updated_at"]
    call(stack, devices.manager, "PATCH", f"phong?id=eq.{room}", {"tang": 2})
    second = rows(stack, devices.manager, "phong", id=f"eq.{room}")[0]["updated_at"]
    call(stack, devices.manager, "DELETE", f"phong?id=eq.{room}")

    assert second > first
    assert stack.sql(
        "SELECT operation, actor FROM core.audit_log WHERE table_schema = 'thiet_bi' "
        f"AND table_name = 'phong' AND coalesce(new_row, old_row) ->> 'id' = '{room}' ORDER BY id"
    ) == [[operation, devices.manager.id] for operation in ("INSERT", "UPDATE", "DELETE")]


def test_new_model_keeps_old_data(stack, devices):
    manifest = devices.folder / "saigonos-app.json"
    first = json.loads(manifest.read_text(encoding="utf-8"))
    second = json.loads(json.dumps(first)) | {
        "version": "0.2.0",
        "search": [{"table": "thiet_bi", "columns": ["ten"]}],
    }
    fields = [field for field in second["entities"][0]["fields"] if field["name"] != "ghi_chu"]
    count = {"name": "so_luong", "title": "Số lượng", "type": "integer", "required": True}
    second["entities"][0]["fields"] = [*fields, count | {"min": 1, "default": 1}]
    manifest.write_text(json.dumps(second), encoding="utf-8")
    path = f"thiet_bi?id=eq.{devices.printer}"
    changes = [
        "Thêm trường Số lượng (so_luong) vào bảng Thiết bị.",
        "Bỏ trường Ghi chú (ghi_chu) khỏi bảng Thiết bị, dữ liệu đã nhập được giữ lại.",
    ]

    plan = install(stack, devices.folder, "--check")
    before = rows(stack, devices.manager, "thiet_bi", select="ghi_chu")
    output = install(stack, devices.folder)

    assert plan.splitlines()[-4:] == [
        "Kế hoạch cài đặt:",
        "- Đổi từ phiên bản 0.1.0 sang 0.2.0.",
        *(f"- {change}" for change in changes),
    ]
    assert before == [{"ghi_chu": "Còn bảo hành"}]
    assert all(f"{change}\n" in output for change in changes)
    deadline = time.monotonic() + 30
    while (seen := call(stack, devices.manager, "GET", f"{path}&select=ma,so_luong")).status != 200:
        assert time.monotonic() < deadline, seen.body
        time.sleep(0.5)
    assert json.loads(seen.body) == [{"ma": "TB-1", "so_luong": 1}]
    hidden = call(stack, devices.manager, "GET", f"{path}&select=ghi_chu")
    assert refusal(hidden)[:2] == (403, "42501")
    assert stack.sql("SELECT ghi_chu FROM thiet_bi.thiet_bi") == [["Còn bảo hành"]]
    [found] = rows(stack, devices.manager, "rpc/search_thiet_bi", q="may in")
    assert (found["ma"], found["so_luong"], found["ghi_chu"]) == ("TB-1", 1, None)

    back = json.dumps(first | {"version": "0.3.0", "search": second["search"]})
    manifest.write_text(back, encoding="utf-8")
    assert "Đã cập nhật tìm kiếm của bảng thiet_bi.\n" in install(stack, devices.folder)

    assert rows(stack, devices.manager, "thiet_bi", select="ghi_chu") == before
    deadline = time.monotonic() + 30
    while rows(stack, devices.manager, "rpc/search_thiet_bi", q="may in")[0]["ghi_chu"] is None:
        assert time.monotonic() < deadline, "Tìm kiếm chưa thấy trường vừa hiện lại"
        time.sleep(0.5)


def test_sql_file_builds_on_tables_of_model(stack, devices):
    manifest = devices.folder / "saigonos-app.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    (devices.folder / "database").mkdir()
    (devices.folder / "database" / "0001_so_thiet_bi.sql").write_text(VIEW, encoding="utf-8")
    manifest.write_text(json.dumps(data | {"database": "database"}), encoding="utf-8")

    assert "Đã chạy file 0001_so_thiet_bi.sql.\n" in install(stack, devices.folder)

    deadline = time.monotonic() + 30
    while (seen := call(stack, devices.staff, "GET", "so_thiet_bi?so_luong=gt.0")).status != 200:
        assert time.monotonic() < deadline, seen.body
        time.sleep(0.5)
    assert json.loads(seen.body) == [{"ten": "Phòng Kế toán", "so_luong": 1}]


def test_change_that_loses_data_stops_before_anything_happens(stack, devices):
    manifest = devices.folder / "saigonos-app.json"
    kept = manifest.read_text(encoding="utf-8")
    broken = json.loads(kept)
    broken["entities"][0]["fields"][1] |= {"type": "integer"}
    broken["entities"][0]["label"] = "ma"
    manifest.write_text(json.dumps(broken), encoding="utf-8")

    check = stack.saigonos("apply", "--check", str(devices.folder))
    result = stack.saigonos("apply", str(devices.folder))
    manifest.write_text(kept, encoding="utf-8")

    reason = "Trường Tên thiết bị của bảng Thiết bị đang có kiểu text, không đổi được sang integer."
    assert (check.returncode, result.returncode) == (1, 1)
    assert reason in check.stdout
    assert reason in result.stdout
    assert rows(stack, devices.manager, "thiet_bi", select="ten") == [{"ten": "Máy in Ánh Dương"}]
