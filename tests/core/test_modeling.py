# SPDX-License-Identifier: Apache-2.0
import pytest
from pydantic import TypeAdapter

from saigonos_core.entities import TEXT_LENGTH, Entity
from saigonos_core.entity_checks import entity_errors
from saigonos_core.modeling import Model, described

ENTITIES = TypeAdapter(list[Entity])
ACCESS = [{"roles": ["kho.quan-ly"], "allow": ["read", "create", "update", "delete"]}]
CHOICES = [{"value": "moi", "title": "Mới"}, {"value": "cu", "title": "Cũ"}]


def field(name, kind="text", **options):
    return {"name": name, "title": name.replace("_", " ").capitalize(), "type": kind} | options


def table(name, *fields, **options):
    access = {} if "part_of" in options else {"access": ACCESS}
    title = name.replace("_", " ").capitalize()
    return {"name": name, "title": title, "fields": list(fields)} | access | options


ORDER = table(
    "phieu",
    field("ten"),
    field("ngay", "date"),
    field("han", "date"),
    field("tong", "rollup", rollup={"table": "dong", "take": "sum", "field": "tien"}),
    field("thue", "formula", formula="tong * 0.1"),
)
LINE = table(
    "dong",
    field("hang", "reference", entity="hang"),
    field("so_luong", "integer"),
    field("tien", "formula", formula="so_luong * hang.gia"),
    part_of="phieu",
)
LINE_ALONE = table("dong", field("so", "integer"), field("tien", "number"), part_of="phieu")
GOODS = table(
    "hang", field("ten"), field("gia", "number"), field("loai", "choice", choices=CHOICES)
)


def changed(entity, *fields, **options):
    kept = [item for item in entity["fields"] if item["name"] not in {f["name"] for f in fields}]
    return entity | {"fields": [*kept, *fields]} | options


def problems(*entities):
    found = ENTITIES.validate_python(list(entities))
    return [
        ("/".join(str(part) for part in error["loc"]), str(error["ctx"]["problem"]))
        if "problem" in (error.get("ctx") or error["type"].context or {})
        else error
        for error in map(plain, entity_errors(found, None))
    ]


def plain(error):
    return {"loc": error["loc"], "type": error["type"], "ctx": error["type"].context}


def test_model_with_parts_formulas_and_rollups_is_right():
    assert problems(ORDER, LINE, GOODS) == []


FLAWS = {
    "bang-con-cua-bang-con": (
        [ORDER, LINE, table("chi_tiet", field("ten"), part_of="dong"), GOODS],
        "2/part_of",
        "Bảng cha phải là một bảng khác và không phải bảng con.",
    ),
    "bang-con-co-quyen": (
        [ORDER, LINE | {"access": ACCESS}, GOODS],
        "1/access",
        "Bảng con có quyền theo bảng cha nên không khai quyền riêng.",
    ),
    "bang-khong-co-quyen": (
        [ORDER, LINE, GOODS | {"access": []}],
        "2/access",
        "Bảng chưa cấp quyền cho role nào.",
    ),
    "them-ma-khong-xem": (
        [ORDER | {"access": [{"roles": ["kho.khach"], "allow": ["create"]}]}, LINE, GOODS],
        "0/access",
        "Role kho.khach thêm được dòng có bảng con nên phải có cả quyền read.",
    ),
    "cong-thuc-sai": (
        [changed(ORDER, field("thue", "formula", formula="tong * phi")), LINE, GOODS],
        "0/fields/4/formula",
        "Không dùng được trường phi trong công thức này.",
    ),
    "cong-thuc-vong": (
        [
            changed(
                GOODS,
                field("mot", "formula", formula="hai + 1"),
                field("hai", "formula", formula="mot + 1"),
            )
        ],
        "0/fields/3/formula",
        "Trường Mot, Hai tính vòng lẫn nhau.",
    ),
    "tong-vong": (
        [
            changed(
                ORDER,
                field(
                    "cao_nhat",
                    "rollup",
                    rollup={"table": "phieu", "link": "goc", "take": "max", "field": "cao_nhat"},
                ),
                field("goc", "reference", entity="phieu"),
            ),
            LINE,
            GOODS,
        ],
        "0/fields/5/rollup",
        "Trường Cao nhat tính vòng lẫn nhau.",
    ),
    "tong-thieu-lien-ket": (
        [
            changed(GOODS, field("so_lan", "rollup", rollup={"table": "dong", "take": "count"})),
            ORDER,
            LINE,
        ],
        "0/fields/3/rollup",
        "Hãy chọn trường liên kết của bảng Dong trỏ về bảng này.",
    ),
    "tong-cua-chu": (
        [
            changed(
                ORDER,
                field("tong", "rollup", rollup={"table": "dong", "take": "sum", "field": "hang"}),
            ),
            LINE,
            GOODS,
        ],
        "0/fields/4/rollup",
        "Trường Hang không tính được theo cách này.",
    ),
    "dem-co-truong": (
        [
            changed(
                ORDER,
                field("tong", "rollup", rollup={"table": "dong", "take": "count", "field": "tien"}),
            ),
            LINE,
            GOODS,
        ],
        "0/fields/4/rollup",
        "Cách đếm dòng không cần trường, các cách khác cần chọn trường để tính.",
    ),
    "tong-theo-hom-nay": (
        [
            changed(LINE, field("ngay_giao", "date")),
            changed(
                ORDER,
                field(
                    "tre",
                    "rollup",
                    rollup={
                        "table": "dong",
                        "take": "count",
                        "where": [{"field": "ngay_giao", "op": "<", "value": "today"}],
                    },
                ),
            ),
            GOODS,
        ],
        "1/fields/5/rollup",
        "Điều kiện này không dùng được ngày hiện tại và người đang thao tác, vì kết quả chỉ được "
        "tính lại khi dòng thay đổi.",
    ),
    "hien-theo-truong-sau": (
        [
            table(
                "hang",
                field("ten", show_when=[{"field": "gia", "op": "filled"}]),
                field("gia", "number"),
            )
        ],
        "0/fields/0/show_when/0",
        "Điều kiện hiện trường chỉ xét được các trường đứng trước nó trên form.",
    ),
    "ghep-khac-loai": (
        [
            changed(
                GOODS,
                field("nguoi", "person"),
                field(
                    "tong",
                    "rollup",
                    rollup={
                        **{"table": "phieu", "take": "count"},
                        "match": [{"field": "nguoi", "to": "ngay"}],
                    },
                ),
            ),
            ORDER,
            LINE,
        ],
        "0/fields/4/rollup",
        "Trường Nguoi và trường Ngay không cùng loại nên không ghép được.",
    ),
    "ghep-truong-la": (
        [
            changed(
                GOODS,
                field(
                    "tong",
                    "rollup",
                    rollup={
                        **{"table": "phieu", "take": "count"},
                        "match": [{"field": "gia", "to": "owner"}],
                    },
                ),
            ),
            ORDER,
            LINE,
        ],
        "0/fields/3/rollup",
        "Không ghép được trường gia với trường owner.",
    ),
    "ten-trung-ho-ten": (
        [table("hang", field("nguoi", "person"), field("nguoi_name"))],
        "0/fields/1/name",
        "Lõi dùng tên nguoi_name để lưu họ tên của trường person. Hãy đặt tên khác.",
    ),
    "quyen-theo-truong-khong-phai-nguoi": (
        [GOODS | {"access": [{"roles": ["kho.khach"], "allow": ["read"], "person": "ten"}]}],
        "0/access/0/person",
        "Bảng không có trường ten kiểu person.",
    ),
    "hai-quy-tac-trung-ten": (
        [
            GOODS
            | {
                "rules": [
                    {
                        "name": "a",
                        "kind": "check",
                        "message": "A.",
                        "check": [{"field": "ten", "op": "filled"}],
                    },
                    {
                        "name": "a",
                        "kind": "check",
                        "message": "B.",
                        "check": [{"field": "gia", "op": "filled"}],
                    },
                ]
            }
        ],
        "0/rules/1/name",
        'Quy tắc "a" được khai báo hai lần.',
    ),
    "khong-trung-truong-dai": (
        [
            table(
                "hang",
                field("mo_ta", "long_text"),
                rules=[{"name": "a", "kind": "unique", "message": "A.", "fields": ["mo_ta"]}],
            )
        ],
        "0/rules/0/fields/0",
        "Không có trường mo_ta dùng được cho quy tắc này.",
    ),
    "khong-trung-theo-bang-khac": (
        [
            ORDER,
            changed(
                LINE,
                rules=[
                    {
                        "name": "a",
                        "kind": "unique",
                        "message": "A.",
                        "fields": ["hang"],
                        "when": [{"field": "hang.loai", "value": "moi"}],
                    }
                ],
            ),
            GOODS,
        ],
        "1/rules/0/when",
        "Điều kiện chỉ dùng được trường của chính bảng này.",
    ),
    "trung-gio-khac-loai": (
        [
            table(
                "dat",
                field("phong"),
                field("tu", "date"),
                field("den", "datetime"),
                rules=[
                    {
                        "name": "a",
                        "kind": "no_overlap",
                        "message": "A.",
                        "fields": ["phong"],
                        "start": "tu",
                        "end": "den",
                    }
                ],
            )
        ],
        "0/rules/0/start",
        "Lúc bắt đầu và lúc kết thúc phải là hai trường cùng loại ngày hoặc ngày giờ.",
    ),
}


@pytest.mark.parametrize(("entities", "place", "expected"), FLAWS.values(), ids=FLAWS)
def test_each_flaw_is_told_at_its_place(entities, place, expected):
    assert (place, expected) in problems(*entities)


def model(*entities):
    return Model(ENTITIES.validate_python(list(entities)))


def test_formulas_are_computed_after_the_ones_they_use():
    found = model(
        table(
            "hang",
            field("ba", "formula", formula="hai + mot"),
            field("hai", "formula", formula="mot * 2"),
            field("mot", "formula", formula="gia + 1"),
            field("gia", "number"),
        )
    )

    assert [item.name for item in found.order(found.entities["hang"])] == ["mot", "hai", "ba"]


def test_rule_waits_for_lines_only_when_it_depends_on_them():
    rules = [
        {
            "name": "som",
            "kind": "check",
            "message": "A.",
            "check": [{"field": "ngay", "op": "filled"}],
        },
        {
            "name": "muon",
            "kind": "check",
            "message": "B.",
            "check": [{"field": "thue", "op": ">", "value": 0}],
        },
    ]
    found = model(ORDER | {"rules": rules}, LINE, GOODS)
    entity = found.entities["phieu"]

    assert [found.settled(entity, rule) for rule in entity.rules] == [False, True]


def test_person_who_made_the_row_is_known_everywhere():
    match = [{"field": "nguoi", "to": "owner"}]
    fields = (
        field("nguoi", "person"),
        field("khac_nguoi", "formula", formula='IF(nguoi = owner, "Tự làm", "Làm thay")'),
        field("ghi_chu", "formula", formula='owner & " và " & nguoi'),
        field("so_dong", "rollup", rollup={"table": "phieu", "take": "count", "match": match}),
    )
    rule = {"name": "a", "kind": "unique", "message": "A.", "fields": ["owner"]}
    same = {"name": "b", "kind": "check", "message": "B."}
    same |= {"check": [{"field": "nguoi", "op": "!=", "other": "owner"}]}

    assert problems(table("hang", *fields, rules=[rule, same]), ORDER, LINE_ALONE) == []


def test_kind_of_rollup_follows_its_source():
    latest = field(
        "ngay_cuoi",
        "rollup",
        rollup={"table": "phieu", "link": "goc", "take": "max", "field": "ngay"},
    )
    link = field("goc", "reference", entity="phieu")
    found = model(changed(ORDER, latest, link), LINE, GOODS)
    entity = found.entities["phieu"]

    assert found.kind(entity, entity.field("ngay_cuoi")) == "date"
    assert found.kind(entity, entity.field("tong")) == "number"


def test_description_for_pages_spells_out_what_browser_needs():
    access = [{"roles": ["kho.quan-ly"], "allow": ["update"], "own": True}]
    rule = {"name": "co_ten", "kind": "check", "message": "Thiếu tên."}
    order = ORDER | {
        "access": access,
        "rules": [rule | {"check": [{"field": "ten", "op": "filled"}]}],
    }

    phieu, dong, _ = described(ENTITIES.validate_python([order, LINE, GOODS]))

    assert (phieu["name"], phieu["label"], phieu["parts"], phieu["part_of"]) == (
        "phieu",
        "ten",
        ["dong"],
        None,
    )
    assert phieu["access"] == [
        {
            **{"roles": ["kho.quan-ly"], "allow": ["read", "update"]},
            **{"own": True, "unit": False, "person": None},
        }
    ]
    assert phieu["fields"][0]["max_length"] == TEXT_LENGTH
    assert phieu["rules"][0]["check"] == [{"field": "ten", "op": "filled"}]
    assert (dong["part_of"], dong["linked"]) == ("phieu", {"hang": ["gia"]})
    money = dong["fields"][2]
    assert (money["result"], money["decimals"], money["given"]) == (
        "number",
        2,
        ["so_luong", "hang.gia"],
    )
    assert money["tree"]["op"] == "*"
