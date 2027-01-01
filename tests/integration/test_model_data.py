# SPDX-License-Identifier: Apache-2.0
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from app_api import AppApi, install, refusal, today_of

from saigonos_core.conditions import Condition, Subject, condition_sql
from saigonos_core.expressions import ZONE, Operand, formula_sql, quote, read_formula

pytestmark = pytest.mark.integration

SOURCE = Path(__file__).parent / "apps" / "mua-sam"
CASES = json.loads((Path(__file__).parents[1] / "formulas.json").read_text(encoding="utf-8"))
SQL_TYPES = {
    **{"number": "numeric", "text": "text", "date": "date", "datetime": "timestamptz"},
    **{"time": "time", "boolean": "boolean", "list": "text[]", "link": "bigint"},
    "person": "text",
}
APP = "mua-sam"
MANAGER = "mua-sam.quan-ly"
STAFF = "mua-sam.nhan-vien"
NO_LINES = "Đề nghị phải có ít nhất một dòng hàng."
NO_STOCK = "Số lượng đặt vượt quá số còn lại."
TOO_EARLY = "Ngày cần phải từ hôm nay trở đi."
TAKEN = "Phòng đã có người đặt trong khoảng giờ này."
STALE = "Dữ liệu này vừa được sửa hoặc xóa ở nơi khác. Hãy mở lại trang rồi làm lại."


@pytest.fixture(scope="module")
def shop(stack, tmp_path_factory):
    folder = tmp_path_factory.mktemp("mua-sam") / APP
    shutil.copytree(SOURCE, folder)
    output = install(stack, folder)
    api = AppApi(stack, APP)
    shop = SimpleNamespace(
        api=api,
        folder=folder,
        output=output,
        manager=stack.new_user(role=MANAGER),
        staff=stack.new_user(role=STAFF),
        other=stack.new_user(role=STAFF),
    )
    api.wait(shop.manager, "mat_hang")
    shop.paper = api.add(shop.manager, "mat_hang", ten="Giấy A4", don_gia=70_000)
    shop.printer = api.add(shop.manager, "mat_hang", ten="Máy in", don_gia=3_500_000, ton_dau=5)
    shop.room = api.add(shop.manager, "phong", ten="Phòng họp số 1", suc_chua=12)
    yield shop
    removed = stack.saigonos("remove", APP, "--purge", "--yes")
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert stack.sql("SELECT count(*) FROM core.app_counters") == [["0"]]


def sent(shop, user, data, lines, row=None):
    body = {
        "id": row and row["id"],
        "seen": row and row["updated_at"],
        "data": data,
        "lines": {"dong_hang": lines},
    }
    return shop.api.call(user, "POST", "rpc/save_de_nghi", body)


def save(shop, user, data, lines, row=None):
    reply = sent(shop, user, data, lines, row)
    assert reply.status == 200, reply.body
    return json.loads(reply.body)


def refused(reply):
    return reply.status, json.loads(reply.body)["message"]


def lines_of(shop, user, row, *names):
    query = {"parent": f"eq.{row}", "order": "position", "select": ",".join(names)}
    return [list(line.values()) for line in shop.api.rows(user, "dong_hang", **query)]


def column_of(values):
    def column(name):
        kind = SQL_TYPES[CASES["fields"][name]["kind"]]
        value = values.get(name)
        if value is None:
            return f"NULL::{kind}"
        if isinstance(value, list):
            return f"ARRAY[{', '.join(quote(item) for item in value)}]::{kind}"
        return f"{quote(str(value))}::{kind}"

    return column


def answers(stack, expressions):
    zone = f"SELECT core.system_timezone() AS {ZONE}"
    rows = " UNION ALL ".join(
        f"SELECT {index} AS place, to_jsonb({text}) AS result FROM ({zone}) AS clock"
        for index, text in enumerate(expressions)
    )
    query = f"SELECT jsonb_agg(result ORDER BY place) FROM ({rows}) AS found"
    return json.loads(stack.sql(query)[0][0])


def test_formulas_give_shared_results_in_postgresql(stack):
    operands = {
        name: Operand(field["kind"], tuple(field.get("titles", {}).items()))
        for name, field in CASES["fields"].items()
    }
    cases = CASES["formulas"]
    expressions = [
        formula_sql(
            read_formula(case["formula"], operands),
            column_of(case["values"]),
            case.get("decimals", 2),
        )
        for case in cases
    ]

    found = answers(stack, expressions)

    texts = [case["formula"] for case in cases]
    expected = [case["result"] for case in cases]
    assert list(zip(texts, found, strict=True)) == list(zip(texts, expected, strict=True))


def test_conditions_give_shared_results_in_postgresql(stack):
    subjects = {
        name: Subject(field["kind"], name, tuple(field.get("titles", {})))
        for name, field in CASES["fields"].items()
    }
    expressions, expected = [], []
    for case in CASES["conditions"]:
        condition = Condition.model_validate(case["condition"])
        for unknown in (False, True):
            column = column_of(case["values"])
            expressions.append(condition_sql(condition, subjects.get, column, unknown))
            expected.append(case.get("unknown", case["result"]) if unknown else case["result"])

    assert answers(stack, expressions) == expected


def test_plan_names_parts_and_second_install_changes_nothing(stack, shop):
    assert (
        "Thêm bảng con Dòng hàng (dong_hang) của bảng Đề nghị mua sắm, có 4 trường.\n"
        in shop.output
    )
    assert install(stack, shop.folder).endswith("Không có gì thay đổi.\n")


def test_request_is_saved_with_its_lines_and_totals(shop):
    lines = [{"mat_hang": shop.paper, "so_luong": 10}, {"mat_hang": shop.printer, "so_luong": 1}]

    first = save(shop, shop.staff, {"noi_dung": "Văn phòng phẩm quý I"}, lines)
    second = save(shop, shop.staff, {"noi_dung": "Giấy in"}, lines[:1])

    row = shop.api.row(shop.staff, "de_nghi", first)
    today = today_of(shop.api.stack)
    assert (row["so_dong"], row["tong_tien"], row["thue"]) == (2, 4_200_000, 420_000)
    assert row["ngay_can"] == today.isoformat()
    assert lines_of(shop, shop.staff, first, "so_luong", "don_gia", "thanh_tien") == [
        [10, 70_000, 700_000],
        [1, 3_500_000, 3_500_000],
    ]
    numbers = [
        int(shop.api.row(shop.staff, "de_nghi", item)["so"][-4:]) for item in (first, second)
    ]
    assert row["so"].startswith(f"DN-{today.year}-")
    assert numbers[1] == numbers[0] + 1


@pytest.mark.parametrize(
    ("table", "values"),
    [
        ("de_nghi", {"tong_tien": 1}),
        ("de_nghi", {"so": "DN-2026-9999"}),
        ("de_nghi", {"thue": 0}),
        ("dong_hang", {"thanh_tien": 1}),
        ("dong_hang", {"parent": 1}),
        ("mat_hang", {"da_dat": 0}),
    ],
    ids=["tong", "ma", "cong-thuc", "thanh-tien", "doi-phieu", "da-dat"],
)
def test_computed_values_cannot_be_written(shop, table, values):
    reply = shop.api.call(shop.manager, "PATCH", f"{table}?id=gt.0", values)

    assert refusal(reply)[:2] == (403, "42501")


def test_saving_changes_adds_and_removes_lines_in_one_go(shop):
    lines = [{"mat_hang": shop.paper, "so_luong": 1}, {"mat_hang": shop.paper, "so_luong": 2}]
    request = save(shop, shop.staff, {"noi_dung": "Giấy cho phòng họp"}, lines)
    before = shop.api.row(shop.staff, "de_nghi", request)
    [[one, _], [two, _]] = lines_of(shop, shop.staff, request, "id", "so_luong")
    fresh = [
        {"mat_hang": shop.paper, "so_luong": 7},
        {"id": two, "mat_hang": shop.paper, "so_luong": 5},
    ]

    save(shop, shop.staff, {"noi_dung": "Giấy cho hai phòng họp"}, fresh, before)

    after = shop.api.row(shop.staff, "de_nghi", request)
    assert (after["noi_dung"], after["tong_tien"]) == ("Giấy cho hai phòng họp", 840_000)
    [[new, first], [kept, second]] = lines_of(shop, shop.staff, request, "id", "so_luong")
    assert (first, second, kept) == (7, 5, two)
    assert new not in (one, two)
    assert after["so"] == before["so"]
    assert refused(sent(shop, shop.staff, {"noi_dung": "Cũ"}, fresh, before)) == (409, STALE)


def test_failed_line_keeps_whole_request_unchanged(shop):
    request = save(shop, shop.staff, {"noi_dung": "Máy in"}, [{"mat_hang": shop.paper}])
    before = shop.api.row(shop.staff, "de_nghi", request)
    wrong = [{"mat_hang": shop.printer, "so_luong": 99}]

    reply = sent(shop, shop.staff, {"noi_dung": "Rất nhiều máy in"}, wrong, before)

    assert refused(reply) == (400, NO_STOCK)
    assert shop.api.row(shop.staff, "de_nghi", request) == before
    assert refused(sent(shop, shop.staff, {"noi_dung": "Trống"}, [])) == (400, NO_LINES)


def test_lines_follow_rights_of_their_request(shop):
    request = save(shop, shop.staff, {"noi_dung": "Riêng của tôi"}, [{"mat_hang": shop.paper}])
    [[line]] = lines_of(shop, shop.staff, request, "id")
    path = f"dong_hang?id=eq.{line}"

    added = shop.api.call(
        shop.other, "POST", "dong_hang", {"parent": request, "mat_hang": shop.paper}
    )
    changed = shop.api.call(shop.other, "PATCH", path, {"so_luong": 9})
    removed = shop.api.call(shop.other, "DELETE", path)

    assert lines_of(shop, shop.other, request, "id") == []
    assert refusal(added)[:2] == (403, "42501")
    assert [json.loads(reply.body) for reply in (changed, removed)] == [[], []]
    assert lines_of(shop, shop.manager, request, "so_luong") == [[1]]


def test_total_stays_right_when_people_change_lines_at_once(shop):
    request = save(shop, shop.staff, {"noi_dung": "Nhiều người sửa"}, [{"mat_hang": shop.paper}])
    people = [shop.staff, shop.manager]
    for person in people:
        shop.api.token(person)

    def add(index):
        line = {"parent": request, "mat_hang": shop.paper, "so_luong": index + 1}
        return shop.api.call(people[index % 2], "POST", "dong_hang", line).status

    with ThreadPoolExecutor(8) as pool:
        statuses = list(pool.map(add, range(24)))

    row = shop.api.row(shop.staff, "de_nghi", request)
    assert statuses == [201] * 24
    assert (row["so_dong"], row["tong_tien"]) == (25, (1 + sum(range(1, 25))) * 70_000)


def test_price_is_kept_until_the_line_changes(shop):
    pen = shop.api.add(shop.manager, "mat_hang", ten="Bút bi", don_gia=5_000)
    request = save(shop, shop.staff, {"noi_dung": "Bút"}, [{"mat_hang": pen, "so_luong": 10}])

    shop.api.change(shop.manager, "mat_hang", pen, don_gia=8_000)
    shop.api.change(shop.staff, "de_nghi", request, noi_dung="Bút bi xanh")
    kept = shop.api.row(shop.staff, "de_nghi", request)["tong_tien"]
    [[line]] = lines_of(shop, shop.staff, request, "id")
    shop.api.change(shop.staff, "dong_hang", line, so_luong=20)

    assert kept == 50_000
    assert shop.api.row(shop.staff, "de_nghi", request)["tong_tien"] == 100_000


def test_stock_is_checked_for_everyone_at_once(shop):
    chair = shop.api.add(shop.manager, "mat_hang", ten="Ghế", don_gia=900_000, ton_dau=10)
    people = [shop.staff, shop.other]
    for person in people:
        shop.api.token(person)

    def order(index):
        line = [{"mat_hang": chair, "so_luong": 3}]
        return refused_or_none(sent(shop, people[index % 2], {"noi_dung": "Ghế"}, line))

    def refused_or_none(reply):
        return None if reply.status == 200 else refused(reply)

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(order, range(6)))

    row = shop.api.row(shop.manager, "mat_hang", chair)
    assert (row["da_dat"], row["con_lai"]) == (9, 1)
    assert sorted(results, key=str) == [(400, NO_STOCK)] * 3 + [None] * 3


def test_rule_looks_only_at_rows_whose_fields_change(stack, shop):
    request = save(shop, shop.staff, {"noi_dung": "Cũ rồi"}, [{"mat_hang": shop.paper}])
    stack.sql(
        "ALTER TABLE mua_sam.de_nghi DISABLE TRIGGER USER; "
        f"UPDATE mua_sam.de_nghi SET ngay_can = '2020-01-01' WHERE id = {request}; "
        "ALTER TABLE mua_sam.de_nghi ENABLE TRIGGER USER"
    )

    shop.api.change(shop.staff, "de_nghi", request, noi_dung="Cũ nhưng vẫn sửa được")

    earlier = {"ngay_can": "2021-01-01"}
    path = f"de_nghi?id=eq.{request}"
    assert shop.api.refused(shop.staff, "PATCH", path, earlier) == (400, TOO_EARLY)


def test_hidden_field_is_needed_only_when_shown(shop):
    request = save(shop, shop.staff, {"noi_dung": "Bị từ chối"}, [{"mat_hang": shop.paper}])
    path = f"de_nghi?id=eq.{request}"

    missing = shop.api.call(shop.manager, "PATCH", path, {"trang_thai": "tu_choi"})
    shop.api.change(shop.manager, "de_nghi", request, trang_thai="tu_choi", ly_do="Hết kinh phí")
    refused_row = shop.api.row(shop.staff, "de_nghi", request)
    shop.api.change(shop.manager, "de_nghi", request, trang_thai="duyet")

    assert refusal(missing)[:2] == (400, "23502")
    assert 'column "ly_do"' in json.loads(missing.body)["message"]
    assert refused_row["ly_do"] == "Hết kinh phí"
    assert shop.api.row(shop.staff, "de_nghi", request)["ly_do"] is None


@pytest.mark.parametrize(
    ("values", "rule"),
    [
        ({"email": "khong-phai-email"}, "de_nghi_email_format"),
        ({"nhan": ["gap", "la"]}, "de_nghi_nhan_choice"),
        ({"nhan": []}, "de_nghi_nhan_choice"),
    ],
    ids=["email", "lua-chon-la", "khong-chon"],
)
def test_new_types_refuse_wrong_values(shop, values, rule):
    data = {"noi_dung": "Sai"} | values

    reply = sent(shop, shop.staff, data, [{"mat_hang": shop.paper}])

    assert refusal(reply) == (400, "23514", [rule])


def test_new_types_keep_right_values(shop):
    data = {"noi_dung": "Đúng", "email": "a@b.vn", "nhan": ["gap", "du_an"], "gio_giao": "08:30"}

    request = save(shop, shop.staff, data, [{"mat_hang": shop.paper}])

    row = shop.api.row(shop.staff, "de_nghi", request)
    found = shop.api.rows(shop.staff, "de_nghi", nhan="cs.{gap}", select="id")
    assert (row["nhan"], row["gio_giao"], row["email"]) == (["gap", "du_an"], "08:30:00", "a@b.vn")
    assert found == [{"id": request}]
    odd = {"ten": "Lẻ", "don_gia": 10.5}
    reply = shop.api.call(shop.manager, "POST", "mat_hang", odd)
    assert refusal(reply) == (400, "23514", ["mat_hang_don_gia_scale"])


def test_same_pair_of_values_is_refused_with_declared_message(shop):
    shop.api.add(shop.manager, "mat_hang", ten="Mực in", hang="An Phát", don_gia=1)
    shop.api.add(shop.manager, "mat_hang", ten="Mực in", hang="Bình Minh", don_gia=1)
    twin = {"ten": "Mực in", "hang": "An Phát", "don_gia": 2}

    assert shop.api.refused(shop.manager, "POST", "mat_hang", twin) == (
        409,
        "Mặt hàng này của hãng đã có.",
    )


def booking(shop, start, hours, **values):
    first = datetime.fromisoformat(f"2027-03-01T{start}:00+07:00")
    last = first + timedelta(hours=hours)
    return {
        "phong": shop.room,
        "bat_dau": first.isoformat(),
        "ket_thuc": last.isoformat(),
    } | values


def test_overlapping_booking_is_refused_with_declared_message(shop):
    api = shop.api
    first = api.add(shop.staff, "dat_phong", **booking(shop, "09:00", 1.5, so_nguoi=10))
    api.add(shop.other, "dat_phong", **booking(shop, "10:30", 1))
    other_room = api.add(shop.manager, "phong", ten="Phòng họp số 2", suc_chua=5)
    api.add(shop.other, "dat_phong", **booking(shop, "09:00", 1, phong=other_room))

    def tried(start, hours, **values):
        body = booking(shop, start, hours, **values)
        return api.refused(shop.other, "POST", "dat_phong", body)

    assert tried("10:00", 1) == (400, TAKEN)
    assert tried("08:00", 1.25) == (400, TAKEN)
    assert tried("14:00", -1) == (400, "Kết thúc phải sau Bắt đầu.")
    assert tried("14:00", 1, so_nguoi=13) == (400, "Số người vượt quá sức chứa của phòng.")
    row = api.row(shop.staff, "dat_phong", first)
    assert (row["so_gio"], row["tom_tat"]) == (1.5, "Phòng họp số 1 lúc 01/03/2027 09:00")
    api.change(shop.staff, "dat_phong", first, da_huy=True)
    api.add(shop.other, "dat_phong", **booking(shop, "09:00", 1))
    path = f"dat_phong?id=eq.{first}"
    assert api.refused(shop.staff, "PATCH", path, {"da_huy": False}) == (400, TAKEN)


def test_only_one_of_two_people_gets_the_room(shop):
    people = [shop.staff, shop.other]
    for person in people:
        shop.api.token(person)

    def book(index):
        body = booking(shop, "16:00", 1)
        return shop.api.call(people[index % 2], "POST", "dat_phong", body).status

    with ThreadPoolExecutor(6) as pool:
        statuses = sorted(pool.map(book, range(6)))

    assert statuses == [201, 400, 400, 400, 400, 400]


def edited(shop, version, edit):
    manifest = shop.folder / "saigonos-app.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    edit({entity["name"]: entity for entity in data["entities"]})
    data["version"] = version
    manifest.write_text(json.dumps(data), encoding="utf-8")


def field_of(entity, name):
    return next(field for field in entity["fields"] if field["name"] == name)


def deleted(shop, user, table):
    return shop.api.rows(user, f"rpc/deleted_{table}")


def restored(shop, user, table, row):
    return shop.api.call(user, "POST", f"rpc/restore_{table}", {"item": row})


def without_time(row):
    return {name: value for name, value in row.items() if name != "updated_at"}


def test_deleted_request_comes_back_with_its_number_lines_and_prices(shop):
    api, manager = shop.api, shop.manager
    lines = [{"mat_hang": shop.printer, "so_luong": 1}, {"mat_hang": shop.paper, "so_luong": 3}]
    row = save(shop, shop.staff, {"noi_dung": "Máy in", "nhan": ["gap"]}, lines)
    names = ("id", "position", "mat_hang", "so_luong", "don_gia", "thanh_tien")
    before = api.row(manager, "de_nghi", row)
    kept = lines_of(shop, manager, row, *names)
    taken = api.row(manager, "mat_hang", shop.printer)["da_dat"]

    assert api.call(shop.staff, "DELETE", f"de_nghi?id=eq.{row}&select=id").body == b"[]"
    assert api.call(manager, "DELETE", f"de_nghi?id=eq.{row}&select=id").status == 200
    assert api.row(manager, "mat_hang", shop.printer)["da_dat"] == taken - 1
    price = api.row(manager, "mat_hang", shop.printer)["don_gia"]
    api.change(manager, "mat_hang", shop.printer, don_gia=price * 2)
    [found] = [item for item in deleted(shop, manager, "de_nghi") if item["item"] == row]
    assert (found["title"], found["owner_name"], found["deleted_name"]) == (
        ("Máy in", "Thử Người", "Thử Người")
    )
    assert deleted(shop, shop.staff, "de_nghi") == []
    assert restored(shop, shop.staff, "de_nghi", row).status == 404

    assert restored(shop, manager, "de_nghi", row).status == 200
    api.change(manager, "mat_hang", shop.printer, don_gia=price)
    assert without_time(api.row(manager, "de_nghi", row)) == without_time(before)
    assert lines_of(shop, manager, row, *names) == kept
    assert api.row(manager, "mat_hang", shop.printer)["da_dat"] == taken
    assert refused(restored(shop, manager, "de_nghi", row))[0] == 404
    fresh = save(shop, shop.staff, {"noi_dung": "Đề nghị mới"}, [{"mat_hang": shop.paper}])
    assert api.row(manager, "de_nghi", fresh)["so"] != before["so"]


def test_deleted_booking_comes_back_only_when_its_time_is_still_free(shop):
    api = shop.api
    when = {"bat_dau": "2028-02-01T09:00:00+07:00", "ket_thuc": "2028-02-01T10:00:00+07:00"}
    mine = api.add(shop.staff, "dat_phong", phong=shop.room, **when)
    assert api.call(shop.staff, "DELETE", f"dat_phong?id=eq.{mine}&select=id").status == 200
    other = api.add(shop.other, "dat_phong", phong=shop.room, **when)

    assert deleted(shop, shop.other, "dat_phong") == []
    assert restored(shop, shop.other, "dat_phong", mine).status == 404
    assert refusal(restored(shop, shop.staff, "dat_phong", mine))[:2] == (400, "23P01")
    assert [item["item"] for item in deleted(shop, shop.staff, "dat_phong")] == [mine]
    assert api.call(shop.other, "DELETE", f"dat_phong?id=eq.{other}&select=id").status == 200
    assert restored(shop, shop.staff, "dat_phong", mine).status == 200


def imported(shop, user, table, key, items):
    reply = shop.api.call(user, "POST", f"rpc/import_{table}", {"key": key, "items": items})
    assert reply.status == 200, reply.body
    return [item.get("done") or (item["code"], item["message"]) for item in json.loads(reply.body)]


def test_import_adds_and_updates_each_request_with_its_lines(shop):
    api, manager = shop.api, shop.manager
    paper = lambda count: {"dong_hang": [{"mat_hang": shop.paper, "so_luong": count}]}  # noqa: E731
    old = save(shop, manager, {"noi_dung": "Cũ", "nhan": ["gap"]}, paper(2)["dong_hang"] * 2)
    number = api.row(manager, "de_nghi", old)["so"]
    items = [
        {"key": number, "data": {"noi_dung": "Đổi từ Excel"}, "lines": paper(7)},
        {"key": None, "data": {"noi_dung": "Mới từ Excel"}, "lines": paper(1)},
        {"key": None, "data": {"noi_dung": "Thiếu dòng hàng"}},
        {"key": "DN-2000-9999", "data": {"noi_dung": "Không có số này"}, "lines": paper(1)},
        {"key": number, "data": {"noi_dung": "Đổi từ Excel"}},
        {"key": number, "data": {}, "lines": paper(8)},
    ]
    before = len(api.rows(manager, "de_nghi", select="id"))

    assert imported(shop, manager, "de_nghi", "so", items) == [
        *("changed", "added", ("23514", NO_LINES)),
        *(("PT404", "Không tìm thấy dữ liệu có giá trị này"), "same", "changed"),
    ]
    row = api.row(manager, "de_nghi", old)
    assert (row["so"], row["noi_dung"], row["nhan"]) == (number, "Đổi từ Excel", ["gap"])
    assert lines_of(shop, manager, old, "so_luong") == [[8]]
    assert len(api.rows(manager, "de_nghi", select="id")) == before + 1


def test_import_keeps_the_rights_of_the_caller(shop):
    price = [{"key": None, "data": {"ten": "Kẹp giấy", "don_gia": 1000}}]
    [(code, _)] = imported(shop, shop.staff, "mat_hang", None, price)
    assert code == "42501"
    wrong = shop.api.call(shop.manager, "POST", "rpc/import_mat_hang", {"key": "ten", "items": []})
    assert wrong.status == 422
    mine = save(shop, shop.staff, {"noi_dung": "Của tôi"}, [{"mat_hang": shop.paper}])
    number = shop.api.row(shop.staff, "de_nghi", mine)["so"]
    change = [{"key": number, "data": {"noi_dung": "Không phải của tôi"}}]
    assert imported(shop, shop.other, "de_nghi", "so", change)[0][0] == "PT404"


def test_changed_formula_is_recalculated_for_old_rows(stack, shop):
    audited = "SELECT count(*) FROM core.audit_log WHERE table_schema = 'mua_sam'"
    request = save(shop, shop.staff, {"noi_dung": "Tính lại"}, [{"mat_hang": shop.paper}])
    before = shop.api.row(shop.staff, "de_nghi", request)
    gone = save(shop, shop.staff, {"noi_dung": "Đã xóa"}, [{"mat_hang": shop.paper}])
    shop.api.call(shop.manager, "DELETE", f"de_nghi?id=eq.{gone}&select=id")
    events = stack.sql(audited)

    def edit(entities):
        field_of(entities["dong_hang"], "thanh_tien")["formula"] = "so_luong * don_gia * 2"
        code = {"name": "ma", "title": "Mã", "type": "code", "pattern": "MH{number:3}"}
        entities["mat_hang"]["fields"].insert(0, code)

    edited(shop, "0.2.0", edit)
    plan = install(stack, shop.folder, "--check")
    output = install(stack, shop.folder)

    count = stack.sql("SELECT count(*) FROM mua_sam.dong_hang")[0][0]
    for text in (plan, output):
        assert "Đổi cách tính trường Thành tiền (thanh_tien) của bảng Dòng hàng.\n" in text
        assert f"Tính lại trường Thành tiền cho {count} dòng của bảng Dòng hàng.\n" in text
        assert "Tính lại trường Tổng tiền cho " in text
    assert stack.sql(audited) == events
    rows = shop.api.wait(shop.manager, "mat_hang?order=id&select=ma")
    assert [row["ma"] for row in rows] == [f"MH{index:03}" for index in range(1, len(rows) + 1)]
    after = shop.api.row(shop.staff, "de_nghi", request)
    assert (after["tong_tien"], after["thue"]) == (140_000, 14_000)
    assert after["updated_at"] == before["updated_at"]
    assert restored(shop, shop.manager, "de_nghi", gone).status == 200
    assert lines_of(shop, shop.manager, gone, "don_gia", "thanh_tien") == [[70_000, 140_000]]
    back = shop.api.row(shop.manager, "de_nghi", gone)
    assert (back["tong_tien"], back["thue"]) == (140_000, 14_000)


def test_plan_counts_rows_that_break_new_rules(stack, shop):
    save(
        shop,
        shop.staff,
        {"noi_dung": "Đã duyệt", "trang_thai": "duyet"},
        [{"mat_hang": shop.paper}],
    )
    status = {"noi_dung": "Duyệt rồi xóa", "trang_thai": "duyet"}
    gone = save(shop, shop.staff, status, [{"mat_hang": shop.paper}])
    shop.api.call(shop.manager, "DELETE", f"de_nghi?id=eq.{gone}&select=id")
    [[approved]] = stack.sql("SELECT count(*) FROM mua_sam.de_nghi WHERE trang_thai = 'duyet'")
    [[whole]] = stack.sql("SELECT count(*) FROM mua_sam.de_nghi")

    def edit(entities):
        status = field_of(entities["de_nghi"], "trang_thai")
        status["choices"] = [item for item in status["choices"] if item["value"] != "duyet"]
        field_of(entities["de_nghi"], "email")["required"] = True
        rule = {"name": "phai_gap", "kind": "check", "message": "Đề nghị phải ghi là gấp."}
        entities["de_nghi"]["rules"].append(rule | {"check": [{"field": "nhan", "value": "gap"}]})

    kept = (shop.folder / "saigonos-app.json").read_text(encoding="utf-8")
    edited(shop, "0.3.0", edit)
    check = stack.saigonos("apply", "--check", str(shop.folder))
    result = stack.saigonos("apply", str(shop.folder))

    assert (check.returncode, result.returncode) == (1, 1)
    for text in (check.stdout, result.stdout):
        assert (
            f"Trường Trạng thái của bảng Đề nghị mua sắm có {approved} dòng đang chọn giá trị "
            "đã bỏ. Hãy chọn giá trị thay thế." in text
        )
        assert "Trường Email liên hệ là bắt buộc nhưng bảng Đề nghị mua sắm có " in text

    def replaced(entities):
        status = field_of(entities["de_nghi"], "trang_thai")
        status["choices"][0]["replaces"] = ["duyet"]
        field_of(entities["de_nghi"], "email").pop("required")

    edited(shop, "0.3.0", replaced)
    plan = install(stack, shop.folder, "--check")
    install(stack, shop.folder)
    (shop.folder / "saigonos-app.json").write_text(kept, encoding="utf-8")

    moved = f"Chuyển {approved} dòng của bảng Đề nghị mua sắm sang lựa chọn Đang soạn ở trường "
    assert moved in plan
    assert "dòng cũ không đạt quy tắc sau và được giữ nguyên. Đề nghị phải ghi là gấp." in plan
    assert stack.sql("SELECT DISTINCT trang_thai FROM mua_sam.de_nghi ORDER BY 1")[0] == ["soan"]
    assert stack.sql("SELECT count(*) FROM mua_sam.de_nghi") == [[whole]]
    shop.api.wait(shop.manager, "de_nghi?limit=1")
    assert restored(shop, shop.manager, "de_nghi", gone).status == 200
    assert shop.api.row(shop.manager, "de_nghi", gone)["trang_thai"] == "soan"
