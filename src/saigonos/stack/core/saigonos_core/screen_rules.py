# SPDX-License-Identifier: Apache-2.0
from saigonos_core.conditions import OPERATORS
from saigonos_core.patterns import NAME_RULE, PATH_RULE, ROLE_RULE, TITLE_RULE
from saigonos_core.screens import COLORS, ICONS, PARTS

SCREEN_RULES = {
    **{
        ("views", *place): NAME_RULE.format(example=example)
        for place, example in (
            (("name",), "cho_duyet"),
            (("columns",), "han_xu_ly"),
            (("sort", "field"), "han_xu_ly"),
            (("by", "field"), "loai"),
            (("split", "field"), "loai"),
            (("field",), "tong_tien"),
            (("totals",), "tong_tien"),
            (("date",), "tu_ngay"),
            (("until",), "den_ngay"),
            (("image",), "anh"),
            (("label",), "ten"),
        )
    },
    ("views", "title"): TITLE_RULE,
    ("views", "roles"): ROLE_RULE,
    ("views", "where", "field"): PATH_RULE,
    ("views", "where", "other"): PATH_RULE,
    ("tabs", "title"): TITLE_RULE,
    ("prints", "name"): NAME_RULE.format(example="phieu_xu_ly"),
    ("prints", "title"): TITLE_RULE,
    ("prints", "when", "field"): PATH_RULE,
    ("prints", "when", "other"): PATH_RULE,
    ("prints", "blocks", "table"): NAME_RULE.format(example="dong_hang"),
    ("prints", "blocks", "columns"): NAME_RULE.format(example="ten_hang"),
    ("prints", "blocks", "date"): NAME_RULE.format(example="ngay_ky"),
    **{
        ("prints", "blocks", *place): TITLE_RULE
        for place in (
            *(("sub",), ("over",), ("agency",), ("number",), ("place",), ("receivers",)),
            *(("signs", part) for part in ("title", "note", "name")),
        )
    },
}
EACH_LITERAL = "Cách gom theo thời gian phải là day, week, month, quarter hoặc year."
TAKE_LITERAL = "Cách tính phải là count, sum, avg, min hoặc max."
SCREEN_LITERALS = {
    ("views", "kind"): "Kiểu màn hình phải là list, board, calendar, gallery hoặc report.",
    ("views", "take"): TAKE_LITERAL,
    ("views", "by", "each"): EACH_LITERAL,
    ("views", "split", "each"): EACH_LITERAL,
    ("tabs", "parts"): f"Phần của thẻ phải là {', '.join(PARTS)}.",
    ("prints", "paper"): "Khổ giấy phải là portrait hoặc landscape.",
    ("prints", "blocks", "kind"): ("Loại khối phải là head, title, text, lines, steps hoặc signs."),
    ("prints", "blocks", "align"): "Cách căn phải là left, center, right hoặc justify.",
}
HOME_RULES = {
    ("title",): TITLE_RULE,
    ("roles",): ROLE_RULE,
    ("table",): NAME_RULE.format(example="don_nghi"),
    ("view",): NAME_RULE.format(example="cho_duyet"),
    ("field",): NAME_RULE.format(example="tong_tien"),
    ("date",): NAME_RULE.format(example="ngay_ky"),
    ("by", "field"): NAME_RULE.format(example="loai"),
    ("split", "field"): NAME_RULE.format(example="loai"),
    ("where", "field"): PATH_RULE,
    ("where", "other"): PATH_RULE,
}
HOME_LITERALS = {
    ("kind",): "Loại khối phải là text, number, chart hoặc list.",
    ("chart",): "Kiểu biểu đồ phải là bar, line hoặc pie.",
    ("take",): TAKE_LITERAL,
    ("period",): (
        "Khoảng thời gian phải là today, this_week, this_month, this_quarter hoặc this_year."
    ),
    ("by", "each"): EACH_LITERAL,
    ("split", "each"): EACH_LITERAL,
    ("where", "op"): f"Phép so sánh phải là {', '.join(OPERATORS)}.",
}
MENU_RULES = {
    ("title",): TITLE_RULE,
    ("group",): TITLE_RULE,
    ("table",): NAME_RULE.format(example="don_nghi"),
    ("view",): NAME_RULE.format(example="cho_duyet"),
}
MENU_LITERALS = {
    ("show",): "Trang có sẵn phải là home, waiting hoặc watch.",
    ("icon",): f"Biểu tượng phải là {', '.join(ICONS)}.",
}
COLOR_LITERAL = f"Màu của ứng dụng phải là {', '.join(COLORS)}."
