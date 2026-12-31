# SPDX-License-Identifier: Apache-2.0
import copy
import json
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from saigonos_core.automation_checks import (
    COMPUTED,
    FILES,
    MISSING,
    NEEDED,
    NO_ACTION,
    NO_DEADLINE,
    NO_EMAIL,
    NO_FIELD,
    NO_LINK,
    NO_PERSON,
    NO_STATE,
    NO_TABLE,
    NOT_LINKED,
    NOT_MOMENT,
    REPEATED,
    ROWLESS,
    ROWLESS_DOING,
    TWICE,
    UNLIKE,
)
from saigonos_core.automations import Doing, Given, Moment, Receiver
from saigonos_core.entities import Entity
from saigonos_core.entity_checks import entity_errors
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
