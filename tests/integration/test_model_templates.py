# SPDX-License-Identifier: Apache-2.0
import json
from datetime import timedelta

import pytest
from app_api import AppApi, named, refresh, today_of
from console_api import Console

pytestmark = pytest.mark.integration

LETTERS = "van-ban"
CLERK, LEADER, HEAD, STAFF = (
    f"{LETTERS}.{role}" for role in ("van-thu", "lanh-dao", "truong-phong", "chuyen-vien")
)
OTHERS = ("cong-viec", "dat-phong", "mua-sam", "thiet-bi")


@pytest.fixture(scope="module")
def console(stack):
    return Console(stack)


def account(stack, name, unit, role):
    last, _, first = name.rpartition(" ")
    return named(stack, stack.new_user(unit, role), first, last)


class Letters:
    def __init__(self, stack, console):
        self.stack = stack
        console.publish(console.draft(template=LETTERS, title="Văn bản"))
        self.api = AppApi(stack, LETTERS)
        self.clerk = account(stack, "Nguyễn Thu Hà", "VP", CLERK)
        self.leader = account(stack, "Trần Minh Anh", "BGD", LEADER)
        self.head = account(stack, "Lê Quốc Đạt", "KT", HEAD)
        self.staff = account(stack, "Phạm Gia Bảo", "KT", STAFF)
        self.mate = account(stack, "Vũ Hoài Nam", "HC", STAFF)
        self.stranger = account(stack, "Đỗ Thanh Tâm", "HC", STAFF)
        refresh(stack)
        self.api.wait(self.clerk, "van_ban_den?select=id")
        self.office = self.api.add(self.clerk, "co_quan", ten="Sở Nội vụ tỉnh X")
        self.room = self.api.add(self.clerk, "phong_ban", ten="Phòng Kế toán")

    def came(self, number, day):
        values = {"co_quan": self.office, "so_ky_hieu": number, "ngay_van_ban": day.isoformat()}
        return self.api.call(
            self.clerk,
            "POST",
            "van_ban_den?select=id",
            values | {"ngay_den": day.isoformat(), "trich_yeu": f"Văn bản {number}"},
        )

    def press(self, user, table, row, action, **data):
        seen = self.api.row(user, table, row, select="updated_at")["updated_at"]
        body = {"item": row, "action": action, "seen": seen} | ({"data": data} if data else {})
        return self.api.call(user, "POST", f"rpc/act_{table}", body)

    def moves(self, user, table, row, action, **data):
        reply = self.press(user, table, row, action, **data)
        assert reply.status == 200, reply.body
        return json.loads(reply.body)["state"]

    def figures(self, user, table, **ask):
        body = {"ask": {"take": [{"take": "count"}]} | ask}
        reply = self.api.call(user, "POST", f"rpc/figures_{table}", body)
        assert reply.status == 200, reply.body
        return json.loads(reply.body)


@pytest.fixture(scope="module")
def letters(stack, console):
    return Letters(stack, console)


def test_incoming_letter_goes_from_the_register_to_the_report(letters):
    api, table, today = letters.api, "van_ban_den", today_of(letters.stack)
    reply = letters.came("812/SNV-VP", today)
    [added] = json.loads(reply.body)
    row = added["id"]
    again = letters.came("812/SNV-VP", today)
    due = today + timedelta(days=9)
    orders = {"phong_chu_tri": letters.room, "phu_trach": letters.head.id}
    orders |= {"thoi_han": due.isoformat(), "phoi_hop": [letters.mate.id]}

    assert (reply.status, again.status) == (201, 409)
    assert letters.moves(letters.clerk, table, row, "trinh_lanh_dao") == "cho_lanh_dao"
    assert letters.press(letters.leader, table, row, "giao_phong", **orders).status == 400
    orders["y_kien_lanh_dao"] = "Phòng Kế toán chủ trì."
    assert letters.moves(letters.leader, table, row, "giao_phong", **orders) == "cho_phan_cong"
    given = letters.moves(
        letters.head, table, row, "giao_nguoi_giai_quyet", nguoi_giai_quyet=letters.staff.id
    )
    found = api.row(letters.staff, table, row)
    assert (given, found["so_den"], found["y_kien_phong"]) == ("dang_giai_quyet", "01", None)
    assert found["due_at"].startswith(f"{due.isoformat()}T23:59:59")
    assert found["ngay_giao_phong"] == found["ngay_giao_nguoi"] == today.isoformat()
    assert [item["id"] for item in api.rows(letters.mate, table, select="id")] == [row]
    assert api.rows(letters.stranger, table) == []
    notices = json.loads(api.core(letters.mate, "GET", "/notifications").body)
    assert [item["title"] for item in notices] == ["Bạn phối hợp giải quyết văn bản 812/SNV-VP"]

    result = {"ket_qua": "Đã gửi báo cáo.", "ngay_xong": today.isoformat()}
    assert letters.moves(letters.staff, table, row, "bao_da_giai_quyet", **result) == (
        "da_giai_quyet"
    )
    by = [{"field": "phong_chu_tri"}, {"field": "ngay_den", "each": "month"}]
    month = today.replace(day=1).isoformat()
    assert letters.figures(letters.leader, table, by=by) == [[letters.room, month, 1]]
    assert letters.figures(letters.stranger, table) == [[0]]
    assert api.row(letters.leader, "phong_ban", letters.room)["da_giai_quyet"] == 1


def test_outgoing_letters_are_numbered_only_when_signed(letters):
    api, table, numbers = letters.api, "van_ban_di", []
    for sign in ("QĐ-VP", "BC-VP"):
        values = {"ky_hieu": sign, "trich_yeu": f"Văn bản {sign}", "noi_nhan": "Các phòng"}
        row = api.add(letters.staff, table, **values)
        assert letters.moves(letters.staff, table, row, "trinh_truong_phong") == "cho_kiem_tra"
        assert letters.moves(letters.head, table, row, "dong_y_trinh_ky") == "cho_ky"
        assert api.row(letters.staff, table, row)["so_ky_hieu"] == "Chưa cấp số"
        signer = {"nguoi_ky": letters.leader.id}
        assert letters.moves(letters.leader, table, row, "ky_van_ban", **signer) == "cho_phat_hanh"
        numbers.append(api.row(letters.staff, table, row)["so_ky_hieu"])
    file = api.upload(letters.clerk, "ban-ky.png")
    today = today_of(letters.stack).isoformat()
    sent = {"ngay_van_ban": today, "ban_phat_hanh": [{"id": file}]}

    assert numbers == ["01/QĐ-VP", "02/BC-VP"]
    assert letters.press(letters.clerk, table, row, "phat_hanh").status == 400
    assert letters.moves(letters.clerk, table, row, "phat_hanh", **sent) == "da_phat_hanh"
    assert api.link_of(letters.staff, file).status in (200, 409)


@pytest.mark.parametrize("name", OTHERS)
def test_template_is_published_and_its_pages_get_their_figures(stack, console, name):
    draft = console.draft(template=name)
    manifest = draft["manifest"]
    app = manifest["name"]
    console.publish(draft)
    person = account(stack, "Bùi Khánh Linh", "KT", manifest["roles"][0]["name"])
    refresh(stack)
    api = AppApi(stack, app)
    api.wait(person, f"{manifest['entities'][0]['name']}?select=id")
    model = json.loads(stack.call("GET", f"{stack.url}/apps/{app}/model.json").body)

    assert (model["home"], model["menu"]) != ([], [])
    assert stack.call("GET", f"{stack.url}/apps/{app}/").status == 200
    asked = [block for block in model["home"] if block["kind"] in ("number", "chart")]
    asked += [
        view | {"table": entity["name"]}
        for entity in model["entities"]
        for view in entity["views"]
        if view["kind"] == "report"
    ]
    for item in asked:
        sides = [item[side] for side in ("by", "split") if side in item]
        take = {key: item[key] for key in ("take", "field") if key in item}
        body = {"ask": {"take": [take], "by": sides}}
        reply = api.call(person, "POST", f"rpc/figures_{item['table']}", body)
        assert reply.status == 200, (item, reply.body)
