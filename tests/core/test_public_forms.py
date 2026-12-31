# SPDX-License-Identifier: Apache-2.0
import json
from contextlib import asynccontextmanager
from uuid import UUID

import asyncpg
import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from test_tickets import answer_of

from saigonos_core.entities import Entity
from saigonos_core.entity_checks import entity_errors
from saigonos_core.main import create_app
from saigonos_core.model_sql import model_change
from saigonos_core.modeling import Model, described, described_form
from saigonos_core.public_api import DECLARE, FILES, FINISH, HOLD, OPEN, RESULT, SEND
from saigonos_core.storage import StorageError
from saigonos_core.tickets import Tickets

ENTITIES = TypeAdapter(list[Entity])
OFFICER = "phan-anh.can-bo"
BITS = 4
ALL = [{"roles": [OFFICER], "allow": ["read", "update"]}]
FLOW = {
    "states": [{"name": "moi", "title": "Mới"}, {"name": "xong", "title": "Xong"}],
    "actions": [
        {
            "name": "tra_loi",
            "title": "Trả lời",
            "from": ["moi"],
            "to": "xong",
            "by": [{"roles": [OFFICER]}],
        }
    ],
}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
FILE = UUID("0199c0de-0000-7000-8000-000000000001")


def field(name, kind="text", **options):
    return {"name": name, "title": name.replace("_", " ").capitalize(), "type": kind} | options


FIELDS = [
    field("noi_dung", "long_text", required=True),
    field("anh", "file", many=True),
    field("dien_thoai", viewers=[OFFICER]),
    field("phu_trach", "person"),
    field("phong", "reference", entity="phong"),
    field("so", "code", pattern="PA-{number:4}"),
    field("duyet", "boolean", editors=[OFFICER]),
    field("ly_do", show_when=[{"field": "noi_dung", "op": "filled"}]),
    field("tra_loi", "long_text"),
]
ROOM = {"name": "phong", "title": "Phòng", "fields": [field("ten")], "access": ALL}


def report(fields=("noi_dung",), extra=(), changes=None, **form):
    public = {"title": "Gửi phản ánh", "fields": list(fields)} | form
    names = {item["name"] for item in extra}
    kept = [item for item in FIELDS if item["name"] not in names]
    values = {"name": "phan_anh", "title": "Phản ánh", "fields": [*kept, *extra], "access": ALL}
    return values | {"public": public} | (changes or {})


def problems(*entities):
    found = ENTITIES.validate_python([*entities, ROOM])
    return [
        ("/".join(map(str, error["loc"])), error["type"].context["problem"])
        for error in entity_errors(found, None)
    ]


def listed(title):
    return (
        f"Trường {title} chọn từ danh sách nội bộ nên không dùng được trong biểu mẫu công khai, để "
        "người ngoài không thấy danh sách này."
    )


def needed(title):
    return (
        f"Trường {title} là bắt buộc. Hãy thêm trường này vào biểu mẫu hoặc đặt giá trị mặc định "
        "cho nó."
    )


FLAWS = {
    "truong-khong-co": (
        report(["noi_dung", "la"]),
        "fields/1",
        "Bảng không có trường la.",
    ),
    "chon-hai-lan": (
        report(["noi_dung", "noi_dung"]),
        "fields/1",
        "Trường Noi dung được chọn hai lần.",
    ),
    "truong-tu-tinh": (
        report(["noi_dung", "so"]),
        "fields/1",
        "Trường So do hệ thống tính nên người gửi không điền được.",
    ),
    "truong-nguoi": (report(["noi_dung", "phu_trach"]), "fields/1", listed("Phu trach")),
    "truong-lien-ket": (report(["noi_dung", "phong"]), "fields/1", listed("Phong")),
    "truong-gioi-han-nguoi-nhap": (
        report(["noi_dung", "duyet"]),
        "fields/1",
        "Trường Duyet chỉ một số vai trò được nhập nên không dùng được trong biểu mẫu công khai.",
    ),
    "truong-hien-theo-truong-khong-chon": (
        report(
            ["noi_dung", "chi_tiet"],
            [field("chi_tiet", show_when=[{"field": "tra_loi", "op": "filled"}])],
        ),
        "fields/1",
        "Trường Chi tiet chỉ hiện theo trường Tra loi. Hãy thêm trường Tra loi vào biểu mẫu.",
    ),
    "truong-hien-theo-trang-thai": (
        report(
            ["noi_dung", "chi_tiet"],
            [field("chi_tiet", show_when=[{"field": "state", "value": "moi"}])],
            {"workflow": FLOW},
        ),
        "fields/1",
        "Trường Chi tiet hiện theo trạng thái nên không dùng được trong biểu mẫu công khai.",
    ),
    "thieu-truong-bat-buoc": (
        report(["tra_loi"]),
        "fields",
        needed("Noi dung"),
    ),
    "bat-buoc-voi-mac-dinh-la-nguoi-nhap": (
        report(["noi_dung"], [field("nguoi", "person", required=True, default="me")]),
        "fields",
        needed("Nguoi"),
    ),
    "tra-cuu-truong-khong-co": (
        report(results=["state"]),
        "results/0",
        "Bảng không có trường state.",
    ),
    "tra-cuu-truong-chi-can-bo-xem": (
        report(results=["dien_thoai"]),
        "results/0",
        "Trường Dien thoai chỉ một số vai trò được xem nên không hiện ở trang tra cứu.",
    ),
    "tra-cuu-file": (
        report(results=["anh"]),
        "results/0",
        "Trường Anh không hiện được ở trang tra cứu.",
    ),
    "tra-cuu-nguoi-tao": (report(results=["owner"]), "results/0", "Bảng không có trường owner."),
    "khong-ai-xem": (
        report(changes={"access": [{"roles": [OFFICER], "allow": ["read"], "own": True}]}),
        "",
        "Chưa có vai trò nào xem được mọi dòng nên không ai thấy dữ liệu gửi từ biểu mẫu.",
    ),
}


@pytest.mark.parametrize("case", FLAWS)
def test_form_never_opens_what_visitors_must_not_use(case):
    entity, place, text = FLAWS[case]

    assert problems(entity) == [(f"0/public/{place}".rstrip("/"), text)]


def test_part_has_no_form_of_its_own():
    part = report(changes={"part_of": "phong", "access": []})

    assert problems(part) == [
        ("0/public", "Bảng con được nhập trong form của bảng cha nên không có biểu mẫu công khai.")
    ]


def test_right_forms_are_accepted():
    default = field(
        "muc", "choice", choices=[{"value": "a", "title": "A"}], default="a", required=True
    )
    later = field("ket_luan", required=True, show_when=[{"field": "state", "value": "xong"}])
    doers = {"workflow": FLOW, "access": [{"roles": [OFFICER], "allow": ["update"], "own": True}]}
    entities = [
        report(["noi_dung", "ly_do", "anh", "dien_thoai"], results=["so", "tra_loi", "created_at"]),
        report(extra=[default]),
        report(extra=[later], changes={"workflow": FLOW}, results=["state", "state_at", "due_at"]),
        report(changes=doers),
    ]

    assert [problems(entity) for entity in entities] == [[]] * 4


@pytest.mark.parametrize("limit", [0, 1001, "10", 2.5])
def test_limit_is_a_whole_number(limit):
    with pytest.raises(ValueError, match="limit"):
        Entity.model_validate(report(limit=limit))


def one(entity):
    found = ENTITIES.validate_python([entity, ROOM])
    return found, model_change("phan_anh", [], found)


def test_function_of_the_form_fills_only_chosen_columns():
    default = field("muc", "integer", default=3)
    entity = report(["noi_dung", "muc"], [default], results=["so", "tra_loi"])

    statements = one(entity)[1].statements

    [send] = [item for item in statements if item.startswith('CREATE FUNCTION "send_phan_anh"')]
    assert 'INSERT INTO "phan_anh"."phan_anh" AS row ("noi_dung", "muc", owner_name)' in send
    assert 'given."noi_dung", CASE WHEN data ? \'muc\' THEN given."muc" ELSE 3 END, ' in send
    [result] = [item for item in statements if '"result_phan_anh"' in item]
    assert (
        "'so', row.\"so\", 'tra_loi', row.\"tra_loi\", 'created_at', row.\"created_at\"" in result
    )
    assert not [item for item in statements if item.startswith("GRANT") and "send_" in item]
    assert any(
        item.startswith('CREATE TRIGGER forget AFTER DELETE ON "phan_anh"') for item in statements
    )


def test_plan_tells_when_a_form_opens_changes_and_closes():
    entities, first = one(report())
    place = "Mở biểu mẫu công khai của bảng Phản ánh tại /apps/phan-anh/gui/phan_anh."
    assert place in first.lines

    def lines(entity):
        return model_change("phan_anh", first.state, ENTITIES.validate_python([entity, ROOM])).lines

    assert lines(report(thanks="Cảm ơn.")) == ["Đổi biểu mẫu công khai của bảng Phản ánh."]
    assert lines(report() | {"public": None}) == ["Đóng biểu mẫu công khai của bảng Phản ánh."]
    assert model_change("phan_anh", first.state, entities).lines == []


def test_visitor_learns_only_about_the_form():
    entity = report(
        ["noi_dung", "dien_thoai", "anh"], results=["state"], changes={"workflow": FLOW}
    )
    entities = ENTITIES.validate_python([entity, ROOM])

    form = described_form(Model(entities), entities[0])

    text = json.dumps(form, ensure_ascii=False)
    assert [item["name"] for item in form["fields"]] == ["noi_dung", "dien_thoai", "anh"]
    assert form["fields"][2]["most"] == 5
    assert [item["title"] for item in form["results"][0]["choices"]] == ["Mới", "Xong"]
    for hidden in (OFFICER, "tra_loi", "phu_trach", "limit"):
        assert hidden not in text
    assert [item["public"] for item in described(entities)] == ["Gửi phản ánh", None]


class FakeDesk:
    def __init__(self):
        self.entities = [report(["noi_dung", "anh"], results=["so"])]
        self.replies = {}
        self.calls = []
        self.claims = None

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def transaction(self):
        yield self

    @asynccontextmanager
    async def service_session(self, caller):
        self.claims = caller.claims
        yield self

    async def execute(self, query, *arguments):
        if "manifest" in query:
            return json.dumps([*self.entities, ROOM]) if arguments == ("phan-anh",) else None
        self.calls.append((query, *arguments))
        reply = self.replies.get(query)
        if isinstance(reply, Exception):
            raise reply
        return reply

    fetchval = execute


class FakeStorage:
    def __init__(self):
        self.kept = []

    def put(self, bucket, key, body, size, sha256, content_type):
        if self.kept is None:
            raise StorageError("đầy")
        self.kept.append((bucket, key, body.read(), size, content_type))


@pytest.fixture
def desk():
    return FakeDesk()


@pytest.fixture
def storage():
    return FakeStorage()


@pytest.fixture
def client(settings, desk, storage, scans, steps, deliveries):
    app = create_app(settings, desk, storage, scans=scans, steps=steps, deliveries=deliveries)
    app.state.tickets = Tickets("khoa-thu", bits=BITS)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


PLACE = "/public/phan-anh/phan_anh"


@pytest.fixture
def ticket(client):
    ticket = client.get(PLACE).json()["ticket"]
    return {"ticket": ticket, "answer": answer_of(ticket, BITS)}


def without_answer(ticket):
    return ticket | {"answer": answer_of(ticket["ticket"], BITS, wanted=False)}


def test_anyone_opens_the_form(client, desk):
    reply = client.get(PLACE)

    form = reply.json()
    assert (reply.status_code, form["title"], form["bits"]) == (200, "Gửi phản ánh", BITS)
    assert reply.headers["cache-control"] == "no-store"
    assert desk.calls == []
    for path in ("/public/phan-anh/phong", "/public/phan-anh/la", "/public/khac/phan_anh"):
        assert client.get(path).status_code == 404


def test_sending_runs_in_the_name_of_the_app_without_a_user(client, desk, ticket):
    body = ticket | {"data": {"noi_dung": "Rác đầu hẻm"}}

    reply = client.post(PLACE, json=body, headers={"X-Real-IP": "203.0.113.7"})

    assert reply.status_code == 201
    [(opened, table, nonce, sender, limit), (sent, _, again, code_hash, data)] = desk.calls
    assert (opened, sent, table, nonce, limit) == (OPEN, SEND, "phan_anh", again, 10)
    assert desk.claims == {"role": "anon", "azp": "phan-anh"}
    assert "203" not in sender and len(code_hash) == 64
    assert json.loads(data) == {"noi_dung": "Rác đầu hẻm"}
    assert reply.json()["code"].replace("-", "") not in str(desk.calls)


def test_wrong_ticket_or_field_never_reaches_the_database(client, desk, ticket):
    data = {"noi_dung": "A"}
    cases = [
        (without_answer(ticket), data, 403),
        (ticket | {"ticket": "a.1.b"}, data, 403),
        (ticket, data | {"tra_loi": "B"}, 422),
        (ticket, {"noi_dung": "A" * 200_001}, 413),
        (ticket | {"them": 1}, data, 422),
        (ticket, {"\ud800": 1}, 422),
        (ticket | {"\ud800": 1}, data, 422),
    ]
    for given, values, status in cases:
        body = json.dumps(given | {"data": values})
        reply = client.post(PLACE, content=body, headers={"Content-Type": "application/json"})
        assert reply.status_code == status
    assert desk.calls == []


def refused(kind, message, code, constraint=None):
    error = kind(message)
    error.sqlstate = code
    error.constraint_name = constraint
    return error


def test_too_many_sendings_are_told_to_wait(client, desk, ticket):
    text = "Địa chỉ mạng này đã gửi quá nhiều lần. Hãy thử lại sau 10 phút."
    desk.replies[OPEN] = refused(asyncpg.PostgresError, text, "PT429")

    reply = client.post(PLACE, json=ticket | {"data": {"noi_dung": "A"}})

    assert (reply.status_code, reply.json()["detail"]) == (429, text)
    assert reply.headers["retry-after"] == "600"
    assert len(desk.calls) == 1


ERRORS = {
    "thieu-gia-tri": (
        refused(asyncpg.NotNullViolationError, 'null value in column "noi_dung"', "23502"),
        (400, "23502", 'null value in column "noi_dung"'),
    ),
    "trung": (
        refused(asyncpg.UniqueViolationError, "duplicate key", "23505", "phan_anh_mot_lan_rule"),
        (409, "23505", "Đã gửi rồi."),
    ),
    "sai-kieu": (
        refused(asyncpg.InvalidTextRepresentationError, 'invalid input syntax "x"', "22P02"),
        (400, "22P02", "Có giá trị không đúng định dạng"),
    ),
}


@pytest.mark.parametrize("case", ERRORS)
def test_errors_of_the_database_are_told_without_details(client, desk, ticket, case):
    error, expected = ERRORS[case]
    rule = {"name": "mot_lan", "kind": "unique", "message": "Đã gửi rồi.", "fields": ["noi_dung"]}
    desk.entities[0]["rules"] = [rule]
    desk.replies[SEND] = error

    reply = client.post(PLACE, json=ticket | {"data": {"noi_dung": "A"}})

    assert (reply.status_code, reply.json()) == (
        expected[0],
        {"code": expected[1], "message": expected[2]},
    )


def put(client, ticket, content=PNG, name="rac.png", type="image/png", place=PLACE):
    headers = {"X-SaigonOS-Ticket": ticket["ticket"], "X-SaigonOS-Answer": ticket["answer"]}
    query = {"name": name, "type": type}
    return client.put(f"{place}/files", params=query, content=content, headers=headers)


def test_file_waits_for_the_virus_scan(client, desk, storage, ticket):
    desk.replies |= {FILES: 0, DECLARE: FILE}

    reply = put(client, ticket)

    assert (reply.status_code, reply.json()) == (201, {"id": str(FILE)})
    assert [call[0] for call in desk.calls] == [OPEN, HOLD, FILES, DECLARE, FINISH]
    assert desk.calls[3][1:4] == ("rac.png", "image/png", len(PNG))
    assert storage.kept == [("quarantine", str(FILE), PNG, len(PNG), "image/png")]


def test_bad_files_are_refused(client, desk, storage, ticket):
    desk.replies |= {FILES: 5, DECLARE: FILE}
    cases = [
        ({"type": "text/html", "name": "a.html"}, 415),
        ({"name": "a.pdf"}, 422),
        ({"content": b"khong phai anh"}, 422),
        ({"content": b""}, 422),
        ({"content": PNG + b"0" * 10 * 1024 * 1024}, 413),
        ({}, 422),
    ]
    assert [put(client, ticket, **case).status_code for case, _ in cases] == [
        status for _, status in cases
    ]
    assert put(client, without_answer(ticket)).status_code == 403
    assert storage.kept == []


def test_full_storage_is_told(client, desk, storage, ticket):
    desk.replies |= {FILES: 0, DECLARE: FILE}
    storage.kept = None

    assert put(client, ticket).status_code == 503


def test_result_needs_the_right_code(client, desk):
    desk.replies[RESULT] = None
    missing = client.post(f"{PLACE}/result", json={"code": "0000-0000-0000"})
    assert missing.status_code == 404
    desk.replies[RESULT] = '{"so": "PA-0001"}'

    found = client.post(f"{PLACE}/result", json={"code": "abcd-efgh-jkmn"})

    assert (found.status_code, found.json()) == (200, {"so": "PA-0001"})
    assert found.headers["cache-control"] == "no-store"
    assert "ABCD" not in str(desk.calls).upper().replace("ABCDEF", "")
