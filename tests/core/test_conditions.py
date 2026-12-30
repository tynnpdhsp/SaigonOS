# SPDX-License-Identifier: Apache-2.0
import pytest
from pydantic import TypeAdapter

from saigonos_core.conditions import (
    LINK,
    LIST,
    Condition,
    Subject,
    all_sql,
    condition_problem,
    described,
    names_in,
)
from saigonos_core.expressions import BOOLEAN, DATE, DATETIME, NUMBER, TEXT, TIME

SUBJECTS = {
    "so": Subject(NUMBER, "Số"),
    "gap": Subject(BOOLEAN, "Gấp"),
    "ten": Subject(TEXT, "Tên"),
    "muc": Subject(TEXT, "Mức", ("cao", "thap")),
    "nhan": Subject(LIST, "Nhãn", ("moi", "cu")),
    "ngay": Subject(DATE, "Ngày"),
    "luc": Subject(DATETIME, "Lúc"),
    "gio": Subject(TIME, "Giờ"),
    "phong": Subject(LINK, "Phòng", entity="phong"),
    "kho": Subject(LINK, "Kho", entity="kho"),
    "phong.suc_chua": Subject(NUMBER, "Sức chứa"),
}
CONDITIONS = TypeAdapter(list[Condition])


def made(*items):
    return CONDITIONS.validate_python(
        [dict(zip(("field", "op", "value"), item, strict=False)) for item in items]
    )


def written(*items, unknown=False):
    return all_sql(made(*items), SUBJECTS.get, lambda name: f'"{name}"', unknown=unknown)


RIGHT = {
    "so": ("so", ">", 1.5),
    "co-khong": ("gap", "=", True),
    "chu": ("ten", "!=", "Hà"),
    "lua-chon": ("muc", "=", "cao"),
    "nhieu-lua-chon": ("nhan", "=", "moi"),
    "hom-nay": ("ngay", ">=", "today"),
    "ngay": ("ngay", "<", "2026-12-30"),
    "bay-gio": ("luc", "<=", "now"),
    "luc": ("luc", "<=", "2026-12-30T08:00:00+07:00"),
    "gio": ("gio", "<", "08:30"),
    "lien-ket-trong": ("phong", "empty"),
}
WRONG = {
    "truong-la": (("gia", "=", 1), "Không có trường gia để xét điều kiện."),
    "chu-cho-so": (("so", "=", "1"), "Giá trị so sánh với trường Số phải là một số."),
    "true-cho-so": (("so", "=", True), "Giá trị so sánh với trường Số phải là một số."),
    "so-cho-co-khong": (("gap", "=", 1), "Giá trị so sánh với trường Gấp phải là true hoặc false."),
    "ngoai-lua-chon": (
        ("muc", "=", "vua"),
        "Giá trị so sánh với trường Mức phải là một trong các lựa chọn của trường.",
    ),
    "chu-lon-hon": (
        ("ten", ">", "a"),
        "Trường Tên chỉ xét được bằng hoặc khác, có giá trị hoặc để trống.",
    ),
    "ngay-sai": (
        ("ngay", "=", "30/12/2026"),
        "Giá trị so sánh với trường Ngày phải là một ngày, ví dụ 2026-12-30.",
    ),
    "gio-sai": (("gio", "=", "8 giờ"), "Giá trị so sánh với trường Giờ phải là giờ, ví dụ 08:30."),
    "luc-thieu-mui-gio": (
        ("luc", "=", "2026-12-30T08:00:00"),
        "Giá trị so sánh với trường Lúc phải là ngày giờ có múi giờ.",
    ),
    "lien-ket-bang-so": (
        ("phong", "=", 1),
        "Trường Phòng chỉ xét được có giá trị hoặc để trống.",
    ),
}


@pytest.mark.parametrize("item", RIGHT.values(), ids=RIGHT)
def test_condition_fits_its_field(item):
    [condition] = made(item)

    assert condition_problem(condition, SUBJECTS.get) is None


@pytest.mark.parametrize(("item", "expected"), WRONG.values(), ids=WRONG)
def test_wrong_condition_says_what_to_fix(item, expected):
    [condition] = made(item)

    assert condition_problem(condition, SUBJECTS.get) == expected


@pytest.mark.parametrize(
    ("first", "other", "expected"),
    [
        ("so", "phong.suc_chua", None),
        ("so", "gia", "Không có trường gia để xét điều kiện."),
        ("so", "ngay", "Không so sánh được trường Số với trường Ngày."),
        ("phong", "kho", "Không so sánh được trường Phòng với trường Kho."),
        ("nhan", "nhan", "Không so sánh được trường Nhãn với trường Nhãn."),
    ],
    ids=["cung-loai", "truong-la", "khac-loai", "khac-bang", "nhieu-lua-chon"],
)
def test_two_fields_are_compared_only_when_alike(first, other, expected):
    condition = Condition(field=first, op="=", other=other)

    assert condition_problem(condition, SUBJECTS.get) == expected


def test_blank_value_fails_a_filter_but_passes_a_check():
    items = [("so", ">=", 1), ("muc", "!=", "cao")]

    assert written(*items) == ("""coalesce("so" >= 1, false) AND "muc" IS DISTINCT FROM 'cao'""")
    assert written(*items, unknown=True) == (
        """coalesce("so" >= 1, true) AND coalesce("muc" <> 'cao', true)"""
    )
    assert written() == "true"


def test_values_are_quoted_and_typed():
    assert written(("ten", "=", "a'b")) == """coalesce("ten" = 'a''b', false)"""
    assert written(("ngay", "=", "2026-12-30")).endswith("'2026-12-30'::date, false)")
    assert written(("ngay", "=", "today")) == (
        """coalesce("ngay" = (now() AT TIME ZONE "Zone")::date, false)"""
    )
    assert written(("nhan", "!=", "moi")) == """NOT coalesce('moi' = ANY ("nhan"), false)"""
    assert written(("ten", "filled"), ("so", "empty")) == '"ten" IS NOT NULL AND "so" IS NULL'


def test_names_and_description_keep_only_what_was_given():
    conditions = [Condition(field="so", op="<=", other="phong.suc_chua"), *made(("ten", "filled"))]

    assert names_in(conditions) == ["so", "phong.suc_chua", "ten"]
    assert described(conditions) == [
        {"field": "so", "op": "<=", "other": "phong.suc_chua"},
        {"field": "ten", "op": "filled"},
    ]
