# SPDX-License-Identifier: Apache-2.0
import re

import pytest
from pydantic import TypeAdapter

from saigonos_core.entities import Entity
from saigonos_core.model_sql import Stored, model_change

ENTITIES = TypeAdapter(list[Entity])
MANAGER, STAFF = "kho.quan-ly", "kho.nhan-vien"
ACCESS = [
    {"roles": [MANAGER], "allow": ["read", "create", "update", "delete"]},
    {"roles": [STAFF], "allow": ["read", "create"], "own": True},
]
CHOICES = [{"value": "moi", "title": "Mới"}, {"value": "cu", "title": "Cũ"}]


def field(name, kind="text", **options):
    return {"name": name, "title": name.replace("_", " ").capitalize(), "type": kind} | options


def table(name, *fields, **options):
    access = {} if "part_of" in options else {"access": ACCESS}
    title = name.replace("_", " ").capitalize()
    return {"name": name, "title": title, "fields": list(fields)} | access | options


GOODS = table("hang", field("ten"), field("gia", "number"))
LINE = table(
    "dong",
    field("hang", "reference", entity="hang"),
    field("so_luong", "integer"),
    field("tien", "formula", formula="so_luong * hang.gia"),
    part_of="phieu",
)
ORDER = table(
    "phieu",
    field("ten"),
    field("tong", "rollup", rollup={"table": "dong", "take": "sum", "field": "tien"}),
    field("thue", "formula", formula="tong * 0.1"),
)
ALL = (ORDER, LINE, GOODS)


def change(old, new):
    state = model_change("kho", [], ENTITIES.validate_python(list(old))).state
    return model_change("kho", state, ENTITIES.validate_python(list(new)))


def script(*entities):
    return ";\n".join(change((), entities).statements)


def routine(text, name):
    found = re.search(rf'CREATE OR REPLACE FUNCTION "{name}"\(\).*?\$program\$;', text, re.S)
    return found and found[0]


def altered(entity, *fields, **options):
    fresh = {item["name"]: item for item in fields}
    kept = [fresh.pop(item["name"], item) for item in entity["fields"]]
    return entity | {"fields": [*kept, *fresh.values()]} | options


def without(entity, name):
    return entity | {"fields": [item for item in entity["fields"] if item["name"] != name]}


def test_plain_table_needs_no_function():
    text = script(GOODS)

    assert "CREATE OR REPLACE FUNCTION" not in text
    assert "CREATE TRIGGER turn BEFORE INSERT OR UPDATE OR DELETE" in text


def test_nobody_is_granted_a_computed_column():
    text = script(
        *ALL,
        altered(
            GOODS,
            field("ma", "code", pattern="H{number:3}"),
        )
        | {"name": "ma"},
    )

    assert 'GRANT INSERT ("ten") ON "phieu"' in text
    assert 'GRANT INSERT (parent, position, "hang", "so_luong") ON "dong"' in text
    assert 'GRANT UPDATE (position, "hang", "so_luong") ON "dong"' in text
    assert 'GRANT INSERT ("ten", "gia") ON "ma"' in text


def test_lines_follow_their_parent():
    text = script(*ALL)

    assert 'FOREIGN KEY (parent) REFERENCES "phieu" (id) ON DELETE CASCADE' in text
    assert (
        'CREATE POLICY model_read ON "dong" FOR SELECT USING (EXISTS (SELECT FROM "phieu" AS '
        'whole WHERE whole.id = "dong".parent))' in text
    )
    writing = re.search(r'CREATE POLICY model_create ON "dong".*', text)[0]
    assert f"((SELECT core.has_role('{MANAGER}')))" in writing
    assert "whole.owner = (SELECT core.uid())" in writing
    assert "AND whole.created_at = now()" in writing
    assert (
        "SELECT core.save_row('\"kho\".\"phieu\"', ARRAY['dong'], id, seen, data, lines);" in text
    )


def test_linked_value_is_read_again_only_when_its_inputs_change():
    body = routine(script(*ALL), "dong_compute")

    assert 'SELECT target."gia" INTO "link_hang" FROM "kho"."hang" AS target' in body
    assert (
        'ROW(NEW."so_luong", NEW."hang") IS DISTINCT FROM ROW(OLD."so_luong", OLD."hang")' in body
    )
    assert 'NEW."tien" := OLD."tien";' in body
    assert "OLD." not in routine(script(*ALL), "phieu_compute")


def test_lines_update_total_and_time_of_parent_once_per_statement():
    text = script(*ALL)
    body = routine(text, "dong_rollup")

    assert 'SET ("tong", updated_at) = ROW(fresh."tong", now())' in body
    assert 'coalesce(sum(source."tien"), 0) AS "tong"' in body
    assert re.findall(r"CREATE TRIGGER (rollup_\w+) AFTER (\w+)", text) == [
        ("rollup_insert", "INSERT"),
        ("rollup_update", "UPDATE"),
        ("rollup_delete", "DELETE"),
    ]
    assert 'FOR EACH ROW EXECUTE FUNCTION "dong_rollup"' not in text


def rule(kind, **options):
    return {"name": "mot", "kind": kind, "message": "Không đạt 'quy tắc'."} | options


def test_check_on_total_waits_for_the_lines():
    late = rule("check", check=[{"field": "thue", "op": ">", "value": 0}])
    early = rule("check", check=[{"field": "ten", "op": "filled"}]) | {"name": "hai"}
    text = script(ORDER | {"rules": [late, early]}, LINE, GOODS)

    assert "CREATE CONSTRAINT TRIGGER settled AFTER INSERT OR UPDATE" in text
    assert "MESSAGE = 'Không đạt ''quy tắc''.', CONSTRAINT = 'phieu_mot_rule'" in routine(
        text, "phieu_settled"
    )
    assert "phieu_hai_rule" in routine(text, "phieu_compute")
    assert "phieu_mot_rule" not in routine(text, "phieu_compute")


def test_unique_rule_has_index_over_rows_it_applies_to():
    when = [{"field": "loai", "value": "moi"}]
    fields = (field("ten"), field("loai", "choice", choices=CHOICES))
    text = script(table("hang", *fields, rules=[rule("unique", fields=["ten", "loai"], when=when)]))

    assert (
        'CREATE UNIQUE INDEX "hang_mot_rule" ON "hang" (md5("ten"), "loai") WHERE '
        """coalesce("loai" = 'moi', false) AND "ten" IS NOT NULL AND "loai" IS NOT NULL""" in text
    )


@pytest.mark.parametrize(
    ("options", "key"),
    [
        ({"type": "reference", "entity": "phong"}, """int8range("moc", "moc", '[]')"""),
        ({"type": "date"}, """daterange("moc", "moc", '[]')"""),
        ({"type": "boolean"}, """int8range("moc"::integer, "moc"::integer, '[]')"""),
        (
            {"type": "text"},
            """int8range(hashtextextended("moc", 0), hashtextextended("moc", 0), '[]')""",
        ),
    ],
    ids=["lien-ket", "ngay", "co-khong", "chu"],
)
def test_overlap_rule_has_exclusion_constraint(options, key):
    fields = (field("moc") | options, field("tu", "date"), field("den", "date"))
    booking = table(
        "dat", *fields, rules=[rule("no_overlap", fields=["moc"], start="tu", end="den")]
    )
    text = script(booking, table("phong", field("ten")))

    assert (
        f'ADD CONSTRAINT "dat_mot_rule" EXCLUDE USING gist ({key} WITH =, '
        """(CASE WHEN NOT ("den" < "tu") THEN daterange("tu", "den", '[]') END) WITH &&)""" in text
    )
    assert "MESSAGE = 'Den không được trước Tu.'" in routine(text, "dat_compute")


def test_changed_formula_recalculates_rows_from_lines_up_to_parent():
    fresh = altered(LINE, field("tien", "formula", formula="so_luong * hang.gia * 2"))

    found = change(ALL, (ORDER, fresh, GOODS))

    steps = found.statements
    updates = [item for item in steps if item.startswith("UPDATE")]
    assert found.lines == ["Đổi cách tính trường Tien (tien) của bảng Dong."]
    assert [count.text for count in found.counts] == [
        "Tính lại trường Tien cho {count} dòng của bảng Dong.",
        "Tính lại trường Tong cho {count} dòng của bảng Phieu.",
        "Tính lại trường Thue cho {count} dòng của bảng Phieu.",
    ]
    assert updates[0] == 'UPDATE "dong" SET "tien" = "tien"'
    assert updates[1].startswith('UPDATE "phieu" AS target SET "tong" = (SELECT ')
    assert "SET LOCAL saigonos.recalculating = ',dong.tien,phieu.tong,phieu.thue,'" in steps
    paused = steps.index('ALTER TABLE "dong" DISABLE TRIGGER USER')
    resumed = steps.index('ALTER TABLE "dong" ENABLE TRIGGER USER')
    assert paused < steps.index(updates[0]) < resumed
    assert steps[-1] == "SET LOCAL saigonos.recalculating = ','"


def test_unrelated_change_recalculates_nothing():
    found = change(ALL, (altered(ORDER, field("ghi_chu", "long_text")), LINE, GOODS))

    assert not any("recalculating" in item and "SET" in item for item in found.statements)
    assert found.counts == []


def test_formula_with_new_kind_replaces_its_column():
    found = change(ALL, (altered(ORDER, field("thue", "formula", formula="tong > 0")), LINE, GOODS))

    assert 'ALTER TABLE "phieu" DROP COLUMN "thue"' in found.statements
    assert 'ALTER TABLE "phieu" ADD COLUMN "thue" boolean' in found.statements


def test_dropped_formula_leaves_nothing_behind():
    found = change(ALL, (without(ORDER, "thue"), LINE, GOODS))

    assert found.lines == ["Bỏ trường Thue (thue) khỏi bảng Phieu."]
    assert 'ALTER TABLE "phieu" DROP COLUMN "thue"' in found.statements
    assert found.state[0].hidden_fields == []
    assert found.statements[0] == 'DROP TRIGGER IF EXISTS compute ON "phieu"'


def test_code_added_later_numbers_old_rows_in_order():
    found = change([GOODS], [altered(GOODS, field("ma", "code", pattern="H{number:3}"))])

    [fill] = [item for item in found.statements if item.startswith("DO ")]
    assert 'WHERE "ma" IS NULL ORDER BY id LOOP' in fill
    assert found.counts[0].text == "Cấp mã ở trường Ma cho {count} dòng của bảng Hang."
    assert found.counts[0].query.endswith("WHERE true")


@pytest.mark.parametrize(
    ("kind", "statement"),
    [
        ("choice", """UPDATE "hang" SET "loai" = 'moi' WHERE "loai" IN ('cu')"""),
        (
            "multi_choice",
            'UPDATE "hang" SET "loai" = ARRAY(SELECT DISTINCT CASE WHEN value IN (\'cu\') THEN '
            "'moi' ELSE value END FROM unnest(\"loai\") AS value ORDER BY 1) "
            "WHERE \"loai\" && ARRAY['cu']",
        ),
    ],
    ids=["mot", "nhieu"],
)
def test_dropped_choice_is_counted_and_replaced(kind, statement):
    old = table("hang", field("loai", kind, choices=CHOICES))
    gone = table("hang", field("loai", kind, choices=CHOICES[:1]))
    moved = table("hang", field("loai", kind, choices=[CHOICES[0] | {"replaces": ["cu"]}]))

    [problem] = change([old], [gone]).counts
    found = change([old], [moved])

    assert (problem.kind, "đang chọn giá trị đã bỏ" in problem.text) == ("problem", True)
    assert statement in found.statements
    assert [(count.kind, count.text) for count in found.counts] == [
        ("line", "Chuyển {count} dòng của bảng Hang sang lựa chọn Mới ở trường Loai."),
        ("problem", problem.text),
    ]
    before, after = (item for item in found.statements if ' CONSTRAINT "' in item)
    assert found.statements.index(before) < found.statements.index(statement)
    assert found.statements.index(statement) < found.statements.index(after)


def test_new_rule_warns_about_old_rows_unless_it_needs_a_new_field():
    check = [{"field": "gia", "op": ">", "value": 0}]
    known = GOODS | {"rules": [rule("check", check=check)]}
    unknown = altered(GOODS, field("ton", "integer")) | {
        "rules": [rule("check", check=[{"field": "ton", "op": ">", "value": 0}])]
    }

    [count] = change([GOODS], [known]).counts

    assert count.kind == "warning"
    assert count.text == (
        "Bảng Hang có {count} dòng cũ không đạt quy tắc sau và được giữ nguyên. "
        "Không đạt 'quy tắc'."
    )
    assert change([GOODS], [unknown]).counts == []


def test_parent_of_installed_table_cannot_change():
    free = {key: value for key, value in LINE.items() if key != "part_of"} | {"access": ACCESS}
    own_total = without(without(ORDER, "thue"), "tong")

    found = change((own_total, LINE, GOODS), (own_total, free, GOODS))

    assert found.problems == [
        "Bảng Dong đã được cài đặt nên không đổi được bảng cha. Hãy thêm một bảng mới."
    ]
    assert found.statements == []


def test_hidden_table_stops_its_programs_and_starts_them_when_shown():
    whole = without(without(ORDER, "thue"), "tong")
    hidden = change((whole, LINE, GOODS), (whole, GOODS))
    shown = model_change("kho", hidden.state, ENTITIES.validate_python([whole, LINE, GOODS]))

    for name in ("turn", "compute", "rollup_insert", "rollup_update", "rollup_delete"):
        assert f'DROP TRIGGER IF EXISTS {name} ON "dong"' in hidden.statements
    assert hidden.state[-1].programs == {}
    assert routine(";\n".join([*shown.statements, ""]), "dong_compute")
    assert 'UPDATE "dong" SET "tien" = "tien"' in shown.statements


def test_model_of_older_core_gets_its_programs_without_touching_rows():
    old = [Stored(entity=ENTITIES.validate_python([GOODS])[0])]

    found = model_change("kho", old, ENTITIES.validate_python([GOODS]))

    assert found.lines == []
    assert "CREATE TRIGGER turn" in found.statements[0]
    assert not any(item.startswith(("UPDATE", "ALTER")) for item in found.statements)
    assert set(found.state[0].programs) == {"turn", "rights"}
