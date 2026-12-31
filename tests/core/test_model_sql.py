# SPDX-License-Identifier: Apache-2.0
import json

import pytest

from saigonos_core.entities import ENTITY_LENGTH, Entity
from saigonos_core.model_columns import ACCENTED, PLAIN
from saigonos_core.model_sql import STORED, model_change
from saigonos_core.patterns import FIELD_LENGTH

MANAGER, STAFF = "thiet-bi.quan-ly", "thiet-bi.nhan-vien"
ALL = [{"roles": [MANAGER], "allow": ["read", "create", "update", "delete"]}]
CHOICES = [{"value": "tot", "title": "Tốt"}, {"value": "hong", "title": "Hỏng"}]


def field(name="ten", **changes):
    return {"name": name, "title": "Tên"} | changes


def entity(*fields, name="phong", access=ALL, **changes):
    values = {"name": name, "title": "Phòng", "fields": list(fields) or [field()]}
    return Entity.model_validate(values | {"access": access} | changes)


def change(old, new):
    return model_change("thiet_bi", model_change("thiet_bi", [], old).state, new)


def entities(state):
    return [item.entity for item in state]


def altered(before, after):
    found = change([entity(*before)], [entity(*after)])
    assert found.problems == []
    rights = ("DROP POLICY", "CREATE POLICY", "GRANT", "REVOKE", "SET ", "DROP FUN", "CREATE FUN")
    return [item for item in found.statements if not item.startswith(rights)], found


def test_new_entity_gets_table_rules_rights_and_triggers():
    rooms = entity(field("ma", required=True, unique=True, max_length=20), field(), name="phong")
    broken = entity(
        field("tom_tat", required=True),
        field("phong", type="reference", entity="phong"),
        field("muc", type="choice", choices=CHOICES, default="tot"),
        field("so", type="integer", min=1, max=5),
        name="bao_hong",
        access=[
            {"roles": [MANAGER], "allow": ["read", "update"]},
            {"roles": [MANAGER, STAFF], "allow": ["create", "delete"], "own": True},
        ],
    )

    found = change([], [broken, rooms])
    script = ";\n".join(found.statements)

    assert found.problems == []
    assert found.lines == [
        "Thêm bảng Phòng (bao_hong) có 4 trường.",
        "Thêm bảng Phòng (phong) có 2 trường.",
    ]
    assert entities(found.state) == [broken, rooms]
    for expected in (
        '"ma" text COLLATE "vi-x-icu" NOT NULL,',
        'CREATE UNIQUE INDEX "phong_ma_unique" ON "phong" ("ma" COLLATE "C")',
        """CHECK ("ma" = btrim("ma") AND "ma" <> '' AND length("ma") <= 20)""",
        """CONSTRAINT "bao_hong_muc_choice" CHECK ("muc" IN ('tot', 'hong'))""",
        """"muc" text DEFAULT 'tot'::text,""",
        'CONSTRAINT "bao_hong_so_range" CHECK ("so" >= 1 AND "so" <= 5)',
        'ALTER TABLE "bao_hong" ENABLE ROW LEVEL SECURITY',
        'ON "phong" FOR EACH ROW EXECUTE FUNCTION core.audit()',
        'ON "phong" FOR EACH ROW EXECUTE FUNCTION core.touch_row()',
        'ON "phong" FOR EACH STATEMENT EXECUTE FUNCTION core.take_turn()',
        'GRANT INSERT ("tom_tat", "phong", "muc", "so") ON "bao_hong" TO "thiet_bi_user"',
        'GRANT UPDATE ("ma", "ten") ON "phong" TO "thiet_bi_user"',
        'GRANT SELECT ON "phong" TO "thiet_bi_user"',
    ):
        assert expected in script
    link = script.index('REFERENCES "phong" (id)')
    assert script.index('CREATE TABLE "phong"') < link


def test_policies_join_rules_and_keep_own_rows():
    access = [
        {"roles": [MANAGER], "allow": ["read"]},
        {"roles": [MANAGER, STAFF], "allow": ["create", "delete"], "own": True},
    ]
    statements = change([], [entity(access=access)]).statements
    both = f"((SELECT core.has_role('{MANAGER}')) OR (SELECT core.has_role('{STAFF}')))"
    own = f"({both} AND owner = (SELECT core.uid()))"

    policies = [item for item in statements if item.startswith("CREATE POLICY")]

    assert policies == [
        'CREATE POLICY model_read ON "phong" FOR SELECT '
        f"USING ((SELECT core.has_role('{MANAGER}')) OR {own})",
        f'CREATE POLICY model_create ON "phong" FOR INSERT WITH CHECK ({own})',
        f'CREATE POLICY model_delete ON "phong" FOR DELETE USING ({own})',
    ]
    assert not any("GRANT UPDATE" in item for item in statements)


def test_unchanged_model_has_no_statement():
    found = change([entity()], [entity()])

    assert (found.statements, found.lines, found.problems, found.counts) == ([], [], [], [])
    assert found.state == change([], [entity()]).state


def test_text_in_statements_is_quoted():
    [create, *_] = change([], [entity(field(default="Phòng 'A'"))]).statements

    assert """DEFAULT 'Phòng ''A'''::text""" in create


def test_new_field_is_added_with_its_default_and_enters_search():
    statements, found = altered([field()], [field(), field("mo_ta", required=True, default="Chưa")])

    assert statements[0] == (
        """ALTER TABLE "phong" ADD COLUMN "mo_ta" text COLLATE "vi-x-icu" """
        """NOT NULL DEFAULT 'Chưa'::text"""
    )
    assert "phong_mo_ta_text" in statements[1]
    assert statements[2] == 'ALTER TABLE "phong" DROP COLUMN search_text'
    assert """coalesce("ten", '') || ' ' || coalesce("mo_ta", '')""" in statements[3]
    assert found.lines == ["Thêm trường Tên (mo_ta) vào bảng Phòng."]


@pytest.mark.parametrize(
    ("before", "needed", "reason"),
    [
        ([field()], field("ma", required=True), "Hãy đặt giá trị mặc định cho trường này."),
        ([field()], field(required=True), "Hãy đặt giá trị mặc định cho trường này."),
        (
            [field()],
            field("phong", type="reference", entity="phong_cha", required=True),
            "Hãy bỏ bắt buộc, cài đặt, điền đủ các dòng này rồi mới đặt bắt buộc.",
        ),
    ],
    ids=["truong-moi", "truong-cu", "lien-ket"],
)
def test_required_field_counts_rows_without_value(before, needed, reason):
    parent = entity(name="phong_cha")
    after = [needed] if needed["name"] == "ten" else [*before, needed]

    found = change([entity(*before), parent], [entity(*after), parent])

    [count] = found.counts
    assert (found.problems, count.kind) == ([], "problem")
    assert count.text == (
        "Trường Tên là bắt buộc nhưng bảng Phòng có {count} dòng chưa có giá trị. " + reason
    )


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            {"type": "integer", "default": 1},
            {"type": "number", "default": 1.5},
            ["TYPE numeric", "SET DEFAULT 1.5"],
        ),
        (
            {"max_length": 10},
            {"max_length": 20},
            ['DROP CONSTRAINT "phong_ten_text"', 'ADD CONSTRAINT "phong_ten_text"'],
        ),
        ({"unique": True}, {}, ['DROP INDEX "phong_ten_unique"']),
        ({}, {"unique": True}, ['CREATE UNIQUE INDEX "phong_ten_unique"']),
        ({"required": True}, {}, ["DROP NOT NULL"]),
        ({"default": "a"}, {}, ["DROP DEFAULT"]),
        (
            {},
            {"type": "long_text"},
            [
                'DROP CONSTRAINT "phong_ten_text"',
                'ADD CONSTRAINT "phong_ten_text"',
                "DROP COLUMN search_text",
                "ADD COLUMN search_text",
            ],
        ),
    ],
    ids=[
        "integer-sang-number",
        "dai-hon",
        "bo-unique",
        "them-unique",
        "bo-bat-buoc",
        "bo-mac-dinh",
        "long-text",
    ],
)
def test_changed_rules_alter_column(old, new, expected):
    statements, found = altered([field(**old)], [field(**new)])

    assert len(statements) == len(expected)
    assert all(part in statement for part, statement in zip(expected, statements, strict=True))
    assert found.lines == ["Đổi quy tắc của trường Tên (ten) trong bảng Phòng."]


def test_field_that_becomes_required_fills_old_rows_first():
    found = change([entity()], [entity(field(required=True, default="Chưa rõ"))])

    assert [item for item in found.statements if "saigonos." not in item][1:] == [
        """ALTER TABLE "phong" ALTER COLUMN "ten" SET DEFAULT 'Chưa rõ'::text""",
        """UPDATE "phong" SET "ten" = 'Chưa rõ'::text WHERE "ten" IS NULL""",
        'ALTER TABLE "phong" ALTER COLUMN "ten" SET NOT NULL',
    ]
    assert [count.text for count in found.counts] == [
        "Điền giá trị mặc định vào trường Tên cho {count} dòng của bảng Phòng."
    ]


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ({}, {"type": "integer"}, "đang có kiểu text, không đổi được sang integer."),
        ({"type": "number"}, {"type": "integer"}, "đang có kiểu number, không đổi được sang "),
        (
            {"type": "reference", "entity": "phong"},
            {"type": "reference", "entity": "tang"},
            "đang trỏ tới bảng phong, không đổi được sang tang.",
        ),
    ],
    ids=["text-sang-integer", "number-sang-integer", "doi-thuc-the"],
)
def test_change_that_loses_data_is_refused(old, new, reason):
    floors = entity(name="tang")

    found = change([entity(field(**old)), floors], [entity(field(**new)), floors])

    assert len(found.problems) == 1
    assert found.problems[0].startswith(f"Trường Tên của bảng Phòng {reason}")
    assert found.problems[0].endswith("Hãy thêm một trường mới.")


def test_dropped_field_is_hidden_and_comes_back_with_its_data():
    note = field("ghi_chu", required=True, default="Trống")
    hidden = change([entity(field(), note)], [entity(field())])

    assert hidden.lines == [
        "Bỏ trường Tên (ghi_chu) khỏi bảng Phòng, dữ liệu đã nhập được giữ lại."
    ]
    assert 'ALTER TABLE "phong" ALTER COLUMN "ghi_chu" DROP NOT NULL' in hidden.statements
    assert not any('DROP COLUMN "' in statement for statement in hidden.statements)
    assert (
        "GRANT SELECT (id, owner, owner_name, owner_unit, created_at, updated_at, search_text, "
        '"ten") ON "phong" TO "thiet_bi_user"'
    ) in hidden.statements
    assert [item.name for item in hidden.state[0].hidden_fields] == ["ghi_chu"]

    shown = model_change("thiet_bi", hidden.state, [entity(field(), note)])

    assert shown.lines == ["Dùng lại trường Tên (ghi_chu) của bảng Phòng cùng dữ liệu cũ."]
    assert (
        """UPDATE "phong" SET "ghi_chu" = 'Trống'::text WHERE "ghi_chu" IS NULL"""
        in shown.statements
    )
    assert 'GRANT SELECT ON "phong" TO "thiet_bi_user"' in shown.statements
    assert not any('ADD COLUMN "' in statement for statement in shown.statements)
    assert shown.state == change([], [entity(field(), note)]).state


def test_dropped_entity_is_hidden_and_comes_back_with_its_data():
    hidden = change([entity(), entity(name="tang")], [entity()])

    assert hidden.lines == ["Bỏ bảng Phòng (tang), dữ liệu đã nhập được giữ lại."]
    assert hidden.statements[-1] == 'REVOKE ALL ON "tang" FROM "thiet_bi_user"'
    assert not any("DROP TABLE" in statement for statement in hidden.statements)
    assert model_change("thiet_bi", hidden.state, [entity()]).state == hidden.state

    shown = model_change("thiet_bi", hidden.state, [entity(), entity(name="tang")])

    assert shown.lines == ["Dùng lại bảng Phòng (tang) cùng dữ liệu cũ."]
    assert 'GRANT SELECT ON "tang" TO "thiet_bi_user"' in shown.statements
    assert not any("CREATE TABLE" in statement for statement in shown.statements)


def test_changed_access_replaces_policies():
    access = [{"roles": [STAFF], "allow": ["read"]}]

    found = change([entity()], [entity(access=access)])

    assert found.lines == ["Đổi quyền của bảng Phòng."]
    assert found.statements == [
        'DROP TRIGGER IF EXISTS keep ON "phong"',
        'DROP FUNCTION IF EXISTS "deleted_phong"()',
        'DROP FUNCTION IF EXISTS "restore_phong"(bigint)',
        *(f'DROP POLICY IF EXISTS model_{right} ON "phong"' for right in ("read", "create")),
        *(f'DROP POLICY IF EXISTS model_{right} ON "phong"' for right in ("update", "delete")),
        'REVOKE ALL ON "phong" FROM "thiet_bi_user"',
        'CREATE POLICY model_read ON "phong" FOR SELECT '
        f"USING ((SELECT core.has_role('{STAFF}')))",
        'GRANT SELECT ON "phong" TO "thiet_bi_user"',
    ]


def test_changed_words_are_told_and_run_no_statement():
    choices = [CHOICES[0] | {"color": "green"}, CHOICES[1]]
    old = entity(field(), field("muc", type="choice", choices=CHOICES))
    new = entity(field(hint="Tên đầy đủ."), field("muc", type="choice", choices=choices))

    assert change([old], [new]).lines == ["Đổi cách hiển thị của bảng Phòng."]
    assert change([old], [new]).statements == []
    assert change([old], [entity(*old.fields, title="Buồng")]).lines == [
        "Đổi cách hiển thị của bảng Buồng."
    ]


PAY = field("luong", title="Lương", type="number", viewers=[MANAGER])
STAFF_READS = [{"roles": [STAFF], "allow": ["read"], "own": True}]
VIEW = 'CREATE VIEW "phong_view" WITH (security_barrier = true) AS'


def test_restricted_field_is_read_through_a_view():
    signer = field("nguoi", title="Người ký", type="person", viewers=[MANAGER, STAFF])
    found = change([], [entity(field(), PAY, signer, access=STAFF_READS)])
    [view] = [item for item in found.statements if item.startswith(VIEW)]
    [read] = [item for item in found.statements if item.startswith("GRANT SELECT (")]
    manager, staff = (f"(SELECT core.has_role('{role}'))" for role in (MANAGER, STAFF))

    assert f'CASE WHEN {manager} THEN "luong" END AS "luong"' in view
    assert f'CASE WHEN {manager} OR {staff} THEN "nguoi_name" END AS "nguoi_name"' in view
    assert view.endswith(f"WHERE ({staff} AND owner = (SELECT core.uid()))")
    assert '"ten"' in read and "owner_name" in read
    assert "luong" not in read and "nguoi" not in read
    assert 'GRANT SELECT ON "phong_view" TO "thiet_bi_user"' in found.statements
    [search] = [item for item in found.statements if "GENERATED ALWAYS AS (" in item]
    assert '"nguoi_name"' not in search.split("search_text")[1]


def test_part_reads_through_the_rights_of_its_whole():
    line = entity(field(), PAY, name="dong", part_of="phong", access=[])
    found = change([], [entity(access=STAFF_READS), line])

    [view] = [item for item in found.statements if item.startswith('CREATE VIEW "dong_view"')]

    assert view.endswith(
        'WHERE EXISTS (SELECT FROM "thiet_bi"."phong" AS whole WHERE whole.id = "dong".parent '
        f"AND (((SELECT core.has_role('{STAFF}')) AND whole.owner = (SELECT core.uid()))))"
    )


def order(statements, *starts):
    return [next(i for i, item in enumerate(statements) if item.startswith(s)) for s in starts]


def test_views_step_aside_while_columns_change():
    flow = {
        "states": [{"name": "moi", "title": "Mới"}, {"name": "xong", "title": "Xong"}],
        "actions": [
            {"name": "gui", "title": "Gửi", "from": ["moi"], "to": "xong", "by": [{"own": True}]}
        ],
    }
    line = entity(field(), PAY, name="dong", part_of="phong", access=[])
    old = [entity(field(), PAY, workflow=flow), line]
    new = [entity(field(type="long_text"), PAY, workflow=flow), line]

    found = change(old, new).statements

    steps = (
        'DROP FUNCTION IF EXISTS "waiting_phong"()',
        'DROP VIEW IF EXISTS "phong_view"',
        "ALTER TABLE",
        'CREATE VIEW "phong_view"',
        'CREATE FUNCTION "thiet_bi"."waiting_phong"()',
    )
    assert order(found, *steps) == sorted(order(found, *steps))
    steps = ('DROP VIEW IF EXISTS "dong_view"', "ALTER TABLE", 'CREATE VIEW "dong_view"')
    assert order(found, *steps) == sorted(order(found, *steps))
    assert sum(item.startswith("CREATE VIEW") for item in found) == 2


def test_view_leaves_with_the_last_restricted_field():
    found = change([entity(field(), PAY)], [entity(field(), PAY | {"viewers": []})])

    assert 'DROP VIEW IF EXISTS "phong_view"' in found.statements
    assert 'GRANT SELECT ON "phong" TO "thiet_bi_user"' in found.statements
    assert not [item for item in found.statements if item.startswith("CREATE VIEW")]
    assert 'DROP TRIGGER IF EXISTS "viewers_luong" ON "phong"' in found.statements
    assert found.lines == ["Đổi quy tắc của trường Lương (luong) trong bảng Phòng."]


def test_longest_names_fit_postgresql():
    name, column = "b" * ENTITY_LENGTH, "t" * FIELD_LENGTH

    statements = change([], [entity(field(column, unique=True), name=name)]).statements

    assert f'"{name}_{column}_unique"' in "\n".join(statements)
    assert len(f"{name}_{column}_unique") <= 63


def test_stored_model_survives_json():
    state = change([entity(field(), field("so", type="integer"))], [entity()]).state

    assert STORED.validate_json(STORED.dump_json(state, exclude_defaults=True)) == state
    assert json.loads(STORED.dump_json(state, exclude_defaults=True))[0]["hidden_fields"]


def test_search_folds_every_accented_letter():
    assert len(ACCENTED) == len(PLAIN) == 67
    assert set(PLAIN) == set("aeiouyd")


def test_table_without_text_has_empty_search_column():
    [create, *_] = change([], [entity(field("ky", type="date"))]).statements

    assert "search_text text GENERATED ALWAYS AS (''::text) VIRTUAL" in create
