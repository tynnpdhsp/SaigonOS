# SPDX-License-Identifier: Apache-2.0
import copy
import json
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from saigonos_core.automation_checks import (
    AI_PATH,
    COMPUTED,
    FILES,
    MISSING,
    NEEDED,
    NO_ACTION,
    NO_CALL,
    NO_DEADLINE,
    NO_EMAIL,
    NO_FIELD,
    NO_LINK,
    NO_MODEL,
    NO_PERSON,
    NO_PROMPT,
    NO_SERVICE,
    NO_STATE,
    NO_TABLE,
    NOT_LINKED,
    NOT_MOMENT,
    REPEATED,
    ROWLESS,
    ROWLESS_DOING,
    SENT,
    TWICE,
    UNLIKE,
    service_flaws,
)
from saigonos_core.automations import Doing, Given, Moment, Receiver
from saigonos_core.entities import Entity
from saigonos_core.entity_checks import entity_errors
from saigonos_core.manifest import ExternalService
from saigonos_core.model_sql import model_change
from saigonos_core.modeling import described

LOANS = json.loads(Path(__file__).parents[1].joinpath("automations.json").read_text("utf-8"))
ENTITIES = TypeAdapter(list[Entity])
MANAGER, KEEPER, STAFF = LOANS["roles"]
ITEM, LOAN, LOG = 0, 1, 2
NOTIFY = {"kind": "notify", "to": [{"roles": [MANAGER]}], "title": "Có việc"}
WRITE = {"kind": "add", "table": "nhat_ky", "values": [{"field": "noi_dung", "value": "Có"}]}
CREATED = {"event": "create"}
DAILY = {"event": "schedule", "every": "day", "once": True}


def loans(**automations):
    entities = copy.deepcopy(LOANS["entities"])
    for name, items in automations.items():
        next(item for item in entities if item["name"] == name)["automations"] = items
    return entities


def one(on=CREATED, do=NOTIFY, **options):
    steps = do if isinstance(do, list) else [do]
    return {"name": "viec", "title": "Việc", "on": on, "do": steps} | options


def problems(entities):
    return [
        ("/".join(map(str, error["loc"])), error["type"].message())
        for error in entity_errors(ENTITIES.validate_python(entities), set(LOANS["roles"]))
    ]


def script(entities):
    return ";\n".join(model_change("muon_do", [], ENTITIES.validate_python(entities)).statements)


def routine(text, name):
    return re.search(rf'FUNCTION ("muon_do"\.)?"{name}"\(.*?\$program\$;', text, re.S)[0]


def test_sample_app_has_no_problem():
    assert problems(LOANS["entities"]) == []


@pytest.mark.parametrize(
    ("kind", "content"),
    [
        (Moment, {"event": "create", "states": ["moi"]}),
        (Moment, {"event": "state"}),
        (Moment, {"event": "day", "days": -1}),
        (Moment, {"event": "schedule"}),
        (Moment, {"event": "schedule", "every": "week"}),
        (Moment, {"event": "schedule", "every": "week", "on_day": 8}),
        (Moment, {"event": "schedule", "every": "month"}),
        (Moment, {"event": "schedule", "every": "day", "at": "24:00"}),
        (Moment, {"event": "day", "field": "han_tra", "days": 366}),
        (Receiver, {}),
        (Receiver, {"own": True, "person": "giu"}),
        (Receiver, {"email": "email", "unit": True}),
        (Given, {"field": "ten"}),
        (Given, {"field": "ten", "value": "a", "clear": True}),
        (Doing, {"kind": "notify", "title": "Không gửi cho ai"}),
        (Doing, {"kind": "notify", "to": [{"own": True}]}),
        (Doing, {"kind": "set"}),
        (Doing, {"kind": "add", "values": []}),
        (Doing, {"kind": "act", "action": "giao", "title": "Thừa"}),
    ],
)
def test_each_part_uses_exactly_what_its_kind_needs(kind, content):
    with pytest.raises(ValidationError):
        kind.model_validate(content)


def test_group_alone_is_a_receiver():
    assert Doing(kind="notify", title="Báo nhóm", group=True).to == []


@pytest.mark.parametrize(
    ("table", "item", "place", "text"),
    [
        (
            "do_dung",
            one({"event": "change", "fields": ["mau"]}),
            "on/fields/0",
            NO_FIELD.format(name="mau"),
        ),
        (
            "do_dung",
            one({"event": "state", "states": ["moi"]}),
            "on/states/0",
            NO_STATE.format(name="moi"),
        ),
        (
            "phieu",
            one({"event": "late", "states": ["moi"]}),
            "on/states/0",
            NO_DEADLINE.format(name="Mới"),
        ),
        (
            "phieu",
            one({"event": "day", "field": "so"}),
            "on/field",
            NOT_MOMENT.format(name="so"),
        ),
        (
            "phieu",
            one(do=NOTIFY | {"title": "Phiếu {so_phieu}"}),
            "do/0/title",
            NO_FIELD.format(name="so_phieu"),
        ),
        (
            "phieu",
            one(do=NOTIFY | {"to": [{"person": "ghi_chu"}]}),
            "do/0/to/0/person",
            NO_PERSON.format(name="ghi_chu"),
        ),
        (
            "phieu",
            one(do=NOTIFY | {"to": [{"email": "ghi_chu"}]}),
            "do/0/to/0/email",
            NO_EMAIL.format(name="ghi_chu"),
        ),
        ("phieu", one(DAILY, NOTIFY | {"to": [{"own": True}]}), "do/0/to/0", ROWLESS),
        ("phieu", one(DAILY, NOTIFY | {"title": "Phiếu {so}"}), "do/0/title", ROWLESS),
        ("phieu", one(DAILY, {"kind": "act", "action": "giao"}), "do/0", ROWLESS_DOING),
        (
            "phieu",
            one(DAILY, when=[{"field": "ghi_chu", "value": "gấp"}]),
            "when",
            ROWLESS,
        ),
        (
            "phieu",
            one(do=WRITE | {"table": "so_cai"}),
            "do/0/table",
            NO_TABLE.format(name="so_cai"),
        ),
        (
            "phieu",
            one(do=WRITE | {"values": []}),
            "do/0/values",
            MISSING.format(table="Nhật ký", title="Nội dung"),
        ),
        (
            "phieu",
            one(do=WRITE | {"values": WRITE["values"] * 2}),
            "do/0/values/1/field",
            REPEATED.format(title="Nội dung"),
        ),
        (
            "phieu",
            one(do=WRITE | {"values": [{"field": "noi_dung", "clear": True}]}),
            "do/0/values/0",
            NEEDED.format(title="Nội dung"),
        ),
        (
            "phieu",
            one(do=WRITE | {"values": [*WRITE["values"], {"field": "do_dung", "row": True}]}),
            "do/0/values/1",
            NOT_LINKED.format(title="Đồ dùng"),
        ),
        (
            "phieu",
            one(do=WRITE | {"values": [*WRITE["values"], {"field": "ngay", "copy": "so"}]}),
            "do/0/values/1",
            UNLIKE.format(title="Ngày"),
        ),
        (
            "phieu",
            one(do=WRITE | {"values": [{"field": "noi_dung", "formula": "do_dung.gia * 2"}]}),
            "do/0/values/0",
            UNLIKE.format(title="Nội dung"),
        ),
        (
            "phieu",
            one(do={"kind": "set", "values": [{"field": "so", "value": "PM-1"}]}),
            "do/0/values/0",
            COMPUTED.format(title="Số"),
        ),
        (
            "phieu",
            one(do={"kind": "set", "link": "ghi_chu", "values": [{"field": "gia", "value": 1}]}),
            "do/0/link",
            NO_LINK.format(name="ghi_chu"),
        ),
        (
            "phieu",
            one(do={"kind": "set", "link": "do_dung", "values": [{"field": "gia", "value": -1}]}),
            "do/0/values/0",
            "Giá trị của Giá nằm ngoài khoảng từ min đến max.",
        ),
        (
            "phieu",
            one(do={"kind": "act", "action": "huy"}),
            "do/0/action",
            NO_ACTION.format(name="huy"),
        ),
    ],
    ids=lambda value: value if isinstance(value, str) and value.isascii() else "",
)
def test_each_flaw_is_told_at_its_place(table, item, place, text):
    at = [entity["name"] for entity in LOANS["entities"]].index(table)
    assert problems(loans(**{table: [item]})) == [(f"{at}/automations/0/{place}", text)]


def test_names_are_not_repeated_and_files_are_not_given():
    entities = loans(phieu=[one(), one()])
    assert problems(entities) == [("1/automations/1/name", TWICE.format(name="viec"))]
    entities[LOG]["fields"].append({"name": "anh", "title": "Ảnh", "type": "file"})
    entities[LOAN]["automations"] = [
        one(do=WRITE | {"values": [*WRITE["values"], {"field": "anh", "value": "a"}]})
    ]
    assert problems(entities) == [("1/automations/0/do/0/values/1", FILES.format(title="Ảnh"))]


def test_action_needing_a_person_is_not_performed_by_the_system():
    entities = loans(phieu=[one(do={"kind": "act", "action": "giao"})])
    entities[LOAN]["workflow"]["actions"][0]["note"] = "required"
    [(place, text)] = problems(entities)
    assert place == "1/automations/0/do/0/action"
    assert "cần người điền thêm" in text


def test_rows_start_automations_after_the_change_is_complete():
    text = script(LOANS["entities"])
    started = routine(text, "phieu_automated")
    assert 'CREATE CONSTRAINT TRIGGER then_automate AFTER INSERT OR UPDATE ON "phieu"' in text
    assert "DEFERRABLE INITIALLY DEFERRED" in text
    assert "IF TG_OP = 'INSERT' THEN" in started
    assert "NEW.state_at IS DISTINCT FROM OLD.state_at AND NEW.state IN ('dang_muon')" in started
    assert "'state.' || core.step_key(NEW.state_at)" in started
    assert "'nhac'" not in started, "việc theo ngày chạy từ vòng lặp của service core"
    changed = routine(text, "do_dung_automated")
    assert 'ROW(NEW."tinh_trang") IS DISTINCT FROM ROW(OLD."tinh_trang")' in changed


def test_text_shows_titles_of_choices_links_and_people():
    told = routine(script(LOANS["entities"]), "run_do_dung_bao_hong")
    assert "WHEN 'hong' THEN 'Hỏng'" in told
    assert 'row."giu_name"' in told
    assert "core.number_text(row.\"gia\") || ' đồng'" in told
    assert "core.row_link('do_dung', row.id), true, true)" in told
    received = routine(script(LOANS["entities"]), "run_phieu_da_nhan")
    assert "ARRAY[row.owner]" in received
    assert 'ARRAY[row."email"]' in received
    assert "AND hat.unit = row.owner_unit" in received


def test_changed_and_added_rows_are_marked_to_stop_loops():
    text = script(LOANS["entities"])
    given = routine(text, "run_phieu_dang_muon")
    assert "PERFORM core.touch('do_dung', row.\"do_dung\", run);" in given
    assert "SET LOCAL saigonos.acting = 'on';" in given
    assert 'IF row."do_dung" IS NOT NULL THEN' in given
    added = routine(text, "run_do_dung_bao_hong")
    assert "PERFORM core.touch('nhat_ky', made, run);" in added
    assert '"owner_name"' not in added.partition("VALUES")[2]
    alone = routine(text, "run_phieu_tong_hop")
    assert "SELECT * INTO row" not in alone
    assert "core.unit()" not in alone


def test_rows_of_a_day_are_found_by_date_and_condition():
    text = script(LOANS["entities"])
    due = routine(text, "rows_phieu_nhac")
    assert 'row."han_tra" = day - (-1)' in due
    assert "row.state" in due.replace('"', "")
    assert "rows_phieu_tong_hop" not in text


def test_late_automations_run_with_the_deadline():
    entities = loans(phieu=[one({"event": "late", "states": ["moi"]})])
    entities[LOAN]["workflow"]["states"][0]["deadline"] = {"after": 2}
    assert problems(entities) == []
    assert "PERFORM core.automate('phieu', 'viec', 'Việc'" in routine(script(entities), "due_phieu")


def test_dropped_automation_leaves_nothing_behind():
    old = ENTITIES.validate_python(LOANS["entities"])
    state = model_change("muon_do", [], old).state
    change = model_change("muon_do", state, ENTITIES.validate_python(loans(phieu=[])))
    text = ";\n".join(change.statements)
    for name in ("run_phieu_da_nhan", "rows_phieu_nhac", "phieu_automated"):
        assert f'DROP FUNCTION IF EXISTS "{name}"' in text
    assert 'DROP TRIGGER IF EXISTS then_automate ON "phieu"' in text
    assert any("tự động" in line for line in change.lines)


def test_page_only_learns_that_the_app_sends_notices():
    entities = ENTITIES.validate_python(LOANS["entities"])
    public = described(entities)
    assert [entity["tells"] for entity in public] == [True, True, False, True]
    assert all("automations" not in entity for entity in public)
    preview = described(entities, preview=True)
    assert [len(entity["automations"]) for entity in preview] == [2, 7, 1, 1]
    [_, added] = preview[ITEM]["automations"][0]["do"]
    assert added["values"][1]["read"]["result"] == "text"


ASK = {"kind": "call", "service": "ai", "method": "POST", "path": "/chat"}


def test_call_splits_automation_into_two_functions():
    call = ASK | {
        "json": {"hoi": "Xem {ten} của {giu}"},
        "results": [{"field": "so_lan", "path": "so"}, {"field": "ten", "path": "ten"}],
    }
    text = script(loans(do_dung=[one(do=[NOTIFY, call, NOTIFY])], phieu=[]))

    first, second = (routine(text, f"{name}_do_dung_viec") for name in ("run", "run2"))
    assert first.index("auto.%s.1") < first.index("PERFORM core.ask_service(run, 2, ")
    assert "auto.%s.3" not in first
    assert "'giu', jsonb_build_object('value', row.\"giu\", 'text', row.\"giu_name\")" in first
    assert "(item bigint, run bigint, answer jsonb)" in second
    assert "(answer ->> 'so_lan')::bigint, (answer ->> 'ten')::text" in second
    assert "PERFORM core.touch('do_dung', row.id, run);" in second
    assert "auto.%s.3" in second and "auto.%s.1" not in second


def test_dropped_call_removes_its_second_function():
    before = ENTITIES.validate_python(loans(do_dung=[one(do=[ASK, NOTIFY])]))
    state = model_change("muon_do", [], before).state
    after = ENTITIES.validate_python(loans(do_dung=[one()]))

    text = ";\n".join(model_change("muon_do", state, after).statements)

    assert 'DROP FUNCTION IF EXISTS "run1_do_dung_viec"(bigint, bigint, jsonb)' in text


@pytest.mark.parametrize(
    ("parts", "place", "text"),
    [
        ({"path": "/chat/{khac}"}, "", NO_FIELD.format(name="khac")),
        ({"json": {"a": ["{khac}"]}}, "", NO_FIELD.format(name="khac")),
        ({"results": [{"field": "khac", "path": "a"}]}, "/results/0/field", "khac"),
        ({"results": [{"field": "giu", "path": "a"}]}, "/results/0/field", "Người giữ"),
        ({"results": [{"field": "ten", "path": "a"}] * 2}, "/results/1/field", "hai lần"),
    ],
    ids=["duong-dan", "noi-dung", "truong-la", "kieu-nguoi", "hai-lan"],
)
def test_flaw_of_call_is_told_at_its_place(parts, place, text):
    [(where, said)] = problems(loans(do_dung=[one(do=ASK | parts)]))

    assert where == f"0/automations/0/do/0{place}"
    assert text in said


def test_restricted_field_is_not_sent_outside():
    entities = loans(do_dung=[one(do=ASK | {"json": {"a": "{gia}"}})])
    price = next(field for field in entities[ITEM]["fields"] if field["name"] == "gia")
    price["viewers"] = [MANAGER]

    assert ("0/automations/0/do/0", SENT.format(title="Giá")) in problems(entities)


def test_one_time_automation_has_no_row_to_send():
    assert problems(loans(do_dung=[one(DAILY, ASK)])) == [("0/automations/0/do/0", ROWLESS_DOING)]


@pytest.mark.parametrize(
    ("parts", "text"),
    [
        ({"method": None}, "cần có method và path"),
        ({"path": None}, "cần có method và path"),
        ({"service": None}, "cần có service"),
        ({"method": "GET", "json": {"a": 1}}, "không có nội dung json"),
        ({"json": {"a": "x" * 20001}}, "dài tối đa 20000 ký tự"),
        ({"title": "Có việc"}, "không dùng title"),
        ({"path": "chat"}, "should match pattern"),
        ({"results": [{"field": "ten", "path": "a..b"}]}, "should match pattern"),
    ],
    ids=["cach-goi", "duong-dan", "service", "get-co-json", "qua-dai", "thua", "sai", "vi-tri"],
)
def test_call_has_exactly_its_own_parts(parts, text):
    with pytest.raises(ValidationError, match=text):
        Doing.model_validate(ASK | parts)


def test_call_keeps_json_name_when_saved_again():
    call = ASK | {"json": {"a": "{ten}"}}

    assert Doing.model_validate(call).model_dump(exclude_defaults=True) == call
    assert Doing.model_validate(call | {"path": "/a/{ten}?b={gia}"}).places == ["ten", "gia"]


SERVICE = {
    "name": "ai",
    "url": "https://ai.example.com",
    "key": "MUON_DO_AI_KEY",
    "header": "Authorization",
    "calls": [{"method": "POST", "path": "/chat"}, {"method": "GET", "path": "/mau/*"}],
}


@pytest.mark.parametrize(
    ("parts", "services", "found"),
    [
        ({}, [SERVICE], []),
        ({"method": "GET", "path": "/mau/{ten}?a=1"}, [SERVICE], []),
        ({}, [], [("service", NO_SERVICE.format(name="ai"))]),
        (
            {"path": "/mau/{ten}"},
            [SERVICE],
            [("path", NO_CALL.format(name="ai", method="POST", path="/mau/{ten}"))],
        ),
    ],
    ids=["dung", "co-truong", "chua-khai", "khong-cho-goi"],
)
def test_call_needs_service_that_app_declares(parts, services, found):
    entities = ENTITIES.validate_python(loans(do_dung=[one(do=[NOTIFY, ASK | parts])], phieu=[]))
    services = [ExternalService.model_validate(service) for service in services]

    flaws = [(path, text) for path, text in service_flaws(entities, services)]

    assert flaws == [((0, "automations", 0, "do", 1, place), text) for place, text in found]


@pytest.mark.parametrize(
    ("content", "text"),
    [
        ({"model": "", "messages": [{"role": "user", "content": "Tóm tắt"}]}, NO_MODEL),
        ({"model": "m", "messages": [{"role": "user", "content": ""}]}, NO_PROMPT),
        ({"model": "m", "messages": []}, NO_PROMPT),
        ({"model": "m", "messages": [{"role": "user", "content": "Tóm tắt {ten}"}]}, None),
    ],
    ids=["thieu-mo-hinh", "yeu-cau-trong", "khong-co-yeu-cau", "du"],
)
def test_question_to_ai_is_complete(content, text):
    found = problems(loans(do_dung=[one(do=ASK | {"path": AI_PATH, "json": content})]))

    assert found == ([("0/automations/0/do/0/json", text)] if text else [])
