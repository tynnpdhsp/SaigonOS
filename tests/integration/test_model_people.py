# SPDX-License-Identifier: Apache-2.0
import json
import secrets
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from app_api import AppApi, install, named, refresh, refusal

pytestmark = pytest.mark.integration

SOURCE = Path(__file__).parent / "apps" / "don-nghi"
APP = "don-nghi"
STAFF, HEAD, HR = (f"{APP}.{role}" for role in ("nhan-vien", "truong-phong", "nhan-su"))
TAKEN = "Bạn đã có đơn nghỉ trong khoảng ngày này."
NO_DAYS = "Đơn này vượt quá số ngày phép còn lại trong năm."
NOT_EDITOR = "Vai trò của bạn không được nhập hoặc sửa trường Đã duyệt."


def group_with(stack, role):
    name = f"nhom-{secrets.token_hex(4)}"
    created = stack.admin("POST", "/groups", {"name": name})
    group = created.headers["Location"].rsplit("/", 1)[1]
    child = stack.admin("POST", f"/groups/{group}/children", {"name": f"{name}-con"})
    found = json.loads(stack.admin("GET", f"/roles/{role}").body)
    stack.admin("POST", f"/groups/{group}/role-mappings/realm", [found])
    return json.loads(child.body)["id"]


@pytest.fixture(scope="module")
def office(stack, tmp_path_factory):
    folder = tmp_path_factory.mktemp("don-nghi") / APP
    shutil.copytree(SOURCE, folder)
    install(stack, folder)
    api = AppApi(stack, APP)
    office = SimpleNamespace(
        api=api,
        folder=folder,
        anh=named(stack, stack.new_user("KT", STAFF), "Minh Anh", "Trần"),
        dat=named(stack, stack.new_user("KT", STAFF), "Quốc Đạt", "Lê"),
        ha=named(stack, stack.new_user("HC", STAFF), "Thu Hà", "Phạm"),
        head=named(stack, stack.new_user("KT", HEAD), "Gia Bảo", "Đỗ"),
        other_head=named(stack, stack.new_user("HC", HEAD), "Hoài Nam", "Vũ"),
        hr=named(stack, stack.new_user("NS", HR), "Khánh Linh", "Bùi"),
        nobody=stack.new_user("KT"),
    )
    member = named(stack, stack.new_user("KT"), "Đăng Khoa", "Hồ")
    group = group_with(stack, HEAD)
    assert stack.admin("PUT", f"/users/{member.id}/groups/{group}").status == 204
    office.member = member
    refresh(stack)
    api.wait(office.hr, "phep_nam")
    yield office
    removed = stack.saigonos("remove", APP, "--purge", "--yes")
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert stack.sql("SELECT count(*) FROM core.file_links") == [["0"]]


def request(office, user, start, end, **values):
    data = {"ly_do": "Việc gia đình", "tu_ngay": start, "den_ngay": end}
    return office.api.add(user, "don", **(data | {"nguoi_duyet": office.head.id} | values))


def names(office, user, field, typed=""):
    found = office.api.call(user, "GET", f"rpc/people_don_{field}?q={typed}")
    assert found.status == 200, found.body
    return [person["full_name"] for person in json.loads(found.body)]


def test_people_to_choose_come_from_roles_of_the_app(office):
    heads = ["Đỗ Gia Bảo", "Hồ Đăng Khoa", "Vũ Hoài Nam"]

    assert names(office, office.anh, "nguoi_duyet") == heads
    assert names(office, office.anh, "nguoi_duyet", "gia%20do") == ["Đỗ Gia Bảo"]
    assert "Lê Quốc Đạt" in names(office, office.anh, "ban_giao")
    assert names(office, office.nobody, "ban_giao") == []


def test_chosen_person_is_kept_with_name_and_must_hold_the_role(office):
    row = request(office, office.anh, "2027-01-04", "2027-01-05", ban_giao=office.dat.id)

    found = office.api.row(office.anh, "don", row)
    assert (found["ban_giao_name"], found["nguoi_duyet_name"]) == ("Lê Quốc Đạt", "Đỗ Gia Bảo")
    assert found["tom_tat"] == "Trần Minh Anh nghỉ từ 04/01/2027, Đỗ Gia Bảo duyệt"
    path = f"don?id=eq.{row}"
    for person in (office.dat.id, office.nobody.id, "khong-co"):
        reply = office.api.call(office.anh, "PATCH", path, {"nguoi_duyet": person})
        assert refusal(reply) == (409, "23503", ["don_nguoi_duyet_ref"])
    written = office.api.call(office.anh, "PATCH", path, {"ban_giao_name": "Ai đó"})
    assert refusal(written)[:2] == (403, "42501")


def test_head_sees_only_requests_of_own_unit(office):
    mine = request(office, office.dat, "2027-02-01", "2027-02-02")
    theirs = request(
        office, office.ha, "2027-02-01", "2027-02-02", nguoi_duyet=office.other_head.id
    )

    def seen(user):
        return {row["id"] for row in office.api.rows(user, "don", select="id")}

    assert mine in seen(office.head)
    assert theirs not in seen(office.head)
    assert theirs in seen(office.other_head)
    assert {mine, theirs} <= seen(office.hr)
    assert mine not in seen(office.anh)
    assert seen(office.nobody) == set()


def test_person_named_in_row_reads_it_without_changing_it(office):
    row = request(office, office.dat, "2027-03-01", "2027-03-01", ban_giao=office.ha.id)

    assert office.api.row(office.ha, "don", row)["ly_do"] == "Việc gia đình"
    changed = office.api.call(office.ha, "PATCH", f"don?id=eq.{row}&select=id", {"ly_do": "Sửa"})
    assert json.loads(changed.body) == []


def test_only_editors_change_the_field(office):
    row = request(office, office.anh, "2027-04-01", "2027-04-01")
    path = f"don?id=eq.{row}"

    assert office.api.refused(office.anh, "PATCH", path, {"da_duyet": True}) == (403, NOT_EDITOR)
    body = {"ly_do": "Tự duyệt", "tu_ngay": "2027-04-02", "den_ngay": "2027-04-02"}
    body |= {"nguoi_duyet": office.head.id, "da_duyet": True}
    assert office.api.refused(office.anh, "POST", "don", body) == (403, NOT_EDITOR)
    office.api.change(office.anh, "don", row, ly_do="Vẫn sửa được lý do")
    office.api.change(office.head, "don", row, da_duyet=True)
    assert office.api.row(office.anh, "don", row)["da_duyet"] is True


def test_rules_may_use_the_person_who_made_the_row(office):
    request(office, office.anh, "2027-05-03", "2027-05-05")
    body = {"ly_do": "Lần nữa", "tu_ngay": "2027-05-05", "den_ngay": "2027-05-06"}
    body |= {"nguoi_duyet": office.head.id}

    assert office.api.refused(office.anh, "POST", "don", body) == (400, TAKEN)
    request(office, office.dat, "2027-05-05", "2027-05-06")


def test_days_taken_follow_person_and_year(office):
    api = office.api
    early = request(office, office.ha, "2028-01-03", "2028-01-04")
    api.change(office.other_head, "don", early, da_duyet=True)
    left = api.add(office.hr, "phep_nam", nguoi=office.ha.id, nam=2028, duoc_nghi=5)
    first = api.row(office.ha, "phep_nam", left)
    more = request(office, office.ha, "2028-02-01", "2028-02-02")
    other_year = request(office, office.ha, "2029-01-01", "2029-01-02")
    long = request(office, office.ha, "2028-06-01", "2028-06-02")
    for row in (more, other_year):
        api.change(office.other_head, "don", row, da_duyet=True)

    second = api.row(office.ha, "phep_nam", left)
    assert [(row["da_nghi"], row["con_lai"]) for row in (first, second)] == [(2, 3), (4, 1)]
    assert first["nguoi_name"] == "Phạm Thu Hà"
    path = f"don?id=eq.{long}"
    assert api.refused(office.other_head, "PATCH", path, {"da_duyet": True}) == (400, NO_DAYS)
    api.call(office.ha, "DELETE", f"don?id=eq.{more}")
    assert api.row(office.ha, "phep_nam", left)["da_nghi"] == 2
    twin = {"nguoi": office.ha.id, "nam": 2028}
    assert api.refused(office.hr, "POST", "phep_nam", twin)[0] == 409


def wait_scanned(office, user, file, timeout=90):
    deadline = time.monotonic() + timeout
    while (reply := office.api.link_of(user, file)).status == 409:
        assert time.monotonic() < deadline, reply.body
        time.sleep(0.5)
    return reply


def test_file_follows_the_row_it_is_attached_to(stack, office):
    file, extra = (office.api.upload(office.anh) for _ in range(2))
    row = request(office, office.anh, "2027-07-01", "2027-07-01", giay_to=[{"id": file}, extra])

    kept = office.api.row(office.anh, "don", row)["giay_to"]
    assert [(item["id"], item["name"], item["type"], item["size"]) for item in kept] == [
        (item, "giay-kham.png", "image/png", 196) for item in (file, extra)
    ]
    assert wait_scanned(office, office.anh, file).status == 200
    assert office.api.link_of(office.head, file).status == 200
    assert office.api.link_of(office.hr, file).status == 200
    for stranger in (office.dat, office.other_head, office.nobody):
        assert office.api.link_of(stranger, file).status == 404
    office.api.change(office.anh, "don", row, giay_to=[file])
    assert office.api.link_of(office.anh, extra).status == 404
    files = f"SELECT count(*) FROM core.files WHERE id IN ('{file}', '{extra}')"
    office.api.call(office.anh, "DELETE", f"don?id=eq.{row}")
    assert office.api.link_of(office.head, file).status == 404
    assert stack.sql(files) == [["1"]]
    back = office.api.call(office.anh, "POST", "rpc/restore_don", {"item": row})
    assert (back.status, office.api.link_of(office.head, file).status) == (200, 200)

    office.api.call(office.anh, "DELETE", f"don?id=eq.{row}")
    stack.sql("UPDATE core.deleted_rows SET deleted_at = now() - interval '31 days'")
    assert office.api.rows(office.anh, "rpc/deleted_don") == []
    late = office.api.call(office.anh, "POST", "rpc/restore_don", {"item": row})
    assert late.status == 404
    stack.sql("SELECT core.drop_deleted_rows()")
    assert stack.sql(f"{files} UNION ALL SELECT count(*) FROM core.deleted_rows") == [["0"], ["0"]]


def test_only_own_finished_files_are_attached_and_only_as_many_as_allowed(office):
    first, second, foreign = (
        office.api.upload(user) for user in (office.anh, office.anh, office.dat)
    )
    row = request(office, office.anh, "2027-08-02", "2027-08-02", anh=[first])
    path = f"don?id=eq.{row}"
    gone = "File chưa tải lên xong hoặc không còn nữa. Hãy chọn lại file."

    assert office.api.refused(office.anh, "PATCH", path, {"giay_to": [foreign]}) == (409, gone)
    assert office.api.refused(office.anh, "PATCH", path, {"giay_to": [first]}) == (409, gone)
    both = office.api.call(office.anh, "PATCH", path, {"anh": [first, second]})
    assert refusal(both) == (400, "23514", ["don_anh_files"])


def test_history_shows_who_changed_what_to_those_who_see_the_row(office):
    row = request(office, office.anh, "2027-09-06", "2027-09-06")
    office.api.change(office.anh, "don", row, ly_do="Khám bệnh", ban_giao=office.dat.id)
    office.api.change(office.head, "don", row, da_duyet=True)

    def history(user):
        return json.loads(office.api.call(user, "GET", f"rpc/history_don?item={row}").body)

    assert [(item["actor"], item["operation"], item["changes"]) for item in history(office.hr)] == [
        ("Đỗ Gia Bảo", "UPDATE", {"da_duyet": [False, True]}),
        (
            "Trần Minh Anh",
            "UPDATE",
            {"ly_do": ["Việc gia đình", "Khám bệnh"], "ban_giao_name": [None, "Lê Quốc Đạt"]},
        ),
        ("Trần Minh Anh", "INSERT", None),
    ]
    assert history(office.other_head) == []


def test_restored_row_keeps_its_whole_history(office):
    row = request(office, office.anh, "2027-09-20", "2027-09-20", ly_do="Đi học")
    office.api.change(office.anh, "don", row, ly_do="Đi thi")
    office.api.call(office.anh, "DELETE", f"don?id=eq.{row}")
    assert office.api.call(office.anh, "POST", "rpc/restore_don", {"item": row}).status == 200

    found = json.loads(office.api.call(office.hr, "GET", f"rpc/history_don?item={row}").body)
    assert [item["operation"] for item in found] == ["RESTORE", "DELETE", "UPDATE", "INSERT"]


def test_person_who_left_stays_on_old_rows_but_is_no_longer_offered(stack, office):
    leaver = named(stack, stack.new_user("KT", STAFF), "Thanh Tâm", "Ngô")
    refresh(stack)
    row = request(office, office.anh, "2027-10-04", "2027-10-04", ban_giao=leaver.id)
    assert stack.admin("DELETE", f"/users/{leaver.id}").status == 204
    refresh(stack)

    assert "Ngô Thanh Tâm" not in names(office, office.anh, "ban_giao")
    office.api.change(office.anh, "don", row, ly_do="Vẫn sửa được đơn cũ")
    assert office.api.row(office.anh, "don", row)["ban_giao_name"] == "Ngô Thanh Tâm"


def test_table_of_older_core_learns_unit_of_its_owners(stack, office):
    row = request(office, office.ha, "2027-11-01", "2027-11-01", nguoi_duyet=office.other_head.id)
    stack.sql(
        "ALTER TABLE don_nghi.don DROP COLUMN owner_unit CASCADE; UPDATE core.app_models "
        "SET entities = (SELECT jsonb_agg(item #- '{programs,owner_unit}' #- '{programs,rights}') "
        "FROM jsonb_array_elements(entities) AS item) WHERE app = 'don-nghi'"
    )

    install(stack, office.folder)

    office.api.wait(office.hr, "don?select=owner_unit&limit=1")
    assert office.api.row(office.other_head, "don", row, select="id,owner_unit") == {
        "id": row,
        "owner_unit": "HC",
    }


def test_field_for_one_person_takes_many_people_later(stack, office):
    row = request(office, office.anh, "2027-12-01", "2027-12-01", ban_giao=office.dat.id)
    gone = request(office, office.anh, "2027-12-06", "2027-12-06", ban_giao=office.dat.id)
    office.api.call(office.anh, "DELETE", f"don?id=eq.{gone}")
    manifest = office.folder / "saigonos-app.json"
    data = json.loads(manifest.read_text(encoding="utf-8")) | {"version": "9.0.0"}
    [field] = [item for item in data["entities"][0]["fields"] if item["name"] == "ban_giao"]
    field["many"] = True
    manifest.write_text(json.dumps(data), encoding="utf-8")

    install(stack, office.folder)

    path = f"don?id=eq.{row}&ban_giao=cs.{{{office.dat.id}}}&select=ban_giao,ban_giao_name"
    kept = {"ban_giao": [office.dat.id], "ban_giao_name": "Lê Quốc Đạt"}
    assert office.api.wait(office.dat, path) == [kept]
    back = office.api.call(office.anh, "POST", "rpc/restore_don", {"item": gone})
    assert back.status == 200, back.body
    assert office.api.row(office.anh, "don", gone, select="ban_giao,ban_giao_name") == kept
