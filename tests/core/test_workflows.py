# SPDX-License-Identifier: Apache-2.0
import copy
import re

import pytest
from pydantic import TypeAdapter, ValidationError

from saigonos_core.entities import Entity
from saigonos_core.entity_checks import entity_errors
from saigonos_core.model_sql import STORED, model_change
from saigonos_core.modeling import described
from saigonos_core.workflows import Workflow

ENTITIES = TypeAdapter(list[Entity])
STAFF, HEAD, CHIEF = (f"nghi.{role}" for role in ("nhan-vien", "truong-phong", "giam-doc"))
CHOICES = [{"value": "om", "title": "Nghỉ ốm"}, {"value": "phep", "title": "Nghỉ phép"}]
FLOW = {
    "states": [
        {"name": "soan", "title": "Đang soạn", "editable": True},
        {
            "name": "cho_duyet",
            "title": "Chờ duyệt",
            "color": "gold",
            "handover": True,
            "deadline": {"after": 2, "remind": 4, "then": "tu_dong_y"},
        },
        {"name": "dong_y", "title": "Đồng ý", "color": "green"},
        {"name": "tu_choi", "title": "Từ chối", "color": "red"},
    ],
    "actions": [
        {
            "name": "gui",
            "title": "Gửi duyệt",
            "from": ["soan"],
            "to": "cho_duyet",
            "by": [{"own": True}],
        },
        {
            "name": "duyet",
            "title": "Duyệt",
            "from": ["cho_duyet"],
            "to": "dong_y",
            "by": [{"roles": [HEAD], "unit": True}, {"person": "nguoi_duyet"}],
            "when": [{"field": "so_ngay", "op": "<=", "value": 3}],
            "votes": 2,
        },
        {
            "name": "tu_choi",
            "title": "Từ chối",
            "from": ["cho_duyet"],
            "to": "tu_choi",
            "by": [{"roles": [HEAD]}],
            "fields": ["ly_do_tu_choi"],
            "style": "danger",
        },
        {"name": "tu_dong_y", "title": "Tự đồng ý", "from": ["cho_duyet"], "to": "dong_y"},
        {
            "name": "thu_hoi",
            "title": "Thu hồi",
            "from": ["cho_duyet"],
            "to": "soan",
            "by": [{"own": True}],
            "side": True,
        },
    ],
}
ACCESS = [{"roles": [STAFF], "allow": ["read", "create", "update", "delete"], "own": True}]


def field(name, kind="text", **options):
    return {"name": name, "title": name.replace("_", " ").capitalize(), "type": kind} | options


FIELDS = [
    field("so", "code", pattern="NP-{number:3}"),
    field("ten"),
    field("so_ngay", "integer"),
    field("loai", "choice", choices=CHOICES),
    field("han", "date"),
    field("nguoi_duyet", "person", many=True),
    field("ly_do_tu_choi", show_when=[{"field": "state", "value": "tu_choi"}]),
    field("so_ky", "code", pattern="QD-{number:3}/{year}", at="dong_y"),
]


def entity(flow=FLOW, fields=FIELDS, **options):
    found = {"name": "don", "title": "Đơn nghỉ", "fields": fields, "access": ACCESS}
    return found | ({} if flow is None else {"workflow": flow}) | options


def without(name, key, flow=FLOW):
    return flow | {key: [item for item in flow[key] if item["name"] != name]}


def with_part(name, key, **changes):
    items = [item | changes if item["name"] == name else item for item in FLOW[key]]
    return FLOW | {key: items}


def problems(*entities, roles=(STAFF, HEAD, CHIEF)):
    return [
        ("/".join(map(str, error["loc"])), error["type"].message())
        for error in entity_errors(ENTITIES.validate_python(list(entities)), set(roles))
    ]


def change(old, new):
    state = model_change("nghi", [], ENTITIES.validate_python(old)).state
    return model_change("nghi", state, ENTITIES.validate_python(new))


def script(*entities):
    return ";\n".join(change([], list(entities)).statements)


def routine(text, name):
    return re.search(rf'FUNCTION ("nghi"\.)?"{name}"\(.*?\$program\$;', text, re.S)[0]


def test_full_workflow_has_no_problem():
    assert problems(entity()) == []


FLAWS = {
    "trang-thai-khong-co": (
        with_part("gui", "actions", to="cho_ky"),
        "0/workflow/actions/0/to",
        "Không có trạng thái cho_ky trong quy trình.",
    ),
    "khong-ai-bam": (
        with_part("gui", "actions", by=[]),
        "0/workflow/actions/0/by",
        "Hãy chọn người được bấm nút Gửi duyệt.",
    ),
    "khong-co-truong-nguoi": (
        with_part("gui", "actions", by=[{"person": "ten"}]),
        "0/workflow/actions/0/by/0/person",
        "Bảng không có trường ten kiểu person.",
    ),
    "truong-tu-tinh": (
        with_part("tu_choi", "actions", fields=["so"]),
        "0/workflow/actions/2/fields/0",
        "Trường So do hệ thống tính nên không điền được khi bấm.",
    ),
    "truong-hoi-hai-lan": (
        with_part("tu_choi", "actions", optional=["ly_do_tu_choi"]),
        "0/workflow/actions/2/optional/0",
        "Trường Ly do tu choi được chọn hai lần.",
    ),
    "dieu-kien-sai": (
        with_part("duyet", "actions", when=[{"field": "khong_co", "op": "filled"}]),
        "0/workflow/actions/1/when/0",
        "Không có trường khong_co để xét điều kiện.",
    ),
    "khong-toi-duoc": (
        without("tu_choi", "actions"),
        "0/workflow/states/3",
        "Chưa có hành động nào đưa dòng tới trạng thái Từ chối.",
    ),
    "han-o-diem-cuoi": (
        with_part("dong_y", "states", deadline={"after": 1}),
        "0/workflow/states/2/deadline",
        "Trạng thái Đồng ý là điểm kết thúc nên không có hạn xử lý.",
    ),
    "han-tu-truong-chu": (
        with_part("cho_duyet", "states", deadline={"field": "ten", "then": "tu_dong_y"}),
        "0/workflow/states/1/deadline/field",
        "Hạn xử lý phải lấy từ một trường ngày hoặc ngày giờ.",
    ),
    "qua-han-can-nguoi-dien": (
        with_part("cho_duyet", "states", deadline={"after": 1, "then": "tu_choi"}),
        "0/workflow/states/1/deadline/then",
        "Hành động Từ chối cần người điền thêm nên hệ thống không tự thực hiện được.",
    ),
    "trung-ten": (
        FLOW | {"states": [*FLOW["states"], FLOW["states"][0]]},
        "0/workflow/states/4/name",
        'Trạng thái "soan" được khai báo hai lần.',
    ),
    "nguoi-tao-bo-phieu": (
        with_part("thu_hoi", "actions", votes="all"),
        "0/workflow/actions/4/by/0",
        "Hành động cần nhiều người cùng bấm thì không chọn người tạo dòng.",
    ),
}


@pytest.mark.parametrize(("flow", "place", "text"), FLAWS.values(), ids=FLAWS)
def test_each_flaw_is_told_at_its_place(flow, place, text):
    assert (place, text) in problems(entity(flow))


def test_names_of_the_core_and_stages_of_codes_are_checked():
    fields = [*FIELDS[1:], field("state"), field("so_den", "code", pattern="{number:3}", at="moi")]

    found = dict(problems(entity(fields=fields)))
    assert found["0/fields/7/name"] == (
        "Bảng có quy trình thì lõi tạo sẵn trường state. Hãy đặt tên khác."
    )
    assert found["0/fields/8/at"].endswith("không có trạng thái moi.")
    assert problems(entity(None, [field("ten"), field("state")])) == []


def test_roles_of_doers_must_be_declared():
    [(place, text)] = problems(entity(), roles=(STAFF,))[:1]

    assert place == "0/workflow/actions/1/by/0/roles/0"
    assert text == f'Role "{HEAD}" chưa được khai báo trong roles của ứng dụng.'


def test_parts_have_no_workflow_of_their_own():
    line = {"name": "dong", "title": "Dòng", "fields": [field("ten")], "part_of": "don"}
    last = problems(entity(), line | {"workflow": without("tu_choi", "states")})[-1]

    assert last == ("1/workflow", "Bảng con đi theo bảng cha nên không có quy trình riêng.")


@pytest.mark.parametrize(
    "doer", [{}, {"own": True, "roles": [HEAD]}, {"unit": True}, {"person": "a", "own": True}]
)
def test_doer_is_exactly_one_kind(doer):
    with pytest.raises(ValidationError, match="đúng một trong own, roles và person"):
        Workflow.model_validate(with_part("gui", "actions", by=[doer]))


@pytest.mark.parametrize("deadline", [{}, {"after": 1, "field": "han"}])
def test_deadline_has_one_source(deadline):
    with pytest.raises(ValidationError, match="đúng một trong after và field"):
        Workflow.model_validate(with_part("cho_duyet", "states", deadline=deadline))


def test_table_gets_state_columns_that_the_api_cannot_write():
    text = script(entity())

    assert "state text NOT NULL DEFAULT 'soan'" in text
    assert "CHECK (state IN ('soan', 'cho_duyet', 'dong_y', 'tu_choi'))" in text
    [granted] = re.findall(r"GRANT INSERT \(([^)]*)\)", text)
    assert "state" not in granted
    assert "due_at" not in granted


def test_rows_change_only_in_editable_states():
    text = script(entity())
    for right in ("update", "delete"):
        [policy] = re.findall(rf"CREATE POLICY model_{right} .*", text)
        assert policy.count("\"don\".state IN ('soan') AND (") == policy.count("owner =")
    closed = script(entity(with_part("soan", "states", editable=False)))
    assert "model_update" not in re.sub("DROP POLICY.*", "", closed)


def test_doers_see_the_row_and_creator_never_approves():
    text = script(entity())
    [policy] = re.findall(r"CREATE POLICY model_read .*", text)

    assert "core.hats('don') AS hat" in policy
    assert "id IN (SELECT core.acted('don'))" in policy
    moves, doers = routine(text, "moves_don"), routine(text, "doers_don")
    assert 'hat.id = ANY (row."nguoi_duyet") AND hat.id IS DISTINCT FROM row.owner' in moves
    assert moves.count("core.uid() IS DISTINCT FROM row.owner") == 3
    assert "core.uid()" not in doers
    allowed = script(entity(with_part("duyet", "actions", owner_too=True)))
    assert routine(allowed, "moves_don").count("core.uid() IS DISTINCT FROM row.owner") == 1


def test_action_moves_the_row_in_one_statement():
    act = routine(script(entity()), "act_don")

    assert "SECURITY DEFINER" in act
    assert act.count('UPDATE "nghi"."don"') == 1
    assert "('duyet', 'Duyệt', ARRAY['cho_duyet']::text[], 'dong_y', 'Đồng ý'," in act
    assert "'tu_dong_y'" not in act
    assert "'ly_do_tu_choi' = ANY (wanted.fields) AND fresh.\"ly_do_tu_choi\" IS NULL" in act


def test_deadline_and_code_follow_the_state():
    text = script(entity())
    body = routine(text, "don_compute")

    due = "WHEN 'cho_duyet' THEN core.due_after(NEW.state_at, 2, 'workdays') END"
    assert f"NEW.due_at := CASE NEW.state {due};" in body
    assert "WHILE NEW.\"so_ky\" IS NULL AND NEW.state = 'dong_y' LOOP" in body
    assert "'QD-{number:3}/{year}', now())" in body
    dated = script(entity(with_part("cho_duyet", "states", deadline={"field": "han"})))
    assert 'core.end_of_day(NEW."han")' in dated
    assert 'ROW(NEW.state_at, NEW."han") IS DISTINCT FROM ROW(OLD.state_at, OLD."han")' in dated


def test_table_in_use_gets_a_workflow_and_keeps_its_rows():
    fields = [item for item in FIELDS if item["name"] not in ("ly_do_tu_choi", "so_ky")]
    old = entity(None, fields)
    found = change([old], [entity(FLOW | {"existing": "dong_y"}, fields)])

    assert "Thêm quy trình 4 trạng thái cho bảng Đơn nghỉ." in found.lines
    assert [count.text for count in found.counts] == [
        "Đặt trạng thái Đồng ý cho {count} dòng đang có của bảng Đơn nghỉ."
    ]
    text = "\n".join(found.statements)
    assert "ADD COLUMN IF NOT EXISTS state text NOT NULL DEFAULT 'soan'" in text
    assert "SET state = 'dong_y' WHERE state_at >= transaction_timestamp()" in text
    dropped = change([entity(FLOW, fields)], [old])
    assert dropped.lines == [
        "Bỏ quy trình của bảng Đơn nghỉ, trạng thái của các dòng được giữ lại."
    ]
    assert "DROP COLUMN" not in "\n".join(dropped.statements)
    [read] = re.findall(r"GRANT SELECT \(([^)]*)\)", "\n".join(dropped.statements))
    assert "state" not in read
    assert dropped.state[0].kept_states


def test_dropped_state_needs_a_replacement():
    flow = without("tu_choi", "states", without("tu_choi", "actions"))
    fields = [item for item in FIELDS if item["name"] != "ly_do_tu_choi"]
    bare = change([entity(fields=fields)], [entity(flow, fields)])
    assert [(count.kind, count.text) for count in bare.counts] == [
        (
            "problem",
            "Bảng Đơn nghỉ có {count} dòng đang ở trạng thái đã bỏ. Hãy chọn trạng thái thay thế.",
        )
    ]
    replaced = copy.deepcopy(flow)
    replaced["states"][2]["replaces"] = ["tu_choi"]
    moved = change([entity(fields=fields)], [entity(replaced, fields)])
    assert "Chuyển {count} dòng của bảng Đơn nghỉ sang trạng thái Đồng ý." in [
        count.text for count in moved.counts
    ]
    assert "UPDATE \"don\" SET state = 'dong_y' WHERE state IN ('tu_choi')" in (moved.statements)


def test_model_with_workflow_survives_storing():
    state = change([], [entity()]).state
    kept = STORED.validate_json(STORED.dump_json(state, exclude_defaults=True))

    assert kept == state
    assert model_change("nghi", kept, ENTITIES.validate_python([entity()])).statements == []


def test_one_person_becomes_many_but_not_back():
    one = [item | {"many": False} if item["name"] == "nguoi_duyet" else item for item in FIELDS]
    grown = "\n".join(change([entity(fields=one)], [entity()]).statements)

    assert (
        'TYPE text[] USING CASE WHEN "nguoi_duyet" IS NOT NULL THEN ARRAY["nguoi_duyet"] END'
        in (grown)
    )
    assert "CREATE POLICY model_read" in grown
    assert change([entity()], [entity(fields=one)]).problems == [
        "Trường Nguoi duyet của bảng Đơn nghỉ đang chọn nhiều người nên không đổi lại được thành "
        "một người."
    ]


def test_comments_are_kept_for_rows_with_a_page_of_their_own():
    line = {"name": "dong", "title": "Dòng", "fields": [field("ten")], "part_of": "don"}
    bare = entity(None, [field("ten")])

    assert problems(bare, line | {"comments": True}) == [
        ("1/comments", "Bảng con không có trang riêng nên không dùng phần trao đổi.")
    ]
    opened = change([bare], [bare | {"comments": True}])
    assert opened.lines == ["Mở phần trao đổi ở mỗi dòng của bảng Đơn nghỉ."]
    assert "CREATE TRIGGER forget AFTER DELETE" in "\n".join(opened.statements)
    closed = change([bare | {"comments": True}], [bare])
    assert closed.lines == [
        "Tắt phần trao đổi của bảng Đơn nghỉ, các trao đổi đã viết được giữ lại."
    ]


def test_final_state_may_still_be_reopened():
    again = {"name": "mo_lai", "title": "Mở lại", "from": ["dong_y"], "to": "soan"}
    flow = FLOW | {"actions": [*FLOW["actions"], again | {"by": [{"own": True}], "side": True}]}
    [found] = described(ENTITIES.validate_python([entity(flow)]))

    assert problems(entity(flow)) == []
    assert [state["end"] for state in found["workflow"]["states"]] == [False, False, True, True]


def test_description_for_pages_has_states_and_actions():
    [found] = described(ENTITIES.validate_python([entity()]))
    flow = found["workflow"]

    assert [(state["name"], state["end"]) for state in flow["states"]] == [
        ("soan", False),
        ("cho_duyet", False),
        ("dong_y", True),
        ("tu_choi", True),
    ]
    assert [(item["name"], item["from"], item["style"]) for item in flow["actions"]] == [
        ("gui", ["soan"], "primary"),
        ("duyet", ["cho_duyet"], "primary"),
        ("tu_choi", ["cho_duyet"], "danger"),
        ("tu_dong_y", ["cho_duyet"], "primary"),
        ("thu_hoi", ["cho_duyet"], "secondary"),
    ]
    [plain] = described(ENTITIES.validate_python([entity(None, [field("ten")])]))
    assert plain["workflow"] is None
