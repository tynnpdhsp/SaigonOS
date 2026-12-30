# SPDX-License-Identifier: Apache-2.0
import json

import pytest

from saigonos_core.entities import (
    CHOICES,
    ENTITIES,
    ENTITY_LENGTH,
    FIELDS,
    LONG_TEXT_LENGTH,
    LONGEST_UNIQUE,
    SYSTEM_FIELDS,
    TEXT_LENGTH,
    TYPES,
    EntityAccess,
)
from saigonos_core.manifest import MANIFEST, Manifest, check_app, schema_text
from saigonos_core.patterns import FIELD_LENGTH

ROLES = [
    {"name": "thiet-bi.quan-ly", "description": "Quản lý thiết bị"},
    {"name": "thiet-bi.nhan-vien", "description": "Xem thiết bị"},
]
APP = {"name": "thiet-bi", "title": "Quản lý thiết bị", "version": "0.1.0", "roles": ROLES}
ACCESS = [{"roles": ["thiet-bi.quan-ly"], "allow": ["read", "create", "update", "delete"]}]
CHOICE = [{"value": "tot", "title": "Tốt"}, {"value": "hong", "title": "Hỏng"}]
NAME_RULE = (
    "Tên gồm chữ thường không dấu, chữ số và dấu gạch dưới, bắt đầu bằng chữ cái "
    "hoặc dấu gạch dưới. Ví dụ: "
)
TITLE_RULE = (
    "Giá trị không được để trống, không có khoảng trắng ở đầu hoặc cuối "
    "và không chứa ký tự điều khiển."
)
FIELD = "entities[0].fields[0]"


def field(**changes):
    return {"name": "ten", "title": "Tên"} | changes


def entity(*fields, **changes):
    values = {"name": "phong", "title": "Phòng", "fields": list(fields) or [field()]}
    return values | {"access": ACCESS} | changes


@pytest.fixture
def problems(tmp_path):
    def found(*entities, **changes):
        data = APP | {"entities": list(entities)} | changes
        (tmp_path / MANIFEST).write_text(json.dumps(data), encoding="utf-8")
        return [str(problem) for problem in check_app(tmp_path).problems]

    return found


@pytest.mark.parametrize(
    "found",
    [
        field(required=True, unique=True, max_length=20, hint="Ví dụ: P101.", default="P101"),
        field(type="long_text", max_length=10_000, default="Chưa có"),
        field(type="integer", min=0, max=9, unique=True, default=3),
        field(type="number", min=0.5, max=99.5, default=1),
        field(type="boolean", required=True, default=False),
        field(type="date", default="2026-12-30"),
        field(type="datetime", default="2026-12-30T08:00:00+07:00"),
        field(type="time", unique=True, default="08:30"),
        field(type="choice", choices=CHOICE, default="tot"),
        field(type="multi_choice", choices=CHOICE, required=True),
        field(type="reference", entity="phong", unique=True),
        field(type="person", role="thiet-bi.quan-ly", unique=True, default="me"),
        field(type="file", many=True, required=True, editors=["thiet-bi.quan-ly"]),
        field(type="code", pattern="TB-{year}{month}-{number:4}"),
        field(type="formula", formula="tang * 2", unit="m", decimals=1),
        field(type="rollup", rollup={"table": "phong", "link": "cha", "take": "count"}),
    ],
    ids=TYPES,
)
def test_every_type_takes_its_options(problems, found):
    floor = field(name="tang", type="integer", group="Vị trí", wide=True)
    above = field(name="cha", type="reference", entity="phong")
    shown = [{"field": "tang", "op": ">", "value": 1}]
    more = {"show_when": shown} if "default" in found else {}

    assert problems(entity(floor, above, found | more)) == []


@pytest.mark.parametrize(
    "found",
    [
        field(format="email", default="a@b.vn"),
        field(format="phone"),
        field(format="url"),
        field(type="number", unit="đồng", decimals=0),
        field(type="date", default="today"),
        field(type="datetime", default="now"),
    ],
    ids=["email", "dien-thoai", "duong-dan", "don-vi", "hom-nay", "bay-gio"],
)
def test_options_of_known_types(problems, found):
    assert problems(entity(found)) == []


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (field(name="Tên"), f"{FIELD}.name: {NAME_RULE}ngay_mua."),
        (field(title=" "), f"{FIELD}.title: {TITLE_RULE}"),
        (field(hint=""), f"{FIELD}.hint: {TITLE_RULE}"),
        (field(type="money"), f"{FIELD}.type: Kiểu của trường phải là {', '.join(TYPES)}."),
        (
            field(name="search_text"),
            f'{FIELD}: Lõi đã tạo sẵn trường "search_text". Hãy đặt tên khác.',
        ),
        (
            field(name="order"),
            f'{FIELD}: Tên "order" trùng tham số của API. Hãy đặt tên khác.',
        ),
        (
            field(unique=True, max_length=LONGEST_UNIQUE + 1),
            f"{FIELD}: Trường unique có max_length tối đa {LONGEST_UNIQUE}.",
        ),
        (field(min=1), f"{FIELD}: Kiểu text không dùng được min."),
        (field(type="boolean", unique=True), f"{FIELD}: Kiểu boolean không dùng được unique."),
        (field(type="choice"), f"{FIELD}: Kiểu choice cần có choices."),
        (field(type="reference"), f"{FIELD}: Kiểu reference cần có entity."),
        (
            field(type="reference", entity="toa_nha"),
            f'{FIELD}.entity: Không có thực thể "toa_nha" trong entities.',
        ),
        (
            field(type="integer", min=5, max=1),
            f"{FIELD}: Giá trị min phải nhỏ hơn hoặc bằng max.",
        ),
        (
            field(type="choice", choices=[*CHOICE, CHOICE[0]]),
            f'{FIELD}: Lựa chọn "tot" được khai báo hai lần.',
        ),
        (
            field(type="choice", choices=[{"value": "Tốt", "title": "Tốt"}]),
            f"{FIELD}.choices[0].value: {NAME_RULE}dang_dung.",
        ),
        (
            field(type="choice", choices=[CHOICE[0] | {"color": "tím"}]),
            f"{FIELD}.choices[0].color: Màu của lựa chọn phải là gray, blue, green, gold hoặc red.",
        ),
        (
            field(type="choice", choices=[CHOICE[0] | {"replaces": ["hong"]}, CHOICE[1]]),
            f"{FIELD}: Mỗi giá trị cũ chỉ được thay bằng một lựa chọn và không được trùng một "
            "lựa chọn đang dùng.",
        ),
        (field(type="code"), f"{FIELD}: Kiểu code cần có pattern."),
        (
            field(type="code", pattern="TB-{year}"),
            f"{FIELD}: Mẫu mã phải có đúng một phần số thứ tự, ví dụ {{number:4}}.",
        ),
        (
            field(type="code", pattern="TB-{month}-{number:4}"),
            f"{FIELD}: Mẫu mã có {{month}} thì phải có cả {{year}}, để mã không trùng giữa các "
            "năm.",
        ),
        (
            field(type="code", pattern="TB-{year}-{number:4:year}"),
            f"{FIELD}: Mẫu mã đã có {{year}} nên phần số thứ tự không cần thêm :year.",
        ),
        (
            field(type="code", pattern="Thiết bị {number:4}"),
            f"{FIELD}: Mẫu mã gồm chữ cái không dấu, chữ số, các dấu . / _ - và các phần "
            "{year}, {month}, {number:4}.",
        ),
        (
            field(type="code", pattern="TB{number:4}", required=True),
            f"{FIELD}: Kiểu code không dùng được required.",
        ),
        (field(type="number", format="email"), f"{FIELD}: Kiểu number không dùng được format."),
        (field(format="so"), f"{FIELD}.format: Dạng của trường chữ phải là email, phone hoặc url."),
        (
            field(show_when=[{"field": "tang", "op": "="}]),
            f"{FIELD}.show_when[0]: Điều kiện filled, empty không cần giá trị. Các phép so sánh "
            "khác cần value hoặc other.",
        ),
        (
            field(show_when=[{"field": "tang", "op": "trong", "value": 1}]),
            f"{FIELD}.show_when[0].op: Phép so sánh phải là =, !=, <, <=, >, >=, filled, empty.",
        ),
    ],
    ids=[
        "ten-co-dau",
        "tieu-de-trong",
        "goi-y-trong",
        "kieu-la",
        "ten-cot-co-san",
        "ten-trung-tham-so",
        "unique-qua-dai",
        "min-cua-text",
        "unique-cua-boolean",
        "choice-thieu-lua-chon",
        "reference-thieu-thuc-the",
        "thuc-the-khong-co",
        "min-lon-hon-max",
        "lua-chon-lap",
        "gia-tri-lua-chon-co-dau",
        "mau-la",
        "thay-gia-tri-dang-dung",
        "ma-thieu-mau",
        "ma-thieu-so",
        "ma-thieu-nam",
        "ma-hai-lan-nam",
        "ma-co-dau",
        "ma-bat-buoc",
        "dang-cua-so",
        "dang-la",
        "dieu-kien-thieu-gia-tri",
        "phep-so-sanh-la",
    ],
)
def test_each_invalid_field_has_its_own_message(problems, found, expected):
    assert problems(entity(found)) == [expected]


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (field(default=5), "Giá trị mặc định phải là một chuỗi không trống, "),
        (field(default=" a"), "Giá trị mặc định phải là một chuỗi không trống, "),
        (field(default="abc", max_length=2), "Giá trị mặc định dài tối đa 2 ký tự."),
        (field(type="integer", default=1.5), "Giá trị mặc định phải là một số nguyên."),
        (field(type="integer", default=2**63), "Giá trị mặc định phải là một số nguyên."),
        (field(type="integer", default=True), "Giá trị mặc định phải là một số."),
        (field(type="number", default=float("nan")), "Giá trị mặc định phải là một số."),
        (field(type="number", default=9, max=5), "Giá trị mặc định nằm ngoài khoảng từ min "),
        (field(type="boolean", default="co"), "Giá trị mặc định phải là true hoặc false."),
        (field(type="date", default="30/12/2026"), "Giá trị mặc định phải có dạng 2026-12-30."),
        (field(type="datetime", default="2026-12-30T08:00:00"), "Giá trị mặc định phải có dạng "),
        (field(type="choice", choices=CHOICE, default="cu"), "Giá trị mặc định phải là một trong "),
        (field(type="reference", entity="phong", default=1), "Kiểu reference không dùng được "),
        (field(type="person", default="anh"), "Giá trị mặc định của kiểu person phải là me."),
    ],
    ids=[
        "so-cho-text",
        "khoang-trang-o-dau",
        "dai-qua",
        "so-le-cho-integer",
        "integer-qua-lon",
        "true-cho-integer",
        "nan",
        "ngoai-khoang",
        "chu-cho-boolean",
        "ngay-sai-dang",
        "gio-thieu-mui",
        "ngoai-lua-chon",
        "mac-dinh-cua-reference",
        "nguoi-khac",
    ],
)
def test_default_must_fit_type(problems, found, expected):
    [message] = problems(entity(found))

    assert message.startswith(f"{FIELD}: {expected}")


@pytest.mark.parametrize("bound", ["min", "max"])
def test_bound_must_be_finite(problems, bound):
    [message] = problems(entity(field(type="number", **{bound: float("inf")})))

    assert message.startswith(f"{FIELD}.{bound}")


def test_names_are_declared_once_and_label_is_a_field(problems):
    assert problems(entity(field(), field()), entity(label="ma"), entity(name="Phòng")) == [
        f"entities[2].name: {NAME_RULE}thiet_bi."
    ]
    assert problems(entity(field(), field()), entity(label="ma")) == [
        'entities[1].name: Thực thể "phong" được khai báo hai lần.',
        'entities[0].fields[1].name: Trường "ten" được khai báo hai lần.',
        'entities[1].label: Thực thể không có trường "ma" kiểu text, long_text, code hoặc formula.',
    ]


def test_formula_that_gives_text_names_the_rows(problems):
    named = field(name="ten_day_du", type="formula", formula='"Phòng " & ten')
    counted = field(name="dai", title="Độ dài", type="formula", formula="EMPTY(ten)")

    assert problems(entity(field(), named, label="ten_day_du")) == []
    assert problems(entity(field(), counted, label="dai")) == [
        "entities[0].label: Trường Độ dài không cho ra chữ nên không làm tên của dòng được."
    ]


def test_field_pointing_to_its_own_entity_needs_another_name(problems):
    itself = field(name="phong", type="reference", entity="phong")

    assert problems(entity(field(), itself | {"name": "phong_cha"})) == []
    assert problems(entity(field(), itself)) == [
        "entities[0].fields[1].name: Trường trỏ tới chính thực thể của nó phải có tên khác "
        "tên thực thể. Ví dụ: cap_tren."
    ]


def test_access_names_known_roles_and_rights(problems):
    strange = [{"roles": ["thiet-bi.khach"], "allow": ["read"]}]
    wrong = [{"roles": ["quan-ly"], "allow": ["read"]}]
    unknown = [{"roles": ["thiet-bi.quan-ly"], "allow": ["xem"]}]

    assert problems(entity(access=strange)) == [
        'entities[0].access[0].roles[0]: Role "thiet-bi.khach" chưa được khai báo trong roles '
        "của ứng dụng."
    ]
    assert problems(entity(access=wrong)) == [
        "entities[0].access[0].roles[0]: Tên role có dạng <tên ứng dụng>.<vai trò>. "
        "Ví dụ: thiet-bi.quan-ly."
    ]
    assert problems(entity(access=unknown)) == [
        "entities[0].access[0].allow[0]: Quyền phải là read, create, update hoặc delete."
    ]


def test_field_names_only_roles_of_the_app(problems):
    chosen = field(type="person", role="thiet-bi.khach", editors=["thiet-bi.la"])

    assert problems(entity(chosen)) == [
        f'{FIELD}.role: Role "thiet-bi.khach" chưa được khai báo trong roles của ứng dụng.',
        f'{FIELD}.editors[0]: Role "thiet-bi.la" chưa được khai báo trong roles của ứng dụng.',
    ]


def test_access_has_one_scope(problems):
    mixed = [{"roles": ["thiet-bi.quan-ly"], "allow": ["read"], "own": True, "unit": True}]

    assert problems(entity(access=mixed)) == [
        "entities[0].access[0]: Mỗi mục quyền chỉ dùng một trong own, unit và person."
    ]


def test_role_check_waits_for_valid_roles(problems):
    assert problems(entity(), roles=[]) == ["roles: Danh sách phải có ít nhất 1 phần tử."]


def test_lists_and_names_have_limits(problems):
    fields = [field(name=f"truong_{index}") for index in range(FIELDS + 1)]
    many = [entity(name=f"bang_{index}") for index in range(ENTITIES + 1)]
    choices = [{"value": f"so_{index}", "title": "Số"} for index in range(CHOICES + 1)]

    assert problems(entity(*fields)) == [
        f"entities[0].fields: Danh sách có tối đa {FIELDS} phần tử."
    ]
    assert problems(*many) == [f"entities: Danh sách có tối đa {ENTITIES} phần tử."]
    assert problems(entity(field(type="choice", choices=choices))) == [
        f"{FIELD}.choices: Danh sách có tối đa {CHOICES} phần tử."
    ]
    assert problems(entity(field(name="t" * (FIELD_LENGTH + 1)))) == [
        f"{FIELD}.name: Giá trị dài tối đa {FIELD_LENGTH} ký tự."
    ]
    assert problems(entity(name="t" * (ENTITY_LENGTH + 1))) == [
        f"entities[0].name: Giá trị dài tối đa {ENTITY_LENGTH} ký tự."
    ]


def test_label_is_first_text_field_unless_declared():
    floor, note = field(name="tang", type="integer"), field(name="mo_ta", type="long_text")
    fields = [floor, note, field(name="ma"), field(name="ten")]
    found = [
        entity(*fields),
        entity(*fields, name="b", label="ten"),
        entity(floor, note, name="c"),
        entity(floor, name="d"),
    ]

    labels = [
        item.label_field for item in Manifest.model_validate(APP | {"entities": found}).entities
    ]

    assert labels == ["ma", "ten", "mo_ta", "id"]


def test_label_must_be_text(problems):
    assert problems(entity(field(name="tang", type="integer"), label="tang")) == [
        'entities[0].label: Thực thể không có trường "tang" kiểu text, long_text, code hoặc '
        "formula."
    ]


@pytest.mark.parametrize(
    ("allow", "rights"),
    [
        (["create"], {"create"}),
        (["update"], {"read", "update"}),
        (["delete"], {"read", "delete"}),
    ],
    ids=["chi-them", "sua-gom-xem", "xoa-gom-xem"],
)
def test_changing_a_row_needs_reading_it(allow, rights):
    assert EntityAccess(roles=["thiet-bi.quan-ly"], allow=allow).rights == rights


def test_app_with_entities_has_pages_without_ui_folder():
    assert Manifest.model_validate(APP | {"entities": [entity()]}).has_pages is True
    assert Manifest.model_validate(APP).has_pages is False


def test_schema_describes_defaults_and_columns_of_core():
    described = json.loads(schema_text())["$defs"]["EntityField"]["properties"]

    assert str(TEXT_LENGTH) in described["max_length"]["description"]
    assert str(LONG_TEXT_LENGTH) in described["max_length"]["description"]
    assert described["type"]["enum"] == list(TYPES)
    assert {"id", "owner", "owner_name", "created_at", "updated_at"} < set(SYSTEM_FIELDS)
