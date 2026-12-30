# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path

import pytest

from saigonos_core.expressions import (
    BOOLEAN,
    DATE,
    DATETIME,
    DEEPEST,
    LONGEST,
    NUMBER,
    TEXT,
    TIME,
    FormulaError,
    Operand,
    formula_sql,
    read_formula,
)

CASES = json.loads((Path(__file__).parents[1] / "formulas.json").read_text(encoding="utf-8"))
OPERANDS = {
    name: Operand(field["kind"], tuple(field.get("titles", {}).items()))
    for name, field in CASES["fields"].items()
}


def kind(text):
    return read_formula(text, OPERANDS).kind


def refusal(text):
    with pytest.raises(FormulaError) as error:
        read_formula(text, OPERANDS)
    return str(error.value)


def written(text, decimals=None):
    return formula_sql(read_formula(text, OPERANDS), lambda name: f'"{name}"', decimals)


@pytest.mark.parametrize("case", CASES["formulas"], ids=range(len(CASES["formulas"])))
def test_result_kind_fits_value_of_shared_cases(case):
    names = {bool: BOOLEAN, int: NUMBER, float: NUMBER}
    result = case["result"]
    found = kind(case["formula"])

    assert set(case["values"]) <= set(OPERANDS)
    if isinstance(result, str):
        assert found in (TEXT, DATE, DATETIME)
    elif result is not None:
        assert found == names[type(result)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ngay + 1", DATE),
        ("bat_dau - 1", DATETIME),
        ("IF(gap, gio_vao, gio_ra)", TIME),
        ("IF(gap, ngay, han)", DATE),
        ("so_luong & ten", TEXT),
        ("gap = TRUE", BOOLEAN),
        ("EMPTY(phong)", BOOLEAN),
        ("MAX(1; so_luong)", NUMBER),
    ],
)
def test_kind_follows_operands(text, expected):
    assert kind(text) == expected


WRONG = {
    "ten-chua-chon": ("[Số tiền] * 2", "Không có trường [Số tiền]."),
    "truong-la": ("gia * 2", "Không dùng được trường gia trong công thức này."),
    "viet-do": ("so_luong *", "Công thức chưa viết xong."),
    "thua-dau-dong": ("so_luong * )", 'Công thức bị thừa hoặc sai chỗ dấu ")".'),
    "thieu-dau-dong": ("(so_luong + 1", "Công thức thiếu dấu đóng ngoặc."),
    "thua-so": ("so_luong 2", 'Công thức bị thừa từ "2" trở đi.'),
    "ky-tu-la": ("so_luong # 2", 'Không hiểu "# 2" trong công thức.'),
    "khong-co-truong": ("1 + 2", "Công thức cần dùng ít nhất một trường."),
    "nhan-chu": ("ten * 2", 'Phép "*" cần giá trị là số, không phải chữ.'),
    "am-cua-ngay": ("-ngay", "Dấu trừ cần giá trị là số, không phải ngày."),
    "ngay-voi-chu": ("ngay = ten", "Không so sánh được ngày với chữ."),
    "gap-lon-hon": ("gap > FALSE", "Giá trị có hoặc không chỉ so sánh được bằng dấu = và <>."),
    "lua-chon-la": ('muc = "Vừa"', 'Không có lựa chọn "Vừa".'),
    "so-sanh-ba-ve": ("1 < so_luong < 3", "Mỗi lần chỉ so sánh hai giá trị. Hãy dùng AND để nối."),
    "tru-hai-gio": (
        "ket_thuc - bat_dau",
        "Hãy dùng hàm DAYS hoặc HOURS để tính khoảng cách giữa hai ",
    ),
    "ham-la": ("SUM(so_luong)", "Không có hàm SUM. Các hàm dùng được: IF, AND, OR, NOT, EMPTY, "),
    "if-thieu-ve": ("IF(gap, 1)", "Hàm IF cần 3 giá trị."),
    "if-khac-loai": (
        'IF(gap, 1, "a")',
        "Hai kết quả của hàm IF phải cùng loại, không thể vừa là số vừa là ",
    ),
    "if-khong-phai-dieu-kien": (
        "IF(so_luong, 1, 2)",
        "Điều kiện của hàm IF cần giá trị là có hoặc không, không phải số.",
    ),
    "round-ba-ve": ("ROUND(so_luong, 1, 2)", "Hàm ROUND cần 1 đến 2 giá trị."),
    "round-theo-truong": (
        "ROUND(so_luong, giam)",
        "Số chữ số thập phân của hàm ROUND phải là một số từ 0 đến 10.",
    ),
    "min-mot-ve": ("MIN(so_luong)", "Hàm MIN cần từ 2 giá trị trở lên."),
    "days-khac-loai": (
        "DAYS(ngay, bat_dau)",
        "Hàm DAYS cần hai giá trị cùng loại ngày hoặc ngày giờ.",
    ),
    "hours-cua-ngay": (
        "HOURS(ngay, han)",
        "Hàm HOURS cần hai giá trị cùng loại ngày giờ hoặc giờ.",
    ),
    "year-cua-so": ("YEAR(so_luong)", "Hàm YEAR cần một ngày, không phải số."),
    "empty-cua-phep-tinh": ("EMPTY(so_luong + 1)", "Hàm EMPTY cần một trường."),
    "ghep-lien-ket": (
        "ten & phong",
        "Không ghép được trường liên kết vào chữ. Với trường liên kết, hãy ",
    ),
    "ham-thieu-ngoac": ("IF gap", "Sau tên hàm IF phải có dấu mở ngoặc."),
    "ham-thieu-dong": ("ABS(so_luong", "Hàm ABS thiếu dấu đóng ngoặc."),
    "qua-nhieu-ngoac": ("(" * 40 + "so_luong" + ")" * 40, "Công thức có quá nhiều lớp ngoặc."),
    "qua-dai": ("so_luong" + " + 1" * 300, f"Công thức dài tối đa {LONGEST} ký tự."),
}


@pytest.mark.parametrize(("text", "expected"), WRONG.values(), ids=WRONG)
def test_wrong_formula_says_what_to_fix(text, expected):
    assert refusal(text).startswith(expected)


def test_formula_never_carries_text_into_sql_unquoted():
    assert written('ten & "\'; DROP TABLE x; --"') == (
        """nullif(btrim(concat("ten", '''; DROP TABLE x; --')), '')"""
    )
    assert refusal("ten; DROP") == 'Công thức bị thừa từ ";" trở đi.'


def test_blank_row_has_no_number_but_asked_field_may_be_blank():
    assert written("so_luong + 1", 0) == (
        'CASE WHEN "so_luong" IS NULL THEN NULL '
        'ELSE round(((coalesce("so_luong", 0) + 1))::numeric, 0) END'
    )
    assert 'WHEN "so_luong" IS NULL THEN NULL' not in written("IF(EMPTY(so_luong), 1, 2)")


def test_nesting_up_to_limit_is_read():
    text = "(" * (DEEPEST - 1) + "so_luong" + ")" * (DEEPEST - 1)

    assert read_formula(text, OPERANDS).names == ("so_luong",)
