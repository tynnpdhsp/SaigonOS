# SPDX-License-Identifier: Apache-2.0
import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from saigonos_core.conditions import PERIODS
from saigonos_core.manifest import LOGO_SIZE, MANIFEST, Manifest, check_app, location, message
from saigonos_core.model_sql import model_change
from saigonos_core.modeling import described, described_pages

TOLD = json.loads(
    (Path(__file__).resolve().parents[1] / "screens.json").read_text(encoding="utf-8")
)
CLERK = "so-ho-so.van-thu"
LINES = {
    "name": "trang",
    "title": "Trang",
    "part_of": "ho_so",
    "fields": [
        {"name": "ten", "title": "Tên trang"},
        {"name": "so_to", "title": "Số tờ", "type": "integer"},
    ],
}
FLOW = {
    "states": [{"name": "moi", "title": "Mới"}, {"name": "xong", "title": "Xong"}],
    "actions": [
        {"name": "lam", "title": "Làm xong", "from": ["moi"], "to": "xong", "by": [{"own": True}]}
    ],
}


def app(**changes):
    roles = [{"name": name, "description": text} for name, text in TOLD["roles"].items()]
    base = {"name": TOLD["app"], "title": TOLD["title"], "version": "1.0.0", "roles": roles}
    return base | {"entities": copy.deepcopy(TOLD["entities"])} | changes


def table(**changes):
    entities = copy.deepcopy(TOLD["entities"])
    entities[1] |= changes
    return entities


def view(**parts):
    return table(views=[{"name": "thu", "title": "Thử"} | parts])


def printed(**block):
    return table(prints=[{"name": "phieu", "title": "Phiếu", "blocks": [block]}])


def problems(manifest):
    try:
        Manifest.model_validate(manifest)
    except ValidationError as error:
        return [(location(item["loc"]), message(item)) for item in error.errors()]
    return []


def test_every_kind_of_screen_is_right():
    assert problems(app()) == []


def test_every_period_filters_days_and_moments():
    where = [{"field": name, "value": period} for name in ("han", "den_luc") for period in PERIODS]
    for start in range(0, len(where), 10):
        assert problems(app(entities=view(where=where[start : start + 10]))) == []
    [(_, text)] = problems(
        app(entities=view(where=[{"field": "han", "op": "<", "value": "this_week"}]))
    )
    assert text == "Giá trị so sánh với trường Hạn xử lý hồ sơ phải là một ngày, ví dụ 2026-12-30."


WRONG_SCREENS = [
    (
        {"kind": "board", "by": {"field": "loai"}, "label": "mau"},
        "label",
        "Bảng Hồ sơ không có trường mau.",
    ),
    ({"label": "so"}, "", "Loại list không dùng được label."),
    (
        {"kind": "board", "by": {"field": "loai"}, "label": "anh"},
        "label",
        "Trường Ảnh không dùng làm tên của dòng được.",
    ),
    ({"columns": ["mau"]}, "columns[0]", "Bảng Hồ sơ không có trường mau."),
    ({"columns": ["han", "han"]}, "columns[1]", "Trường Hạn xử lý hồ sơ được chọn hai lần."),
    ({"columns": ["due_at"]}, "columns[0]", "Bảng Hồ sơ không có trường due_at."),
    ({"columns": ["Mau"]}, "columns[0]", "Tên gồm chữ thường không dấu, chữ số"),
    ({"sort": [{"field": "anh"}]}, "sort[0].field", "Không sắp xếp được theo trường Ảnh."),
    ({"sort": [{"field": "x"}]}, "sort[0].field", "Bảng Hồ sơ không có trường x."),
    (
        {"where": [{"field": "han", "op": "<", "other": "den_luc"}]},
        "where[0]",
        "Bộ lọc của màn hình chỉ so sánh trường của bảng này với một giá trị.",
    ),
    (
        {"where": [{"field": "noi.ten", "value": "A"}]},
        "where[0]",
        "Bộ lọc của màn hình chỉ so sánh trường của bảng này với một giá trị.",
    ),
    (
        {"where": [{"field": "loai", "value": "la"}]},
        "where[0]",
        "Giá trị so sánh với trường Loại phải là một trong các lựa chọn của trường.",
    ),
    ({"by": {"field": "nhan"}}, "by.field", "Không gom nhóm được theo trường Nhãn."),
    ({"by": {"field": "x"}}, "by.field", "Bảng Hồ sơ không có trường x."),
    (
        {"by": {"field": "loai", "each": "month"}},
        "by.each",
        "Trường Loại không phải ngày nên không gom theo tuần, tháng hay năm được.",
    ),
    (
        {"by": {"field": "han", "each": "decade"}},
        "by.each",
        "Cách gom theo thời gian phải là day, week, month, quarter hoặc year.",
    ),
    (
        {"totals": ["ten"]},
        "totals[0]",
        "Trường Tên hồ sơ không phải là số nên không tính được.",
    ),
    ({"kind": "kanban"}, "kind", "Kiểu màn hình phải là list, board, calendar"),
    ({"kind": "board"}, "", "Loại board cần có by."),
    (
        {"kind": "board", "by": {"field": "loai"}, "edit": True},
        "",
        "Loại board không dùng được edit.",
    ),
    (
        {"kind": "board", "by": {"field": "noi"}},
        "by.field",
        "Các cột của bảng Kanban lấy từ trạng thái hoặc một trường chọn một.",
    ),
    ({"kind": "calendar"}, "", "Loại calendar cần có date."),
    (
        {"kind": "calendar", "date": "ten"},
        "date",
        "Trường Tên hồ sơ phải là ngày hoặc ngày giờ.",
    ),
    (
        {"kind": "calendar", "date": "han", "until": "den_luc"},
        "until",
        "Lúc bắt đầu và lúc kết thúc phải cùng là ngày hoặc cùng là ngày giờ.",
    ),
    (
        {"kind": "calendar", "date": "han", "by": {"field": "nguoi"}},
        "by.field",
        "Màu trên lịch lấy từ trạng thái hoặc một trường chọn một.",
    ),
    ({"kind": "gallery"}, "", "Loại gallery cần có image."),
    (
        {"kind": "gallery", "image": "ten"},
        "image",
        "Ảnh của lưới ảnh lấy từ một trường file.",
    ),
    (
        {"kind": "report", "by": {"field": "loai"}, "take": "sum"},
        "",
        "Cách đếm dòng không cần field, các cách tính khác cần field.",
    ),
    (
        {"kind": "report", "by": {"field": "loai"}, "take": "sum", "field": "ten"},
        "field",
        "Trường Tên hồ sơ không phải là số nên không tính được.",
    ),
    ({"take": "sum", "field": "so_tien"}, "", "Loại list không dùng được field."),
    ({"take": "sum"}, "", "Loại list không dùng được take."),
    (
        {"roles": ["so-ho-so.la"]},
        "roles[0]",
        'Role "so-ho-so.la" chưa được khai báo trong roles của ứng dụng.',
    ),
]


@pytest.mark.parametrize(
    ("parts", "place", "text"), WRONG_SCREENS, ids=map(str, range(len(WRONG_SCREENS)))
)
def test_each_wrong_screen_is_told_at_its_place(parts, place, text):
    [(where, said)] = problems(app(entities=view(**parts)))
    assert where == ".".join(filter(None, ("entities[1].views[0]", place)))
    assert said.startswith(text)


def test_screens_have_their_own_names_and_parts_have_none():
    twice = table(views=[{"name": "a", "title": "A"}, {"name": "a", "title": "B"}])
    assert problems(app(entities=twice)) == [
        ("entities[1].views[1].name", 'Màn hình "a" được khai báo hai lần.')
    ]
    part = LINES | {"views": [{"name": "a", "title": "A"}]}
    assert problems(app(entities=[*table(), part])) == [
        (
            "entities[2].views",
            "Bảng con được nhập trong form của bảng cha nên không có màn hình riêng.",
        )
    ]


def test_tabs_hold_each_part_once():
    tabs = [
        {"title": "Nội dung", "parts": ["fields", "links"]},
        {"title": "Khác", "parts": ["history", "fields", "lines", "comments", "steps"]},
    ]
    assert problems(app(entities=table(tabs=tabs))) == [
        ("entities[1].tabs[1].parts[1]", "Phần này đã nằm trong một thẻ khác."),
        ("entities[1].tabs[1].parts[2]", "Bảng này không có bảng con."),
        ("entities[1].tabs[1].parts[3]", "Bảng này chưa bật phần trao đổi."),
        ("entities[1].tabs[1].parts[4]", "Bảng này không có quy trình."),
    ]
    full = [*table(tabs=tabs[1:], comments=True, workflow=FLOW), LINES]
    assert problems(app(entities=full)) == []


FORM = [
    {
        "kind": "head",
        "over": "UBND TỈNH X",
        "agency": "SỞ NỘI VỤ",
        "number": "Số: {id}",
        "place": "Hà Nội",
        "date": "han",
    },
    {"kind": "title", "text": "PHIẾU TRÌNH", "sub": "Về việc {ten}"},
    {
        "kind": "text",
        "text": "Kính gửi: {noi.ten}\nSố tiền {so_tien} ({so_tien:chu}).",
        "align": "left",
        "bold": True,
    },
    {"kind": "lines", "table": "trang", "columns": ["ten"]},
    {"kind": "steps"},
    {
        "kind": "signs",
        "receivers": ["Như trên", "Lưu: VT"],
        "signs": [{"title": "NGƯỜI LẬP", "note": "(Ký, ghi rõ họ tên)", "name": "{owner}"}],
    },
]


def test_print_form_uses_fields_lines_and_steps():
    prints = [
        {
            "name": "phieu",
            "title": "Phiếu trình",
            "blocks": FORM,
            "when": [{"field": "xong", "value": True}],
        }
    ]
    entities = [*table(prints=prints, workflow=FLOW), LINES]
    assert problems(app(entities=entities)) == []


WRONG_BLOCKS = [
    ({"kind": "text", "text": "Gửi {mau}"}, "text", "Bảng Hồ sơ không có trường mau."),
    ({"kind": "text", "text": "Gửi {noi.mau}"}, "text", "Bảng Hồ sơ không có trường noi.mau."),
    (
        {"kind": "text", "text": "Gửi {Tên}"},
        "text",
        "Phần trong ngoặc nhọn phải là tên một trường.",
    ),
    (
        {"kind": "text", "text": "{ten:chu}"},
        "text",
        "Trường Tên hồ sơ không phải là số nên không viết bằng chữ được.",
    ),
    (
        {"kind": "text", "text": "{ten:ngay}"},
        "text",
        "Trường Tên hồ sơ không phải là ngày giờ nên không thêm :ngay được.",
    ),
    ({"kind": "text"}, "", "Loại text cần có text."),
    ({"kind": "title", "text": "A", "bold": True}, "", "Loại title không dùng được bold."),
    ({"kind": "title", "text": "A", "align": "left"}, "", "Loại title không dùng được align."),
    (
        {"kind": "lines", "table": "noi_gui"},
        "table",
        "Bảng noi_gui không phải bảng con của bảng này.",
    ),
    ({"kind": "steps"}, "kind", "Bảng này không có quy trình."),
    ({"kind": "signs"}, "", "Loại signs cần có signs."),
    (
        {"kind": "signs", "signs": [{"title": "A", "name": "{x}"}]},
        "signs[0].name",
        "Bảng Hồ sơ không có trường x.",
    ),
    ({"kind": "head", "date": "ten"}, "date", "Trường Tên hồ sơ phải là ngày hoặc ngày giờ."),
    ({"kind": "anh"}, "kind", "Loại khối phải là head, title, text, lines, steps hoặc signs."),
]


@pytest.mark.parametrize(
    ("block", "place", "text"), WRONG_BLOCKS, ids=map(str, range(len(WRONG_BLOCKS)))
)
def test_each_wrong_print_block_is_told_at_its_place(block, place, text):
    [(where, said)] = problems(app(entities=printed(**block)))
    assert where == ".".join(filter(None, ("entities[1].prints[0].blocks[0]", place)))
    assert said.startswith(text)


HOME = [
    {"kind": "text", "text": "Chào mừng"},
    {
        "kind": "number",
        "title": "Tiền tháng này",
        "table": "ho_so",
        "take": "sum",
        "field": "so_tien",
        "date": "han",
        "period": "this_month",
        "view": "dang_mo",
        "roles": [CLERK],
    },
    {
        "kind": "chart",
        "title": "Theo loại",
        "table": "ho_so",
        "by": {"field": "han", "each": "month"},
        "split": {"field": "loai"},
        "chart": "line",
    },
    {"kind": "list", "title": "Đang mở", "table": "ho_so", "view": "dang_mo", "rows": 3},
]
MENU = [
    {"show": "home"},
    {"table": "ho_so", "title": "Hồ sơ đang mở", "icon": "folder", "group": "Công việc"},
    {"table": "ho_so", "view": "lich", "icon": "calendar"},
]


def test_home_and_menu_open_pages_of_the_app():
    found = app(home=HOME, menu=MENU, color="blue", logo="anh/logo.png")
    assert problems(found) == []
    manifest = Manifest.model_validate(found)
    pages = described_pages(manifest.home, manifest.menu)
    assert [block["kind"] for block in pages["home"]] == ["text", "number", "chart", "list"]
    assert pages["home"][1]["where"] == []
    assert pages["menu"][0] == {"show": "home"}


WRONG_PAGES = [
    ({"home": [{"kind": "number", "title": "A"}]}, "home[0]", "Loại number cần có table."),
    ({"home": [{"kind": "text", "text": ""}]}, "home[0]", "Loại text cần có text."),
    ({"home": [HOME[1] | {"table": "la"}]}, "home[0].table", "Không có bảng la."),
    ({"home": [HOME[1] | {"view": "la"}]}, "home[0].view", "Bảng Hồ sơ không có màn hình la."),
    (
        {"home": [HOME[1] | {"field": "ten"}]},
        "home[0].field",
        "Trường Tên hồ sơ không phải là số",
    ),
    ({"home": [HOME[1] | {"date": "ten"}]}, "home[0].date", "Trường Tên hồ sơ phải là ngày"),
    ({"home": [HOME[3] | {"view": "bang"}]}, "home[0].view", "Khối danh sách chỉ lấy được từ"),
    ({"home": [HOME[3] | {"rows": 50}]}, "home[0].rows", "Giá trị phải nhỏ hơn hoặc bằng 20."),
    (
        {"home": [{"kind": "number", "title": "A", "table": "ho_so", "date": "han"}]},
        "home[0]",
        "Trường date đi kèm period.",
    ),
    (
        {"home": [HOME[0] | {"roles": ["so-ho-so.la"]}]},
        "home[0].roles[0]",
        'Role "so-ho-so.la"',
    ),
    ({"home": [HOME[2] | {"chart": "radar"}]}, "home[0].chart", "Kiểu biểu đồ phải là bar"),
    ({"menu": [{"show": "home"}]}, "menu[0].show", "Ứng dụng chưa có trang chủ."),
    ({"menu": [{"show": "waiting"}]}, "menu[0].show", "Ứng dụng chưa có quy trình nào"),
    ({"menu": [{"table": "la"}]}, "menu[0].table", "Không có bảng la."),
    (
        {"menu": [{"table": "ho_so", "view": "la"}]},
        "menu[0].view",
        "Bảng Hồ sơ không có màn hình",
    ),
    (
        {"menu": [{"title": "A"}]},
        "menu[0]",
        "Mỗi mục của menu cần đúng một trong show và table.",
    ),
    ({"menu": [{"table": "ho_so"}, {"table": "ho_so"}]}, "menu[1]", "Mục này đã có trên menu."),
    (
        {"menu": [{"table": "ho_so", "icon": "sao"}]},
        "menu[0].icon",
        "Biểu tượng phải là table,",
    ),
    ({"color": "purple"}, "color", "Màu của ứng dụng phải là green, teal"),
    ({"logo": "logo.gif"}, "logo", "Logo là một file .png, .jpg, .webp hoặc .svg"),
]


@pytest.mark.parametrize(
    ("changes", "place", "text"), WRONG_PAGES, ids=map(str, range(len(WRONG_PAGES)))
)
def test_each_wrong_page_is_told_at_its_place(changes, place, text):
    [(where, said)] = problems(app(**changes))
    assert where == place
    assert said.startswith(text)


def test_part_opens_no_page_of_its_own():
    entities = [*table(), LINES]
    listed = {"kind": "list", "title": "Trang", "table": "trang"}
    counted = {
        "kind": "number",
        "title": "Số trang",
        "table": "trang",
        "take": "sum",
        "field": "so_to",
    }
    found = problems(app(entities=entities, home=[listed, counted], menu=[{"table": "trang"}]))
    said = "Bảng Trang là bảng con nên không mở riêng được."
    assert found == [("home[0].table", said), ("menu[0].table", said)]


def test_pages_get_screens_with_their_conditions():
    entity = described(Manifest.model_validate(app()).entities)[1]
    opened = entity["views"][0]
    assert opened["where"] == [{"field": "xong", "op": "=", "value": False}]
    assert (opened["kind"], opened["by"], opened["edit"]) == ("list", {"field": "loai"}, True)
    assert (entity["tabs"], entity["prints"]) == ([], [])


def test_changed_screens_are_told_and_touch_no_table():
    before = Manifest.model_validate(app()).entities
    stored = model_change("so_ho_so", [], before).state
    fresh = Manifest.model_validate(app(entities=view())).entities
    change = model_change("so_ho_so", stored, fresh)
    assert change.lines == ["Đổi các màn hình và mẫu in của bảng Hồ sơ."]
    assert change.statements == []


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (None, [("logo", 'Không tìm thấy file "logo.png".')]),
        (b"x" * (LOGO_SIZE + 1), [("logo", 'File "logo.png" lớn hơn 200 KB.')]),
        (b"x", []),
    ],
    ids=["thieu", "qua-lon", "dung"],
)
def test_logo_is_a_small_file_of_the_app(tmp_path, content, expected):
    (tmp_path / MANIFEST).write_text(json.dumps(app(logo="logo.png")), encoding="utf-8")
    if content is not None:
        (tmp_path / "logo.png").write_bytes(content)
    assert check_app(tmp_path).problems == expected
