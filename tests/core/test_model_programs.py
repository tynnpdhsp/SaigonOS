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


def test_code_that_restarts_each_year_may_repeat():
    yearly = altered(GOODS, field("ma", "code", pattern="{number:2:year}"))
    plain = altered(GOODS, field("ma", "code", pattern="H{number:3}"))
    index = 'CREATE UNIQUE INDEX "hang_ma_unique" ON "hang" ("ma" COLLATE "C")'

    added, kept = change([GOODS], [yearly]), change([GOODS], [plain])
    turned, back = change([plain], [yearly]), change([yearly], [plain])

    assert index in kept.statements and index in back.statements
    assert index not in added.statements
    assert 'DROP INDEX "hang_ma_unique"' in turned.statements
    assert any("trùng giá trị" in count.text for count in back.counts)
    assert 'IF NEW."ma" IS NULL THEN' in "\n".join(added.statements)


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


def test_model_of_older_core_gets_programs_and_unit_of_each_owner_quietly():
    old = [Stored(entity=ENTITIES.validate_python([GOODS])[0])]

    found = model_change("kho", old, ENTITIES.validate_python([GOODS]))

    assert found.lines == []
    assert set(found.state[0].programs) == {
        "turn",
        "seen",
        "figures",
        "history",
        "keep",
        "deleted",
        "restore",
        "import",
        "rights",
        "owner_unit",
    }
    assert found.statements[2:6] == [
        'ALTER TABLE "hang" ADD COLUMN IF NOT EXISTS owner_unit text DEFAULT core.unit()',
        'ALTER TABLE "hang" DISABLE TRIGGER USER',
        'UPDATE "hang" SET owner_unit = core.unit_of(owner) WHERE owner_unit IS NULL',
        'ALTER TABLE "hang" ENABLE TRIGGER USER',
    ]
    assert model_change("kho", found.state, ENTITIES.validate_python([GOODS])).statements == []


REQUEST = table(
    "don",
    field("ten"),
    field("nguoi_duyet", "person", role=MANAGER, required=True),
    field("so_ngay", "number"),
    field("nam", "integer"),
    field("giay_to", "file", many=True),
    field("da_duyet", "boolean", required=True, default=False, editors=[MANAGER]),
)
BALANCE = table(
    "phep",
    field("nguoi", "person", required=True),
    field("nam", "integer"),
    field(
        "da_nghi",
        "rollup",
        rollup={
            **{"table": "don", "take": "sum", "field": "so_ngay"},
            "match": [{"field": "nguoi", "to": "owner"}, {"field": "nam", "to": "nam"}],
        },
    ),
)


def test_person_is_stored_with_name_that_nobody_writes():
    text = script(REQUEST)

    assert '"nguoi_duyet" text NOT NULL,\n    "nguoi_duyet_name" text COLLATE "vi-x-icu",' in text
    grant = re.search(r'GRANT INSERT \((.*?)\) ON "don"', text)[1]
    assert '"nguoi_duyet"' in grant
    assert "_name" not in grant
    assert """coalesce("ten", '') || ' ' || coalesce("nguoi_duyet_name", '')""" in text
    body = routine(text, "don_compute")
    assert f"""core.person_name(NEW."nguoi_duyet", '{MANAGER}')""" in body
    name = '"people_don_nguoi_duyet"'
    assert f"SELECT * FROM core.app_people({name}.q, '{MANAGER}', {name}.most);" in text


BOX = table("hop", field("ten"), field("cac_hang", "reference", entity="hang", many=True))


def test_links_to_many_rows_are_kept_by_triggers():
    counted = altered(
        GOODS,
        field("so_hop", "rollup", rollup={"table": "hop", "link": "cac_hang", "take": "count"}),
    )
    text = script(BOX, counted)

    assert '"cac_hang" bigint[]' in text
    assert 'CHECK (cardinality("cac_hang") <= 50)' in text
    assert 'CREATE INDEX "hop_cac_hang_idx" ON "hop" USING gin ("cac_hang")' in text
    assert "FOREIGN KEY" not in text
    assert 'CREATE TRIGGER linked AFTER DELETE ON "hang"' in text
    assert """source."cac_hang" @> ARRAY[OLD.id]""" in routine(text, "hang_linked")
    assert """CONSTRAINT = 'hop_cac_hang_ref'""" in routine(text, "hop_compute")
    assert 'unnest(row."cac_hang")' in routine(text, "hop_rollup")
    assert 'source."cac_hang" @> ARRAY[goal.id]' in routine(text, "hop_rollup")


def test_link_to_one_row_becomes_link_to_many_but_not_back():
    one = altered(BOX, field("cac_hang", "reference", entity="hang"))
    wider = change((one, GOODS), (BOX, GOODS))
    text = ";\n".join(wider.statements)

    assert 'DROP CONSTRAINT "hop_cac_hang_ref"' in text
    assert 'USING CASE WHEN "cac_hang" IS NOT NULL THEN ARRAY["cac_hang"] END' in text
    assert text.index("bigint[]") < text.index("USING gin")
    assert wider.problems == []
    [problem] = change((BOX, GOODS), (one, GOODS)).problems
    assert problem.startswith("Trường Cac hang của bảng Hop đang chọn nhiều dòng")


def test_deleted_rows_are_kept_for_those_who_may_delete_them():
    text = script(*ALL)

    kept = 'CREATE TRIGGER keep BEFORE DELETE ON "phieu" FOR EACH ROW EXECUTE FUNCTION '
    assert f"{kept}core.keep_row('dong')" in text
    assert "core.keep_row()" in text
    assert text.count("CREATE TRIGGER keep") == 2
    listed = re.search(r'CREATE FUNCTION "deleted_phieu".*?\$program\$;', text, re.S)[0]
    assert MANAGER in listed
    assert STAFF not in listed
    restore = re.search(r'CREATE FUNCTION "restore_phieu".*?\$program\$;', text, re.S)[0]
    assert "SET LOCAL saigonos.restoring = ',phieu,dong,'" in restore
    assert '{"phieu": ["thue"], "dong": ["tien"]}' in restore


def test_restored_line_keeps_what_it_took_from_the_linked_row():
    body = routine(script(*ALL), "dong_compute").split("RETURN NEW;")[0]

    assert "TG_OP = 'INSERT' AND strpos(" in body
    assert "',dong,') > 0 THEN" in body
    taken = body[body.index("IF strpos(") :]
    assert "',dong.tien,') > 0 THEN" in taken
    assert 'SELECT target."gia" INTO "link_hang"' in taken
    assert "OLD." not in body


def test_import_finds_rows_only_by_fields_that_never_repeat():
    code = field("so", "code", pattern="P-{year}-{number:3}")
    yearly = field("so_nam", "code", pattern="{number:2:year}/P")
    text = script(altered(ORDER, code, yearly, field("ma", unique=True)), LINE, GOODS)

    called = "SELECT core.import_rows"
    lines = "ARRAY['dong']::text[], ARRAY['dong']::text[]"
    assert (
        f"""{called}('"kho"."phieu"', '"kho"."phieu"', {lines}, ARRAY['so', 'ma']::text[]""" in text
    )
    none = ", ".join(["ARRAY[]::text[]"] * 3)
    assert f"""{called}('"kho"."hang"', '"kho"."hang"', {none}, key, items)""" in text
    assert "import_dong" not in text


def test_files_are_linked_to_their_row():
    text = script(REQUEST)

    assert 'CONSTRAINT "don_giay_to_files" CHECK (jsonb_array_length("giay_to") <= 20)' in text
    assert 'NEW."giay_to" := core.attached(NEW."giay_to", ' in routine(text, "don_compute")
    assert (
        "PERFORM core.link_files('don', coalesce(NEW.id, OLD.id), 'giay_to', NEW.\"giay_to\");"
        in routine(text, "don_files")
    )
    single = script(table("don", field("anh", "file")))
    assert 'CHECK (jsonb_array_length("anh") <= 1)' in single


def test_field_with_editors_is_guarded_except_for_the_system():
    body = routine(script(REQUEST), "don_compute")

    assert f"AND core.uid() IS NOT NULL AND NOT (core.has_role('{MANAGER}')) THEN" in body
    assert "(CASE WHEN TG_OP = 'UPDATE' THEN OLD.\"da_duyet\" ELSE false END)" in body
    assert "MESSAGE = 'Vai trò của bạn không được nhập hoặc sửa trường Da duyet.'" in body


def test_scopes_become_conditions_of_policies():
    access = [
        {"roles": [MANAGER], "allow": ["read"], "unit": True},
        {"roles": [STAFF], "allow": ["read"], "person": "nguoi_duyet"},
        {"roles": [STAFF], "allow": ["read"], "own": True},
    ]
    policy = re.search(r"CREATE POLICY model_read .*", script(REQUEST | {"access": access}))[0]

    assert "AND owner_unit = (SELECT core.unit())" in policy
    assert 'AND "nguoi_duyet" = (SELECT core.uid())' in policy
    assert "AND owner = (SELECT core.uid())" in policy


def test_total_matched_by_person_and_year_follows_both_tables():
    text = script(REQUEST, BALANCE)
    on = 'source."owner" = {0}."nguoi" AND source."nam" = {0}."nam"'

    assert (
        'NEW."da_nghi" := (SELECT coalesce(sum(source."so_ngay"), 0) FROM "kho"."don" AS source '
        f"WHERE {on.format('NEW')});" in routine(text, "phep_compute")
    )
    body = routine(text, "don_rollup")
    assert f'LEFT JOIN "kho"."don" AS source ON {on.format("goal")}' in body
    assert 'jsonb_build_array(row."owner", row."nam")' in body
    changed_rollup = altered(
        BALANCE,
        field(
            "da_nghi",
            "rollup",
            rollup={
                **{"table": "don", "take": "count"},
                "match": [{"field": "nguoi", "to": "owner"}],
            },
        ),
    )
    [update] = [
        item
        for item in change((REQUEST, BALANCE), (REQUEST, changed_rollup)).statements
        if item.startswith('UPDATE "phep"')
    ]
    assert update == (
        'UPDATE "phep" AS target SET "da_nghi" = (SELECT count(source.id) FROM "don" AS source '
        'WHERE source."owner" = target."nguoi")'
    )


def test_history_reads_names_of_people_and_lines_have_none():
    assert "ARRAY['ten', 'nguoi_duyet_name', 'so_ngay', 'nam', 'giay_to', 'da_duyet']" in script(
        REQUEST
    )
    assert '"history_dong"' not in script(*ALL)
    assert '"seen_dong"' in script(*ALL)
