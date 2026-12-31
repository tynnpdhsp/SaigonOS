# SPDX-License-Identifier: Apache-2.0
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from app_api import AppApi, install, refresh, refusal

pytestmark = pytest.mark.integration

SOURCE = Path(__file__).parent / "apps" / "nhan-su"
APP = "nhan-su"
CLERK, ACCOUNTANT, MANAGER = (f"{APP}.{role}" for role in ("van-thu", "ke-toan", "quan-ly"))
PAY, CARD, SIGNER = 23_456_789, "079202001234", "nguoi_ky_name"
SECRETS = ("23456789", CARD, "11728394", "987654", "31000000", "Phạm Thị Ký")
NOT_YOURS = "Vai trò của bạn không được nhập hoặc sửa trường Lương."


@pytest.fixture(scope="module")
def office(stack, tmp_path_factory):
    folder = tmp_path_factory.mktemp("nhan-su") / APP
    shutil.copytree(SOURCE, folder)
    install(stack, folder)
    clerk, accountant, manager = (
        stack.new_user(role=role) for role in (CLERK, ACCOUNTANT, MANAGER)
    )
    refresh(stack)
    api = AppApi(stack, APP)
    api.wait(clerk, "phong_view")
    office = SimpleNamespace(api=api, folder=folder, clerk=clerk, manager=manager)
    office.accountant = accountant
    office.room = api.add(clerk, "phong", ten="Kế hoạch")
    office.boss = api.add(clerk, "nhan_vien", ho_ten="Trần Văn Trưởng", phong=office.room)
    office.file = api.upload(clerk, "hop-dong.png")
    data = {"ho_ten": "Lê Thị Nhân", "phong": office.room, "cap_tren": office.boss}
    data |= {"luong": PAY, "can_cuoc": CARD, "hop_dong": [office.file]}
    data |= {"nguoi_ky": accountant.id}
    lines = [{"loai": "Đi lại", "so_tien": 987_654}, {"loai": "Điện thoại", "so_tien": 1}]
    office.worker = save(office, clerk, None, data, lines)
    office.wish = api.add(
        clerk, "de_nghi", ly_do="Đủ thời hạn", nhan_vien=office.worker, muc_moi=31_000_000
    )
    yield office
    removed = stack.saigonos("remove", APP, "--purge", "--yes")
    assert removed.returncode == 0, removed.stdout + removed.stderr


def sent(office, user, row, data, lines):
    seen = office.api.row(user, "nhan_vien", row, select="updated_at") if row else {}
    body = {"id": row, "seen": seen.get("updated_at"), "data": data, "lines": {"phu_cap": lines}}
    return office.api.call(user, "POST", "rpc/save_nhan_vien", body)


def save(office, user, row, data, lines):
    reply = sent(office, user, row, data, lines)
    assert reply.status == 200, reply.body
    return json.loads(reply.body)


def lines_of(office, user, row):
    query = {"parent": f"eq.{row}", "order": "position", "select": "id,loai,so_tien"}
    return [tuple(line.values()) for line in office.api.rows(user, "phu_cap_view", **query)]


READS = {
    "bang-goc": ("nhan_vien", 403),
    "mot-cot-cua-bang-goc": ("nhan_vien?select=luong", 403),
    "loc-tren-bang-goc": ("nhan_vien?select=id&luong=gt.1", 403),
    "sap-xep-tren-bang-goc": ("nhan_vien?select=id&order=luong", 403),
    "dem-theo-gia-tri-o-bang-goc": ("nhan_vien?select=id&can_cuoc=eq.079202001234", 403),
    "bang-con-goc": ("phu_cap?select=so_tien", 403),
    "ghep-tu-bang-khac-vao-bang-goc": (
        "phong?select=ten,nhan_vien!nhan_vien_phong_ref(luong)",
        403,
    ),
    "tong-o-bang-khac": ("phong?select=quy_luong", 403),
    "view": ("nhan_vien_view", 200),
    "view-cua-bang-con": ("phu_cap_view", 200),
    "view-cua-bang-co-quy-trinh": ("de_nghi_view", 200),
    "ghep-giua-hai-view": (
        "phong_view?select=*,nhan_vien_view!nhan_vien_phong_ref(*,phu_cap_view!phu_cap_parent_ref(*))",
        200,
    ),
    "tim-kiem": (f"rpc/search_nhan_vien?q={quote('Lê Thị Nhân')}", 200),
    "lich-su": ("rpc/history_nhan_vien?item={worker}", 200),
    "viec-dang-cho": ("rpc/waiting_de_nghi", 200),
    "hanh-dong": ("rpc/turns_de_nghi?item={wish}", 200),
    "cac-buoc": ("rpc/steps_de_nghi?item={wish}", 200),
    "du-lieu-da-xoa": ("rpc/deleted_nhan_vien", 200),
}


@pytest.mark.parametrize("case", READS)
def test_no_read_shows_a_restricted_value(office, case):
    path, status = READS[case]

    reply = office.api.call(
        office.clerk, "GET", path.format(worker=office.worker, wish=office.wish)
    )

    assert reply.status == status, reply.body
    assert not [secret for secret in SECRETS if secret in reply.body.decode()], reply.body


FILTERS = {
    "lon-hon": ("nhan_vien_view", "luong=gt.1"),
    "bang-dung-gia-tri": ("nhan_vien_view", f"can_cuoc=eq.{CARD}"),
    "co-gia-tri": ("nhan_vien_view", "luong=not.is.null"),
    "cong-thuc": ("nhan_vien_view", "thuong=gt.1"),
    "ho-ten-nguoi": ("nhan_vien_view", f"{SIGNER}=not.is.null"),
    "bang-con": ("phu_cap_view", "so_tien=gt.1"),
    "tong-cua-bang-khac": ("phong_view", "quy_luong=gt.1"),
    "ghep-roi-loc": (
        "phong_view",
        "nguoi.luong=gt.1&select=id,nguoi:nhan_vien_view!inner(id)",
    ),
}


@pytest.mark.parametrize("case", FILTERS)
def test_filters_treat_a_restricted_value_as_blank(office, case):
    path, limit = FILTERS[case]
    path = f"{path}{'&' if '?' in path else '?'}{limit}"
    allowed = office.manager if CARD in limit else office.accountant

    found = [
        json.loads(office.api.call(user, "GET", path).body) for user in (office.clerk, allowed)
    ]

    assert [len(rows) for rows in found] == [0, 1], found


def test_search_leaves_a_restricted_value_blank_for_everyone(office):
    path = f"rpc/search_nhan_vien?q={quote('Lê Thị Nhân')}"

    for user in (office.clerk, office.accountant):
        [row] = json.loads(office.api.call(user, "GET", path).body)
        assert (row["ho_ten"], row["luong"], row["can_cuoc"]) == ("Lê Thị Nhân", None, None)
        assert json.loads(office.api.call(user, "GET", f"{path}&luong=gt.1").body) == []


def test_figures_and_order_do_not_use_a_restricted_value(office):
    def figures(user, **ask):
        reply = office.api.call(user, "POST", "rpc/figures_nhan_vien", {"ask": ask})
        assert reply.status == 200, reply.body
        return json.loads(reply.body)

    asked = {"take": [{"take": "count"}, {"take": "sum", "field": "luong"}]}
    limited = asked | {"where": [{"field": "luong", "op": "gt", "value": 1}]}
    grouped = asked | {"by": [{"field": "luong"}]}
    assert figures(office.clerk, **asked) == [[2, None]]
    assert figures(office.clerk, **limited) == [[0, None]]
    assert figures(office.clerk, **grouped) == [[None, 2, None]]
    assert figures(office.accountant, **asked) == [[2, PAY]]
    for order in ("luong.asc", "luong.desc"):
        rows = office.api.rows(office.clerk, "nhan_vien_view", order=f"{order},id", select="id")
        assert rows == [{"id": office.boss}, {"id": office.worker}]


def test_each_role_sees_only_its_fields(office):
    names = "luong,can_cuoc,thuong,nguoi_ky_name,hop_dong"

    def seen(user):
        found = office.api.row(user, "nhan_vien_view", office.worker, select=names)
        return [None if value is None else str(value)[:12] for value in found.values()]

    assert seen(office.clerk) == [None] * 5
    assert seen(office.manager) == [str(PAY), CARD, None, None, None]
    pay, card, bonus, signer, files = seen(office.accountant)
    assert (pay, card, bonus, bool(signer), "id" in files) == (
        str(PAY),
        None,
        "11728394.5",
        True,
        True,
    )
    room = office.api.row(office.accountant, "phong_view", office.room)
    assert room["quy_luong"] == PAY
    [found] = office.api.rows(
        office.clerk,
        "nhan_vien_view",
        select="ho_ten,phong!nhan_vien_phong_ref(ten)",
        id=f"eq.{office.worker}",
    )
    assert found == {"ho_ten": "Lê Thị Nhân", "phong": {"ten": "Kế hoạch"}}


@pytest.mark.parametrize("guess", [PAY, PAY + 1, None])
def test_writing_never_tells_whether_a_guess_is_right(office, guess):
    row = f"nhan_vien?id=eq.{office.worker}"
    changed = office.api.refused(office.clerk, "PATCH", f"{row}&select=id", {"luong": guess})
    whole = sent(office, office.clerk, office.worker, {"luong": guess}, [])

    assert changed == (403, NOT_YOURS)
    assert (whole.status, json.loads(whole.body)["message"]) == changed
    items = [{"key": "NV-002", "data": {"luong": guess}}]
    body = {"key": "ma", "items": items}
    told = json.loads(office.api.call(office.clerk, "POST", "rpc/import_nhan_vien", body).body)
    refused = [{"code": "42501", "message": NOT_YOURS}]
    assert told == (refused if guess else [{"done": "same"}])
    for method, path in (("PATCH", row), ("POST", "nhan_vien")):
        reply = office.api.call(
            office.clerk, method, f"{path}?select=luong".replace("?id", "?id", 1), {"ho_ten": "Dò"}
        )
        assert reply.status in (400, 403), reply.body
    assert office.api.row(office.accountant, "nhan_vien_view", office.worker)["luong"] == PAY


def test_upsert_and_errors_do_not_tell_the_value(office):
    twin = {"ho_ten": "Trùng", "can_cuoc": CARD}
    reply = office.api.call(office.clerk, "POST", "nhan_vien?select=id", twin)
    assert refusal(reply) == (409, "23505", ["nhan_vien_can_cuoc_unique"])
    assert json.loads(reply.body)["details"] is None
    seen = office.api.row(office.clerk, "de_nghi_view", office.wish)["updated_at"]
    body = {"item": office.wish, "action": "gui", "seen": seen, "data": {"so_thang": 0}}
    wrong = office.api.call(office.clerk, "POST", "rpc/act_de_nghi", body)
    assert refusal(wrong) == (400, "23514", ["de_nghi_so_thang_range"])
    assert "31000000" not in wrong.body.decode()


def test_one_who_may_not_see_still_enters_and_edits_the_rest(office):
    api, clerk, accountant = office.api, office.clerk, office.accountant
    row = save(
        office,
        clerk,
        None,
        {"ho_ten": "Người mới", "luong": 5},
        [{"loai": "Ăn trưa", "so_tien": 7}],
    )
    [(first, _, hidden)] = lines_of(office, clerk, row)
    assert hidden is None

    lines = [{"loai": "Gửi xe", "so_tien": 9}, {"id": first, "loai": "Ăn ca"}]
    save(office, clerk, row, {"ho_ten": "Người đã sửa"}, lines)

    assert [line[1:] for line in lines_of(office, accountant, row)] == [("Gửi xe", 9), ("Ăn ca", 7)]
    kept = api.row(accountant, "nhan_vien_view", row)
    assert (kept["ho_ten"], kept["luong"]) == ("Người đã sửa", 5)
    bad = sent(office, clerk, row, {}, [{"id": first, "loai": "Ăn ca", "so_tien": 7}])
    assert bad.status == 403
    save(office, accountant, row, {"luong": 6}, [{"id": first, "loai": "Ăn ca", "so_tien": 8}])
    assert api.row(accountant, "nhan_vien_view", row)["luong"] == 6
    history = json.loads(api.call(accountant, "GET", f"rpc/history_nhan_vien?item={row}").body)
    assert history[0]["changes"] == {"luong": [5, 6], "thuong": [2.5, 3]}
    told = json.loads(api.call(clerk, "GET", f"rpc/history_nhan_vien?item={row}").body)
    assert [item["changes"] for item in told] == [{"ho_ten": ["Người mới", "Người đã sửa"]}, None]


def test_files_of_a_restricted_field_open_only_for_its_viewers(office):
    assert office.api.link_of(office.clerk, office.file).status in (200, 409)
    other = office.api.stack.new_user(role=CLERK)

    assert office.api.link_of(other, office.file).status == 404
    assert office.api.link_of(office.manager, office.file).status == 404
    assert office.api.link_of(office.accountant, office.file).status in (200, 409)


def test_restoring_brings_back_what_the_person_may_not_see(office, stack):
    data = {"ho_ten": "Xóa nhầm", "luong": 77, "can_cuoc": "111222333444"}
    row = save(office, office.clerk, None, data, [{"loai": "Đi lại", "so_tien": 88}])
    path = f"nhan_vien?id=eq.{row}&select=id"
    assert office.api.call(office.clerk, "DELETE", path).status == 200
    twin = office.api.add(office.clerk, "nhan_vien", ho_ten="Trùng", can_cuoc="111222333444")

    refused = office.api.call(office.clerk, "POST", "rpc/restore_nhan_vien", {"item": row})
    assert refusal(refused) == (409, "23505", ["nhan_vien_can_cuoc_unique"])
    assert json.loads(refused.body)["details"] is None
    office.api.call(office.clerk, "DELETE", f"nhan_vien?id=eq.{twin}&select=id")
    back = office.api.call(office.clerk, "POST", "rpc/restore_nhan_vien", {"item": row})

    assert back.status == 200, back.body
    assert office.api.row(office.accountant, "nhan_vien_view", row)["luong"] == 77
    assert [line[2] for line in lines_of(office, office.accountant, row)] == [88]
    assert office.api.row(office.manager, "nhan_vien_view", row)["can_cuoc"] == "111222333444"


def test_limits_change_with_the_app(office, stack):
    manifest = office.folder / "saigonos-app.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    room, worker, extra, wish = data["entities"]
    del room["fields"][1]["viewers"]
    [name] = [field for field in worker["fields"] if field["name"] == "ho_ten"]
    name["type"] = "long_text"
    data["search"] = []
    worker["fields"] = [field for field in worker["fields"] if field["name"] != "thuong"]
    for field in worker["fields"]:
        if field["name"] == "luong":
            del field["viewers"]
    extra["fields"][1].pop("viewers")
    extra["fields"][0]["viewers"] = [ACCOUNTANT]
    extra["label"] = "ghi_chu"
    extra["fields"].append({"name": "ghi_chu", "title": "Ghi chú"})
    wish["fields"][3].pop("viewers")
    manifest.write_text(json.dumps(data | {"version": "2.0.0"}), encoding="utf-8")

    install(stack, office.folder)

    api, clerk = office.api, office.clerk
    api.wait(clerk, "phong?select=quy_luong&limit=1")
    assert api.wait(clerk, "phu_cap_view?limit=1&select=loai,so_tien&so_tien=eq.987654") == [
        {"loai": None, "so_tien": 987_654}
    ]
    assert api.row(clerk, "de_nghi", office.wish)["muc_moi"] == 31_000_000
    seen = api.row(clerk, "nhan_vien_view", office.worker, select="ho_ten,luong,can_cuoc")
    assert seen == {"ho_ten": "Lê Thị Nhân", "luong": PAY, "can_cuoc": None}
    for gone in ("phong_view", "de_nghi_view", "nhan_vien_view?select=thuong"):
        assert api.call(clerk, "GET", gone).status in (400, 404)
