# SPDX-License-Identifier: Apache-2.0
import json
import re
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from app_api import AppApi, install, refusal

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "thiet-bi"
APP = "thiet-bi"
MANAGER = "thiet-bi.quan-ly"
STAFF = "thiet-bi.nhan-vien"
PLACES = ["Phòng Đào tạo", "Phòng Dự án", "Phòng Kế toán", "Phòng Ăn"]
IN_ORDER = ["Phòng Ăn", "Phòng Dự án", "Phòng Đào tạo", "Phòng Kế toán"]
VIEW = """
CREATE VIEW so_thiet_bi WITH (security_invoker = true) AS
SELECT phong.ten, count(thiet_bi.id) AS so_luong
FROM phong LEFT JOIN thiet_bi ON thiet_bi.phong = phong.id
GROUP BY phong.ten;
GRANT SELECT ON so_thiet_bi TO thiet_bi_user;
"""


@pytest.fixture(scope="module")
def devices(stack, tmp_path_factory):
    folder = tmp_path_factory.mktemp("mo-hinh") / APP
    shutil.copytree(EXAMPLE, folder)
    output = install(stack, folder)
    people = SimpleNamespace(
        api=AppApi(stack, APP),
        folder=folder,
        output=output,
        manager=stack.new_user(role=MANAGER),
        staff=stack.new_user(role=STAFF),
        other=stack.new_user(role=STAFF),
        nobody=stack.new_user(),
    )
    people.api.wait(people.manager, "phong")
    people.rooms = {
        name: people.api.add(people.manager, "phong", ma=f"P{index}", ten=name)
        for index, name in enumerate(PLACES)
    }
    people.printer = people.api.add(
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
    found = devices.api.rows(
        devices.staff, "thiet_bi", search_text="ilike.*may in anh*", select="ma"
    )
    places = devices.api.rows(devices.staff, "phong", order="ten", select="ten")

    assert found == [{"ma": "TB-1"}]
    assert [place["ten"] for place in places] == IN_ORDER


def test_row_shows_who_made_it_and_the_row_it_points_to(stack, devices):
    [row] = devices.api.rows(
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
    denied = devices.api.call(devices.staff, "POST", "phong", {"ma": "P9", "ten": "Phòng lạ"})
    untouched = devices.api.call(devices.staff, "PATCH", "thiet_bi?select=id", {"ten": "Đổi tên"})
    own = {"tom_tat": "Kẹt giấy", "thiet_bi": devices.printer, "phat_hien_luc": "2026-12-30T08:00Z"}
    report = devices.api.add(devices.staff, "bao_hong", **own)
    signed = devices.api.call(devices.staff, "POST", "bao_hong", own | {"owner": devices.other.id})

    assert refusal(denied)[:2] == (403, "42501")
    assert (untouched.status, json.loads(untouched.body)) == (200, [])
    assert refusal(signed)[:2] == (403, "42501")
    assert [row["id"] for row in devices.api.rows(devices.staff, "bao_hong")] == [report]
    assert devices.api.rows(devices.other, "bao_hong") == []
    assert report in [row["id"] for row in devices.api.rows(devices.manager, "bao_hong")]
    assert devices.api.rows(devices.nobody, "thiet_bi") == []


def test_broken_rule_is_named_in_error(stack, devices):
    device = {"ma": "TB-2", "ten": "Máy chiếu", "loai": "may_chieu"}

    def tried(**changes):
        return refusal(devices.api.call(devices.manager, "POST", "thiet_bi", device | changes))

    assert tried(ma="TB-1") == (409, "23505", ["thiet_bi_ma_unique"])
    assert tried(loai="tu_lanh") == (400, "23514", ["thiet_bi_loai_choice"])
    assert tried(gia=-1) == (400, "23514", ["thiet_bi_gia_range"])
    assert tried(ten=" Máy chiếu") == (400, "23514", ["thiet_bi_ten_text"])
    assert tried(phong=999_999) == (409, "23503", ["thiet_bi_phong_ref"])
    assert tried(ten=None)[:2] == (400, "23502")
    used = devices.rooms["Phòng Kế toán"]
    assert refusal(devices.api.call(devices.manager, "DELETE", f"phong?id=eq.{used}")) == (
        409,
        "23503",
        ["thiet_bi_phong_ref"],
    )


def test_every_change_of_row_reaches_audit_log(stack, devices):
    room = devices.api.add(devices.manager, "phong", ma="P8", ten="Phòng tạm")
    first = devices.api.rows(devices.manager, "phong", id=f"eq.{room}")[0]["updated_at"]
    devices.api.call(devices.manager, "PATCH", f"phong?id=eq.{room}", {"tang": 2})
    second = devices.api.rows(devices.manager, "phong", id=f"eq.{room}")[0]["updated_at"]
    devices.api.call(devices.manager, "DELETE", f"phong?id=eq.{room}")

    assert second > first
    assert stack.sql(
        "SELECT operation, actor FROM core.audit_log WHERE table_schema = 'thiet_bi' "
        f"AND table_name = 'phong' AND coalesce(new_row, old_row) ->> 'id' = '{room}' ORDER BY id"
    ) == [[operation, devices.manager.id] for operation in ("INSERT", "UPDATE", "DELETE")]


def test_import_finds_rows_by_their_unique_code(devices):
    api, manager = devices.api, devices.manager
    fan = {"ten": "Quạt trần", "loai": "khac"}
    items = [{"key": f"QT-{index}", "data": fan | {"ma": f"QT-{index}"}} for index in (1, 2)]

    def send(user, given):
        reply = api.call(user, "POST", "rpc/import_thiet_bi", {"key": "ma", "items": given})
        return [item.get("done") or item["code"] for item in json.loads(reply.body)]

    assert send(manager, items) == ["added", "added"]
    assert send(manager, [items[0], {"key": "QT-2", "data": {"gia": 500}}]) == ["same", "changed"]
    [row] = api.rows(manager, "thiet_bi", ma="eq.QT-2", select="ten,gia")
    assert row == {"ten": "Quạt trần", "gia": 500}
    assert api.call(manager, "DELETE", "thiet_bi?ma=like.QT-*&select=id").status == 200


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
    before = devices.api.rows(devices.manager, "thiet_bi", select="ghi_chu")
    output = install(stack, devices.folder)

    assert plan.splitlines()[-4:] == [
        "Kế hoạch cài đặt:",
        "- Đổi từ phiên bản 0.1.0 sang 0.2.0.",
        *(f"- {change}" for change in changes),
    ]
    assert before == [{"ghi_chu": "Còn bảo hành"}]
    assert all(f"{change}\n" in output for change in changes)
    seen = devices.api.wait(devices.manager, f"{path}&select=ma,so_luong")
    assert seen == [{"ma": "TB-1", "so_luong": 1}]
    hidden = devices.api.call(devices.manager, "GET", f"{path}&select=ghi_chu")
    assert refusal(hidden)[:2] == (403, "42501")
    assert stack.sql("SELECT ghi_chu FROM thiet_bi.thiet_bi") == [["Còn bảo hành"]]
    [found] = devices.api.rows(devices.manager, "rpc/search_thiet_bi", q="may in")
    assert (found["ma"], found["so_luong"], found["ghi_chu"]) == ("TB-1", 1, None)

    back = json.dumps(first | {"version": "0.3.0", "search": second["search"]})
    manifest.write_text(back, encoding="utf-8")
    assert "Đã cập nhật tìm kiếm của bảng thiet_bi.\n" in install(stack, devices.folder)

    assert devices.api.rows(devices.manager, "thiet_bi", select="ghi_chu") == before
    deadline = time.monotonic() + 30
    while (
        devices.api.rows(devices.manager, "rpc/search_thiet_bi", q="may in")[0]["ghi_chu"] is None
    ):
        assert time.monotonic() < deadline, "Tìm kiếm chưa thấy trường vừa hiện lại"
        time.sleep(0.5)


def test_sql_file_builds_on_tables_of_model(stack, devices):
    manifest = devices.folder / "saigonos-app.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    (devices.folder / "database").mkdir()
    (devices.folder / "database" / "0001_so_thiet_bi.sql").write_text(VIEW, encoding="utf-8")
    manifest.write_text(json.dumps(data | {"database": "database"}), encoding="utf-8")

    assert "Đã chạy file 0001_so_thiet_bi.sql.\n" in install(stack, devices.folder)

    seen = devices.api.wait(devices.staff, "so_thiet_bi?so_luong=gt.0")
    assert seen == [{"ten": "Phòng Kế toán", "so_luong": 1}]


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
    assert devices.api.rows(devices.manager, "thiet_bi", select="ten") == [
        {"ten": "Máy in Ánh Dương"}
    ]


def test_link_to_one_row_becomes_link_to_many(stack, devices):
    api, manager, printer = devices.api, devices.manager, devices.printer
    manifest = devices.folder / "saigonos-app.json"
    kept = json.loads(manifest.read_text(encoding="utf-8"))
    values = {"tom_tat": "Kẹt giấy", "phat_hien_luc": "2026-12-30T08:15:00+07:00"}
    report, other = (api.add(manager, "bao_hong", thiet_bi=printer, **values) for _ in "ab")
    api.call(manager, "DELETE", f"bao_hong?id=eq.{other}&select=id")

    def saved(version, many):
        data = json.loads(json.dumps(kept)) | {"version": version}
        [link] = [item for item in data["entities"][2]["fields"] if item["name"] == "thiet_bi"]
        link["many"] = many
        manifest.write_text(json.dumps(data), encoding="utf-8")
        return stack.saigonos("apply", str(devices.folder))

    assert saved("0.4.0", True).returncode == 0
    path = f"bao_hong?id=eq.{report}&thiet_bi=cs.{{{printer}}}&select=id,thiet_bi"
    assert api.wait(manager, path) == [{"id": report, "thiet_bi": [printer]}]
    returned = api.call(manager, "POST", "rpc/restore_bao_hong", {"item": other})
    assert returned.status == 200, returned.body
    assert api.row(manager, "bao_hong", other, select="thiet_bi") == {"thiet_bi": [printer]}
    gone = api.call(manager, "DELETE", f"thiet_bi?id=eq.{printer}&select=id")
    assert refusal(gone) == (409, "23503", ["bao_hong_thiet_bi_ref"])
    lost = api.call(manager, "PATCH", f"bao_hong?id=eq.{report}", {"thiet_bi": [printer, 999_999]})
    assert refusal(lost) == (409, "23503", ["bao_hong_thiet_bi_ref"])
    back = saved("0.5.0", False)
    assert back.returncode == 1
    assert "đang chọn nhiều dòng nên không đổi lại được thành một dòng" in back.stdout
