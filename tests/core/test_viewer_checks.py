# SPDX-License-Identifier: Apache-2.0
import json

import pytest
from pydantic import TypeAdapter

from saigonos_core.entities import Entity
from saigonos_core.entity_checks import entity_errors
from saigonos_core.manifest import check_app

ENTITIES = TypeAdapter(list[Entity])
PAY, HEAD, CLERK = "luong.ke-toan", "luong.truong", "luong.van-thu"
FULL = [{"roles": [CLERK], "allow": ["read", "create", "update"]}]
STATES = [{"name": "soan", "title": "Soạn"}, {"name": "xong", "title": "Xong"}]
DONE = {"name": "gui", "title": "Gửi", "from": ["soan"], "to": "xong", "by": [{"own": True}]}
SEEN = {"viewers": [PAY]}
LEAKED = (
    "Trường {} lấy giá trị từ trường {} mà chỉ một số vai trò được xem. Hãy giới hạn người xem của "
    "trường {} trong các vai trò đó."
)
GUESSED = (
    "Trường {0} chỉ một số vai trò được xem, nên người nhập được trường {1} dò ra được giá trị qua "
    "điều kiện này. Hãy giới hạn người nhập trường {1} trong các vai trò đó."
)


def field(name, kind="text", **options):
    return {"name": name, "title": name.replace("_", " ").capitalize(), "type": kind} | options


def table(name, *fields, **options):
    access = {} if "part_of" in options else {"access": FULL}
    return {"name": name, "title": name.capitalize(), "fields": list(fields)} | access | options


STAFF = table(
    "nhan_vien",
    field("ten"),
    field("luong", "number", **SEEN),
    field("nguoi", "person"),
    field("han", "date"),
)
ROOM = table("phong", field("ten"))


def staff(*fields, **options):
    kept = [item for item in STAFF["fields"] if item["name"] not in {new["name"] for new in fields}]
    return STAFF | {"fields": [*kept, *fields]} | options


def total(**options):
    wanted = {"table": "nhan_vien", "link": "phong", "take": "count"}
    return table("phong", field("ten"), field("so", "rollup", rollup=wanted | options))


def flow(*states, **options):
    return {"workflow": {"states": [*states] or STATES, "actions": [DONE | options]}}


def automation(**options):
    doing = {"kind": "notify", "to": [{"own": True}], "title": "Đã đổi"} | options
    return {
        "automations": [{"name": "bao", "title": "Báo", "on": {"event": "change"}, "do": [doing]}]
    }


def rule(*check, **options):
    values = {"name": "muc", "kind": "check", "message": "Chưa đúng.", "check": list(check)}
    return {"rules": [values | options]}


def problems(*entities):
    found = ENTITIES.validate_python(list(entities))
    return [
        ("/".join(map(str, error["loc"])), error["type"].context["problem"])
        for error in entity_errors(found, None)
    ]


LINK = field("phong", "reference", entity="phong")
HIGHER = {"field": "luong", "op": "<=", "other": "muc"}
LIMIT = field("muc", "number")
KEPT = {"editors": [PAY]}
FACTOR = field("he_so", "number")
BONUS = field("thuong", "formula", formula="luong * he_so", **SEEN)
EXTRA = field("phu", "rollup", rollup={"table": "phu_cap", "take": "sum", "field": "tien"}, **SEEN)
FUND = field(
    "quy",
    "rollup",
    rollup={"table": "nhan_vien", "link": "phong", "take": "sum", "field": "luong"},
    **SEEN,
)
CAPPED = rule({"field": "quy", "op": "<=", "value": 1000})
WITHIN = rule({"field": "luong", "op": ">=", "other": "phu"})
ABOVE = {"field": "luong", "op": ">", "other": "muc"}


def extras(*fields, **options):
    return table("phu_cap", *(fields or [field("tien", "number")]), part_of="nhan_vien", **options)


def request(limits, **link):
    fund = field("muc", "number", **SEEN)
    asked = [field("ten"), field("xin", "number", **limits), LINK | link]
    check = rule({"field": "xin", "op": "<=", "other": "phong.muc"})
    return [table("don", *asked, **check), table("phong", field("ten"), fund)]


FLAWS = {
    "cong-thuc": (
        [staff(field("thuong", "formula", formula="luong * 2"))],
        "0/fields/4/viewers",
        LEAKED.format("Thuong", "Luong", "Thuong"),
    ),
    "cong-thuc-cho-them-nguoi-xem": (
        [staff(field("thuong", "formula", formula="luong * 2", viewers=[PAY, HEAD]))],
        "0/fields/4/viewers",
        LEAKED.format("Thuong", "Luong", "Thuong"),
    ),
    "cong-thuc-qua-lien-ket": (
        [
            STAFF,
            table(
                "don",
                LINK | {"entity": "nhan_vien"},
                field("tra", "formula", formula="phong.luong"),
            ),
        ],
        "1/fields/1/viewers",
        LEAKED.format("Tra", "Luong", "Tra"),
    ),
    "cong-thuc-qua-lien-ket-bi-gioi-han": (
        [
            STAFF,
            table(
                "don",
                field("ly_do"),
                LINK | {"entity": "nhan_vien"} | SEEN,
                field("ai", "formula", formula="phong.ten"),
            ),
        ],
        "1/fields/2/viewers",
        LEAKED.format("Ai", "Phong", "Ai"),
    ),
    "tong": (
        [staff(LINK), total(take="sum", field="luong")],
        "1/fields/1/viewers",
        LEAKED.format("So", "Luong", "So"),
    ),
    "dem-theo-dieu-kien": (
        [staff(LINK), total(where=[{"field": "luong", "op": ">", "value": 5}])],
        "1/fields/1/viewers",
        LEAKED.format("So", "Luong", "So"),
    ),
    "dem-theo-lien-ket": (
        [staff(LINK | SEEN), total()],
        "1/fields/1/viewers",
        LEAKED.format("So", "Phong", "So"),
    ),
    "dieu-kien-hien": (
        [staff(field("ghi_chu", show_when=[{"field": "luong", "op": "filled"}]))],
        "0/fields/4/viewers",
        LEAKED.format("Ghi chu", "Luong", "Ghi chu"),
    ),
    "ten-cua-dong": (
        [staff(field("ma", **SEEN), label="ma")],
        "0/fields/4/viewers",
        "Trường Ma làm tên của dòng nên không giới hạn người xem được.",
    ),
    "cap-quyen": (
        [
            staff(
                field("nguoi", "person", **SEEN),
                access=[*FULL, {"roles": [HEAD], "allow": ["read"], "person": "nguoi"}],
            )
        ],
        "0/fields/3/viewers",
        "Trường Nguoi dùng để cấp quyền nên không giới hạn người xem được.",
    ),
    "nguoi-bam-nut": (
        [staff(field("nguoi", "person", **SEEN), **flow(by=[{"person": "nguoi"}]))],
        "0/fields/3/viewers",
        "Trường Nguoi dùng để cấp quyền nên không giới hạn người xem được.",
    ),
    "han-xu-ly": (
        [
            staff(
                field("han", "date", **SEEN),
                **flow(STATES[0] | {"deadline": {"field": "han"}}, STATES[1]),
            )
        ],
        "0/workflow/states/0/deadline/field",
        "Mọi người xem được dòng đều thấy hạn xử lý nên hạn không lấy từ trường Han được.",
    ),
    "quy-tac-so-hai-truong": (
        [staff(LIMIT, **rule(HIGHER))],
        "0/rules/0/check/0",
        GUESSED.format("Luong", "Muc"),
    ),
    "quy-tac-viet-nguoc": (
        [staff(LIMIT, **rule({"field": "muc", "op": ">=", "other": "luong"}))],
        "0/rules/0/check/0",
        GUESSED.format("Luong", "Muc"),
    ),
    "quy-tac-so-voi-cong-thuc": (
        [
            staff(
                LIMIT | {"name": "he_so", "title": "Hệ số"},
                field("muc", "formula", formula="he_so * 10"),
                **rule(HIGHER),
            )
        ],
        "0/rules/0/check/0",
        GUESSED.format("Luong", "Hệ số"),
    ),
    "quy-tac-so-voi-dong-lien-ket": (
        [
            staff(LINK, **rule(HIGHER | {"other": "phong.muc"})),
            table("phong", field("ten"), LIMIT),
        ],
        "0/rules/0/check/0",
        GUESSED.format("Luong", "Phong"),
    ),
    "dieu-kien-cua-nut": (
        [staff(LIMIT, **flow(when=[HIGHER]))],
        "0/workflow/actions/0/when/0",
        GUESSED.format("Luong", "Muc"),
    ),
    "quy-tac-so-voi-tong-cua-bang-con": (
        [staff(EXTRA, **WITHIN), extras()],
        "0/rules/0/check/0",
        GUESSED.format("Luong", "Tien của bảng Phu_cap"),
    ),
    "quy-tac-so-voi-so-dong-con": (
        [
            staff(field("phu", "rollup", rollup={"table": "phu_cap", "take": "count"}), **WITHIN),
            extras(),
        ],
        "0/rules/0/check/0",
        "Trường Luong chỉ một số vai trò được xem nên không so sánh được với trường Phu, vì người "
        "thêm dòng dò ra được giá trị.",
    ),
    "quy-tac-tren-cong-thuc-co-truong-de-ngo": (
        [staff(FACTOR, BONUS, **rule({"field": "thuong", "op": "<=", "value": 1000}))],
        "0/rules/0/check/0",
        GUESSED.format("Luong", "He so"),
    ),
    "quy-tac-tren-tong-ma-ai-cung-them-dong": (
        [staff(LINK), table("phong", field("ten"), FUND, **CAPPED)],
        "1/rules/0/check/0",
        GUESSED.format("Luong của bảng Nhan_vien", "Luong của bảng Nhan_vien"),
    ),
    "quy-tac-lay-tu-dong-lien-ket-luc-them": (
        request(SEEN, **KEPT),
        "0/rules/0/check/0",
        GUESSED.format("Muc của bảng Phong", "Xin"),
    ),
    "quy-tac-lay-tu-dong-lien-ket-tu-chon": (
        request(SEEN | KEPT, **SEEN),
        "0/rules/0/check/0",
        GUESSED.format("Muc của bảng Phong", "Phong"),
    ),
    "dieu-kien-cua-nut-so-voi-dong-lien-ket": (
        [
            staff(LINK | KEPT, **flow(when=[HIGHER | {"other": "phong.muc"}])),
            table("phong", field("ten"), LIMIT),
        ],
        "0/workflow/actions/0/when/0",
        GUESSED.format("Luong", "Muc của bảng Phong"),
    ),
    "nut-hoi-truong-duoc-so": (
        [staff(LIMIT | KEPT, **flow(optional=["muc"]), **rule(HIGHER))],
        "0/rules/0/check/0",
        "Trường Luong chỉ một số vai trò được xem, nên người bấm Gửi dò ra được giá trị khi điền "
        "trường Muc. Hãy bỏ trường Muc khỏi hành động này hoặc chỉ để các vai trò đó bấm.",
    ),
    "truong-bat-buoc-hien-theo-so-sanh": (
        [staff(LIMIT, field("ly_do", required=True, show_when=[ABOVE], **SEEN))],
        "0/fields/5/show_when/0",
        GUESSED.format("Luong", "Muc"),
    ),
    "thong-bao": (
        [staff(**automation(body="Lương mới là {luong}"))],
        "0/automations/0/do/0/body",
        "Trường Luong chỉ một số vai trò được xem nên không đưa vào thông báo được.",
    ),
    "viec-tu-dong-chep-gia-tri": (
        [
            staff(
                **automation(
                    kind="add",
                    to=[],
                    title=None,
                    table="phong",
                    values=[{"field": "ten", "formula": '"Lương " & luong'}],
                )
            ),
            ROOM,
        ],
        "0/automations/0/do/0/values/0",
        LEAKED.format("Ten", "Luong", "Ten"),
    ),
    "ten-bang-cua-loi": (
        [STAFF, table("nhan_vien_view", field("ten"))],
        "1/name",
        "Lõi dùng tên nhan_vien_view để đọc bảng Nhan_vien. Hãy đặt tên khác.",
    ),
}


@pytest.mark.parametrize("case", FLAWS)
def test_restricted_value_never_reaches_those_who_may_not_see_it(case):
    entities, place, text = FLAWS[case]

    assert problems(*entities) == [(place, text)]


RIGHT = {
    "cong-thuc-cung-nguoi-xem": [staff(field("thuong", "formula", formula="luong * 2", **SEEN))],
    "tong-cung-nguoi-xem": [
        staff(LINK),
        table(
            "phong",
            field("ten"),
            field(
                "quy",
                "rollup",
                rollup={"table": "nhan_vien", "link": "phong", "take": "sum", "field": "luong"},
                **SEEN,
            ),
        ),
    ],
    "quy-tac-so-voi-mot-so": [staff(**rule({"field": "luong", "op": ">", "value": 0}))],
    "quy-tac-so-voi-truong-chi-ke-toan-sua": [staff(LIMIT | {"editors": [PAY]}, **rule(HIGHER))],
    "quy-tac-so-hai-truong-cung-nguoi-xem": [staff(LIMIT | SEEN, **rule(HIGHER))],
    "quy-tac-so-voi-tong-chi-ke-toan-nhap": [
        staff(EXTRA, **WITHIN),
        extras(field("loai"), field("tien", "number", **KEPT)),
    ],
    "quy-tac-tren-cong-thuc-cua-mot-truong": [
        staff(
            field("thuong", "formula", formula="luong * 2 + 1", **SEEN),
            **rule({"field": "thuong", "op": "<=", "value": 1000}),
        )
    ],
    "quy-tac-tren-tong-chi-ke-toan-nhap": [
        staff(field("luong", "number", **SEEN, **KEPT), LINK),
        table("phong", field("ten"), FUND, **CAPPED),
    ],
    "quy-tac-so-voi-dong-lien-ket-chi-ke-toan-chon": [
        staff(LINK | KEPT, **rule(HIGHER | {"other": "phong.muc"})),
        table("phong", field("ten"), LIMIT),
    ],
    "quy-tac-lay-tu-dong-lien-ket-chi-ke-toan-nhap": request(SEEN | KEPT, **KEPT),
    "nut-hoi-truong-chi-ke-toan-bam": [
        staff(LIMIT | KEPT, **flow(optional=["muc"], by=[{"roles": [PAY]}]), **rule(HIGHER))
    ],
    "dieu-kien-co-gia-tri": [staff(FACTOR, BONUS, **rule({"field": "thuong", "op": "filled"}))],
    "ten-bang-khong-dung-den": [ROOM, table("phong_view", field("ten"))],
}


@pytest.mark.parametrize("case", RIGHT)
def test_restricted_field_is_free_where_nothing_leaks(case):
    assert problems(*RIGHT[case]) == []


def test_name_of_a_row_skips_restricted_fields():
    [found] = ENTITIES.validate_python([table("ho_so", field("can_cuoc", **SEEN), field("ten"))])

    assert found.label_field == "ten"


def test_search_does_not_take_a_restricted_column(tmp_path):
    data = {
        "name": "luong",
        "title": "Lương",
        "version": "1.0.0",
        "roles": [{"name": name, "description": "Vai trò"} for name in (PAY, HEAD, CLERK)],
        "entities": [staff(field("can_cuoc", **SEEN))],
        "search": [{"table": "nhan_vien", "columns": ["ten", "can_cuoc"]}],
    }

    folder = tmp_path / "luong"
    folder.mkdir()
    (folder / "saigonos-app.json").write_text(json.dumps(data), encoding="utf-8")

    [problem] = check_app(folder).problems

    assert str(problem) == (
        'search[0].columns[1]: Cột "can_cuoc" chỉ một số vai trò được xem nên không tìm kiếm được.'
    )


def test_viewers_are_roles_of_the_app():
    [error] = entity_errors(ENTITIES.validate_python([STAFF]), {CLERK})

    assert error["loc"] == (0, "fields", 1, "viewers", 0)
