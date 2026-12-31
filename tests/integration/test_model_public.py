# SPDX-License-Identifier: Apache-2.0
import hashlib
import json
import re
import secrets
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from app_api import PNG, AppApi, install, refresh

pytestmark = pytest.mark.integration

SOURCE = Path(__file__).parent / "apps" / "phan-anh"
APP = "phan-anh"
OFFICER, LEADER = (f"{APP}.{role}" for role in ("can-bo", "lanh-dao"))
CODE = re.compile(r"[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){2}")
ASKED = ["noi_dung", "linh_vuc", "gio_on", "hinh_anh", "ho_ten", "dien_thoai"]
TOO_OFTEN = "Địa chỉ mạng này đã gửi quá nhiều lần. Hãy thử lại sau 10 phút."


def solved(ticket, bits):
    number, nonce = 0, ticket.partition(".")[0]
    while int.from_bytes(hashlib.sha256(f"{nonce}.{number}".encode()).digest()) >> (256 - bits):
        number += 1
    return str(number)


class Visitor:
    def __init__(self, stack, table="phan_anh", address=None):
        self.stack = stack
        self.place = f"{stack.url}/core/public/{APP}/{table}"
        self.address = address or ".".join(
            ["203", "0", str(secrets.randbelow(250)), str(secrets.randbelow(250))]
        )

    def call(self, method, path="", headers=None, **options):
        given = {"X-Forwarded-For": self.address} | (headers or {})
        return self.stack.call(method, f"{self.place}{path}", headers=given, **options)

    def open(self):
        reply = self.call("GET")
        assert reply.status == 200, reply.body
        form = json.loads(reply.body)
        return form | {"answer": solved(form["ticket"], form["bits"])}

    def upload(self, form, content=None, name="rac.png", type="image/png"):
        headers = {"X-SaigonOS-Ticket": form["ticket"], "X-SaigonOS-Answer": form["answer"]}
        content = PNG + secrets.token_bytes(60) if content is None else content
        query = urlencode({"name": name, "type": type})
        return self.call("PUT", f"/files?{query}", headers=headers, content=content)

    def send(self, form=None, **data):
        form = form or self.open()
        body = {"ticket": form["ticket"], "answer": form["answer"], "data": data}
        return self.call("POST", body=body)

    def result(self, code):
        return self.call("POST", "/result", body={"code": code})


@pytest.fixture(scope="module")
def desk(stack, tmp_path_factory):
    folder = tmp_path_factory.mktemp("phan-anh") / APP
    shutil.copytree(SOURCE, folder)
    output = install(stack, folder)
    officer, leader = (stack.new_user(role=role) for role in (OFFICER, LEADER))
    refresh(stack)
    api = AppApi(stack, APP)
    api.wait(officer, "phan_anh_view")
    yield SimpleNamespace(api=api, officer=officer, leader=leader, folder=folder, output=output)
    removed = stack.saigonos("remove", APP, "--purge", "--yes")
    assert removed.returncode == 0, removed.stdout + removed.stderr
    left = "SELECT count(*) FROM core.public_tickets UNION ALL SELECT count(*) FROM core.files"
    assert stack.sql(left) == [["0"], ["0"]]


def told(reply):
    data = json.loads(reply.body)
    return reply.status, data.get("message") or data.get("detail")


def test_plan_names_the_address_of_each_form(desk):
    place = "Mở biểu mẫu công khai của bảng Phản ánh tại /apps/phan-anh/gui/phan_anh."

    assert place in desk.output


def test_visitor_sends_a_report_with_a_photo_and_finds_the_answer(stack, desk):
    visitor = Visitor(stack)
    form = visitor.open()
    assert [field["name"] for field in form["fields"]] == ASKED
    file = json.loads(visitor.upload(form).body)["id"]
    data = {"noi_dung": "Rác để ở đầu hẻm 12", "linh_vuc": "rac", "hinh_anh": [{"id": file}]}
    data |= {"ho_ten": "Nguyễn Văn Dân", "dien_thoai": "0901234567"}

    sent = visitor.send(form, **data)

    assert sent.status == 201, sent.body
    code = json.loads(sent.body)["code"]
    assert CODE.fullmatch(code)
    [row] = desk.api.rows(desk.officer, "phan_anh_view", ho_ten="eq.Nguyễn Văn Dân")
    assert (row["owner"], row["owner_name"], row["state"]) == (None, "Người gửi công khai", "moi")
    assert (row["dien_thoai"], row["hinh_anh"][0]["id"]) == ("0901234567", file)
    assert re.fullmatch(r"PA-\d{4}-\d{4}", row["so"])
    assert desk.api.link_of(desk.officer, file).status in (200, 409)
    notices = "SELECT title FROM core.notifications WHERE app = 'phan-anh'"
    assert ["Rác để ở đầu hẻm 12 đang chờ bạn xử lý"] in stack.sql(notices)
    first = json.loads(visitor.result(code).body)
    assert (first["so"], first["state"], first["tra_loi"]) == (row["so"], "moi", None)
    for action, data in (("nhan", None), ("tra_loi", {"tra_loi": "Đã dọn sáng nay."})):
        seen = desk.api.row(desk.officer, "phan_anh_view", row["id"], select="updated_at")
        body = {"item": row["id"], "action": action, "seen": seen["updated_at"], "data": data}
        assert desk.api.call(desk.officer, "POST", "rpc/act_phan_anh", body).status == 200
    typed = Visitor(stack).result(code.replace("-", " ").lower())
    done = json.loads(typed.body)
    assert (done["state"], done["tra_loi"]) == ("xong", "Đã dọn sáng nay.")
    assert set(done) == {"so", "state", "tra_loi", "created_at"}


def test_only_the_chosen_fields_are_taken(stack, desk):
    visitor = Visitor(stack)

    for name, value in (
        ("ghi_chu", "x"),
        ("state", "xong"),
        ("owner", "ai"),
        ("so", "1"),
        ("id", 1),
    ):
        reply = visitor.send(noi_dung="Thử", **{name: value})
        assert told(reply) == (422, f"Biểu mẫu không có trường {name}")
    assert Visitor(stack, "noi_bo").call("GET").status == 404
    assert Visitor(stack, "khong_co").call("GET").status == 404
    fields = json.dumps(visitor.open(), ensure_ascii=False)
    assert "Ghi chú nội bộ" not in fields and "phan-anh.can-bo" not in fields


def test_database_rules_answer_the_visitor(stack, desk):
    visitor = Visitor(stack)
    form = visitor.open()
    cases = (
        ({}, 400, 'null value in column "noi_dung"'),
        ({"noi_dung": "A", "linh_vuc": "la"}, 400, '"phan_anh_linh_vuc_choice"'),
        ({"noi_dung": "A", "linh_vuc": "tieng_on"}, 400, 'null value in column "gio_on"'),
        ({"noi_dung": "A", "linh_vuc": "khac", "ho_ten": "A"}, 400, "Nội dung phải khác họ tên"),
        ({"noi_dung": "A", "linh_vuc": "khac", "dien_thoai": "abc"}, 400, "dien_thoai_format"),
        ({"noi_dung": "A", "linh_vuc": "tieng_on", "gio_on": "muộn"}, 400, "không đúng định dạng"),
    )
    for data, status, text in cases:
        reply = visitor.send(form, **data)
        assert (reply.status, text in told(reply)[1]) == (status, True), reply.body
        assert "Failing row" not in reply.body.decode()

    twin = {"noi_dung": "Karaoke ồn", "linh_vuc": "tieng_on", "gio_on": "23:30", "ho_ten": "Hai"}
    assert visitor.send(form, **twin).status == 201
    again = visitor.send(**twin)
    assert told(again) == (409, "Phản ánh này đã được gửi trước đó.")


def test_sending_twice_with_one_ticket_adds_one_row_and_gives_the_same_code(stack, desk):
    visitor = Visitor(stack)
    form = visitor.open()

    codes = [json.loads(visitor.send(form, noi_dung="Mạng chập chờn").body)["code"] for _ in "ab"]

    assert codes[0] == codes[1]
    rows = desk.api.rows(desk.officer, "phan_anh_view", noi_dung="eq.Mạng chập chờn", select="id")
    assert len(rows) == 1


def test_form_without_results_gives_no_code(stack, desk):
    visitor = Visitor(stack, "gop_y")

    sent = visitor.send(y_kien="Thêm ghế chờ")

    assert (sent.status, json.loads(sent.body)) == (201, {"code": None})
    assert visitor.result("0000-0000-0000").status == 404


def test_ticket_and_answer_must_be_right(stack, desk):
    visitor = Visitor(stack)
    form = visitor.open()
    wrong = "Chưa xác nhận được trình duyệt. Hãy tải lại trang"
    lazy = next(str(n) for n in range(99) if str(n) != form["answer"])
    foreign = Visitor(stack, "gop_y").open()
    broken = form["ticket"][:-1] + ("0" if form["ticket"][-1] != "0" else "1")
    for ticket, answer in (
        (form["ticket"], lazy),
        (broken, form["answer"]),
        (foreign["ticket"], foreign["answer"]),
        ("", ""),
    ):
        reply = visitor.send({"ticket": ticket, "answer": answer}, noi_dung="Gian")
        assert told(reply) == (403, wrong)
    assert visitor.upload(form | {"answer": lazy}).status == 403


def test_one_address_sends_a_few_times_then_waits(stack, desk):
    visitor = Visitor(stack)

    replies = [visitor.send(noi_dung=f"Gửi dồn dập {number}") for number in range(7)]

    assert [reply.status for reply in replies] == [201] * 5 + [429] * 2
    assert told(replies[-1])[1] == TOO_OFTEN
    assert Visitor(stack).send(noi_dung="Người khác vẫn gửi được").status == 201
    assert visitor.address not in str(stack.sql("SELECT * FROM core.public_tickets"))


def test_files_are_checked_and_never_move_between_visitors(stack, desk):
    visitor = Visitor(stack)
    form = visitor.open()

    assert told(visitor.upload(form, b"khong phai anh")) == (
        422,
        "Nội dung của file không đúng định dạng",
    )
    assert visitor.upload(form, name="a.exe", type="application/x-msdownload").status == 415
    assert visitor.upload(form, name="a.pdf").status == 422
    large = visitor.upload(form, PNG + secrets.token_bytes(1_500_000))
    kept = [json.loads(large.body)["id"]]
    kept += [json.loads(visitor.upload(form).body)["id"] for _ in range(4)]
    assert told(visitor.upload(form)) == (422, "Mỗi lần gửi đính kèm được tối đa 5 file")
    stolen = Visitor(stack).send(noi_dung="Lấy file của người khác", hinh_anh=[kept[0]])
    assert told(stolen)[0] == 400
    mine = desk.api.upload(desk.officer)
    assert told(visitor.send(form, noi_dung="Lấy file nội bộ", hinh_anh=[mine]))[0] == 400
    assert desk.api.link_of(desk.officer, kept[0]).status == 404
    assert visitor.send(form, noi_dung="Đủ năm ảnh", hinh_anh=kept).status == 201


def test_a_ticket_takes_five_files_even_when_they_come_at_once(stack, desk):
    visitor = Visitor(stack)
    form = visitor.open()

    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda _: visitor.upload(form), range(8)))

    assert sorted(reply.status for reply in replies) == [201] * 5 + [422] * 3


def test_unsent_files_leave_after_three_hours(stack, desk):
    visitor = Visitor(stack)
    file = json.loads(visitor.upload(visitor.open()).body)["id"]
    found = f"SELECT count(*) FROM core.files WHERE id = '{file}'"
    stack.sql("SELECT core.drop_unsent()")
    assert stack.sql(found) == [["1"]]

    stack.sql(f"UPDATE core.files SET created_at = now() - interval '4 hours' WHERE id = '{file}'")
    stack.sql("SELECT core.drop_unsent()")

    assert stack.sql(found) == [["0"]]


def test_deleted_row_has_no_result_until_it_is_restored(stack, desk):
    visitor = Visitor(stack)
    code = json.loads(visitor.send(noi_dung="Xóa nhầm").body)["code"]
    [row] = desk.api.rows(desk.officer, "phan_anh_view", noi_dung="eq.Xóa nhầm", select="id")

    gone = desk.api.call(desk.officer, "DELETE", f"phan_anh?id=eq.{row['id']}&select=id")
    assert json.loads(gone.body) == [row]
    assert visitor.result(code).status == 404
    back = desk.api.call(desk.officer, "POST", "rpc/restore_phan_anh", {"item": row["id"]})

    assert (back.status, visitor.result(code).status) == (200, 200)
    assert visitor.result("ZZZZ-ZZZZ-ZZZZ").status == 404


def test_signed_in_people_cannot_call_the_hidden_functions(desk):
    for path, body in (("rpc/send_phan_anh", {"data": {}}), ("rpc/result_phan_anh", {"item": 1})):
        assert desk.api.call(desk.officer, "POST", path, body).status in (401, 403, 404)


def test_form_closes_with_the_app(stack, desk):
    manifest = desk.folder / "saigonos-app.json"
    data = json.loads(manifest.read_text(encoding="utf-8")) | {"version": "0.2.0"}
    del data["entities"][1]["public"]
    manifest.write_text(json.dumps(data), encoding="utf-8")

    output = install(stack, desk.folder)

    assert "Đóng biểu mẫu công khai của bảng Góp ý." in output
    assert Visitor(stack, "gop_y").call("GET").status == 404
    assert Visitor(stack).call("GET").status == 200
