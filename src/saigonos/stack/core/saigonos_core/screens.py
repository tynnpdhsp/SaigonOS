# SPDX-License-Identifier: Apache-2.0
import re
from collections.abc import Iterator
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from pydantic_core import PydanticCustomError

from saigonos_core.conditions import Condition, names_in
from saigonos_core.patterns import (
    SQL_NAME_PATTERN,
    TEXT_PATTERN,
    FieldName,
    RoleName,
    Take,
    Title,
)

VIEWS = 20
COLUMNS = 20
SORTS = 3
TOTALS = 10
CONDITIONS = 10
TABS = 6
PRINTS = 10
PRINT_BLOCKS = 40
SIGNS = 4
RECEIVERS = 10
BLOCKS = 20
MENU = 60
ROWS = 20
SHOWN_ROWS = 5
PRINTED_LENGTH = 2000
LINE_LENGTH = 200
TABLE_LENGTH = 28
PRINTED = re.compile(r"\{([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?)(?::(chu|ngay))?\}")
PARTS = ("fields", "lines", "links", "comments", "steps", "history")
COLORS = ("green", "teal", "blue", "brown", "red", "gray")
ICONS = (
    *("table", "home", "inbox", "clock", "calendar", "file", "folder", "mail", "users"),
    *("building", "box", "cart", "tool", "money", "chart", "check", "flag", "car", "book"),
)

ViewKind = Literal["list", "board", "calendar", "gallery", "report"]
Each = Literal["day", "week", "month", "quarter", "year"]
Period = Literal["today", "this_week", "this_month", "this_quarter", "this_year"]
Part = Literal[*PARTS]
Paper = Literal["portrait", "landscape"]
PrintKind = Literal["head", "title", "text", "lines", "steps", "signs"]
Align = Literal["left", "center", "right", "justify"]
BlockKind = Literal["text", "number", "chart", "list"]
Chart = Literal["bar", "line", "pie"]
Place = Literal["home", "waiting", "watch"]
AppColor = Literal[*COLORS]
Icon = Literal[*ICONS]
TableName = Annotated[str, Field(pattern=SQL_NAME_PATTERN, max_length=TABLE_LENGTH)]
Conditions = Annotated[list[Condition], Field(max_length=CONDITIONS)]
Line = Annotated[str, Field(pattern=TEXT_PATTERN, max_length=LINE_LENGTH)]

NEEDS = {
    "board": ("by",),
    "calendar": ("date",),
    "gallery": ("image",),
    "report": ("by",),
}
OPTIONS = {
    "label": ("board", "calendar", "gallery"),
    "columns": ("list", "board", "calendar", "gallery"),
    "sort": ("list", "board", "gallery"),
    "by": ("list", "board", "calendar", "report"),
    "split": ("report",),
    "field": ("report",),
    "totals": ("list",),
    "edit": ("list",),
    "date": ("calendar", "report"),
    "until": ("calendar",),
    "image": ("gallery",),
}
BLOCK_NEEDS = {
    "text": ("text",),
    "number": ("title", "table"),
    "chart": ("title", "table", "by"),
    "list": ("title", "table"),
}
BLOCK_OPTIONS = {
    "text": ("text",),
    "table": ("number", "chart", "list"),
    "view": ("number", "chart", "list"),
    "where": ("number", "chart", "list"),
    "field": ("number", "chart"),
    "by": ("chart",),
    "split": ("chart",),
    "date": ("number",),
    "period": ("number",),
}
PRINT_NEEDS = {"title": ("text",), "text": ("text",), "lines": ("table",), "signs": ("signs",)}
PRINT_OPTIONS = {
    "text": ("title", "text"),
    "sub": ("title",),
    "align": ("text",),
    "bold": ("text",),
    "italic": ("text",),
    "over": ("head",),
    "agency": ("head",),
    "number": ("head",),
    "place": ("head",),
    "date": ("head",),
    "table": ("lines",),
    "columns": ("lines",),
    "receivers": ("signs",),
    "signs": ("signs",),
}


def check_parts(
    item: BaseModel, kind: str, options: dict[str, tuple[str, ...]], needs: tuple[str, ...]
) -> None:
    for option, kinds in options.items():
        if getattr(item, option) not in (None, False, "", []) and kind not in kinds:
            raise PydanticCustomError(
                "screen_option",
                "Loại {kind} không dùng được {option}.",
                {"kind": kind, "option": option},
            )
    for option in needs:
        if getattr(item, option) in (None, "", []):
            raise PydanticCustomError(
                "screen_option", "Loại {kind} cần có {option}.", {"kind": kind, "option": option}
            )


def check_measure(take: str, field: str | None) -> None:
    if (field is None) != (take == "count"):
        raise PydanticCustomError(
            "screen_option",
            "Cách đếm dòng không cần field, các cách tính khác cần field.",
        )


class Side(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: FieldName = Field(
        description=(
            "Trường để gom nhóm. Ngoài các trường của thực thể còn có state, owner là người tạo, "
            "owner_unit là đơn vị của người tạo và created_at là lúc tạo. Ví dụ: loai."
        )
    )
    each: Each | None = Field(
        None,
        description=(
            "Với ngày hoặc ngày giờ: day gom theo ngày, week theo tuần, month theo tháng, quarter "
            "theo quý, year theo năm. Mặc định là month."
        ),
    )


class Sort(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: FieldName = Field(description="Trường để sắp xếp. Ví dụ: han_xu_ly.")
    down: StrictBool = Field(False, description="Xếp từ lớn tới nhỏ.")


class View(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: FieldName = Field(description="Tên của màn hình, dùng trong đường dẫn. Ví dụ: cho_duyet.")
    title: Title = Field(description="Tên hiện trên màn hình. Ví dụ: Đơn chờ duyệt.")
    kind: ViewKind = Field(
        "list",
        description=(
            "Kiểu màn hình: list là danh sách, board là bảng Kanban, calendar là lịch, gallery là "
            "lưới ảnh, report là báo cáo tổng hợp hai chiều."
        ),
    )
    roles: list[RoleName] = Field(
        default_factory=list,
        description=(
            "Các role thấy màn hình này. Bỏ trống thì ai xem được thực thể đều thấy. Quyền xem dữ "
            "liệu vẫn theo access."
        ),
    )
    label: FieldName | None = Field(
        None,
        description=(
            "Với board, calendar và gallery là trường hiện thay cho tên của dòng. Ví dụ: owner."
        ),
    )
    columns: list[FieldName] = Field(
        default_factory=list,
        max_length=COLUMNS,
        description=(
            "Các trường hiện kèm tên của mỗi dòng, theo thứ tự. Dùng được cả state, owner, "
            "owner_unit, created_at, updated_at và due_at. Mặc định là 5 trường đầu tiên."
        ),
    )
    where: Conditions = Field(
        default_factory=list,
        description=(
            "Chỉ hiện các dòng đạt mọi điều kiện này. Với ngày và ngày giờ, value nhận thêm các "
            "khoảng this_week, this_month, this_quarter, this_year, last_week, last_month, "
            "last_quarter, last_year, next_week và next_month."
        ),
    )
    sort: list[Sort] = Field(
        default_factory=list,
        max_length=SORTS,
        description="Cách sắp xếp. Mặc định là dòng mới nhất ở trên.",
    )
    by: Side | None = Field(
        None,
        description=(
            "Với list là trường để gom nhóm, với board là trường tạo ra các cột, với calendar là "
            "trường quyết định màu, với report là các dòng của bảng tổng hợp."
        ),
    )
    split: Side | None = Field(None, description="Với report là các cột của bảng tổng hợp.")
    take: Take = Field(
        "count",
        description=(
            "Với report là cách tính: count là đếm dòng, sum là cộng, avg là trung bình, min là "
            "nhỏ nhất, max là lớn nhất."
        ),
    )
    field: FieldName | None = Field(
        None, description="Với report là trường số được tính. Cách count không cần trường này."
    )
    totals: list[FieldName] = Field(
        default_factory=list,
        max_length=TOTALS,
        description="Với list là các trường số có dòng tổng ở cuối bảng và ở mỗi nhóm.",
    )
    edit: StrictBool = Field(
        False, description="Với list, người có quyền sửa được sửa ngay trong bảng."
    )
    date: FieldName | None = Field(
        None,
        description=(
            "Với calendar là trường ngày để xếp dòng vào lịch. Với report là trường ngày để lọc "
            "theo khoảng thời gian, mặc định là created_at."
        ),
    )
    until: FieldName | None = Field(
        None, description="Với calendar là trường ngày kết thúc, cho dòng kéo dài nhiều ngày."
    )
    image: FieldName | None = Field(
        None, description="Với gallery là trường file chứa ảnh hiện trên lưới."
    )

    @model_validator(mode="after")
    def parts_fit_kind(self) -> Self:
        check_parts(self, self.kind, OPTIONS, NEEDS.get(self.kind, ()))
        if self.kind == "report":
            check_measure(self.take, self.field)
        elif self.take != "count":
            check_parts(self, self.kind, {"take": ("report",)}, ())
        return self


class Tab(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title = Field(description="Chữ trên thẻ. Ví dụ: Trao đổi.")
    parts: list[Part] = Field(
        min_length=1,
        description=(
            "Các phần trong thẻ, theo thứ tự: fields là các trường, lines là các bảng con, links "
            "là dòng của thực thể khác trỏ tới dòng này, comments là trao đổi, steps là quá trình "
            "xử lý, history là lịch sử thay đổi."
        ),
    )


class Sign(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Line = Field(description="Chức danh của người ký. Ví dụ: NGƯỜI ĐỀ NGHỊ.")
    note: Line | None = Field(
        None, description="Dòng chữ dưới chức danh. Ví dụ: (Ký, ghi rõ họ tên)."
    )
    name: Line | None = Field(None, description="Họ tên người ký. Ví dụ: {owner}.")


class PrintBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: PrintKind = Field(
        description=(
            "Loại khối: head là phần đầu gồm tên cơ quan, Quốc hiệu và Tiêu ngữ, title là tên văn "
            "bản, text là đoạn chữ, lines là bảng các dòng con, steps là bảng quá trình xử lý, "
            "signs là phần chữ ký."
        )
    )
    text: Annotated[str, Field(max_length=PRINTED_LENGTH)] | None = Field(
        None,
        description=(
            "Nội dung của title và text. Tên trường trong ngoặc nhọn được thay bằng giá trị của "
            "dòng, ví dụ {ly_do} hoặc {phong.ten}. Thêm :chu để viết số bằng chữ, ví dụ "
            "{tong_tien:chu}, thêm :ngay để bỏ giờ của trường ngày giờ, ví dụ {created_at:ngay}."
        ),
    )
    sub: Line | None = Field(None, description="Trích yếu dưới tên văn bản.")
    align: Align | None = Field(
        None,
        description=(
            "Cách căn của text: left là trái, center là giữa, right là phải, justify là đều hai "
            "bên. Mặc định là justify."
        ),
    )
    bold: StrictBool = Field(False, description="Đoạn chữ in đậm.")
    italic: StrictBool = Field(False, description="Đoạn chữ in nghiêng.")
    over: Line | None = Field(None, description="Tên cơ quan chủ quản ở phần đầu.")
    agency: Line | None = Field(
        None, description="Tên cơ quan ở phần đầu. Bỏ trống thì phần đầu chỉ có Quốc hiệu."
    )
    number: Line | None = Field(None, description="Số văn bản ở phần đầu. Ví dụ: Số: {so}.")
    place: Line | None = Field(None, description="Địa danh ở phần đầu. Ví dụ: Hà Nội.")
    date: FieldName | None = Field(
        None, description="Trường ngày của văn bản. Mặc định là ngày in."
    )
    table: TableName | None = Field(None, description="Tên bảng con của lines. Ví dụ: dong_hang.")
    columns: list[FieldName] = Field(
        default_factory=list,
        max_length=COLUMNS,
        description="Các trường của bảng con được in. Mặc định là mọi trường.",
    )
    receivers: list[Line] = Field(
        default_factory=list, max_length=RECEIVERS, description="Các dòng ở mục Nơi nhận của signs."
    )
    signs: list[Sign] = Field(
        default_factory=list, max_length=SIGNS, description="Những người ký, từ trái sang phải."
    )

    @model_validator(mode="after")
    def parts_fit_kind(self) -> Self:
        check_parts(self, self.kind, PRINT_OPTIONS, PRINT_NEEDS.get(self.kind, ()))
        return self


def texts_of(block: PrintBlock) -> Iterator[str]:
    signs = [text for sign in block.signs for text in (sign.title, sign.note, sign.name)]
    own = (block.text, block.sub, block.over, block.agency, block.number, block.place)
    yield from (text for text in (*own, *block.receivers, *signs) if text is not None)


def printed_names(item: "Print") -> list[str]:
    texts = [text for block in item.blocks for text in texts_of(block)]
    names = [found[0] for text in texts for found in PRINTED.findall(text)]
    return [*names, *(block.date for block in item.blocks if block.date), *names_in(item.when)]


class Print(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: FieldName = Field(description="Tên của mẫu in. Ví dụ: phieu_xu_ly.")
    title: Title = Field(description="Tên hiện trên nút In. Ví dụ: Phiếu xử lý.")
    paper: Paper = Field("portrait", description="Khổ A4: portrait là dọc, landscape là ngang.")
    when: Conditions = Field(
        default_factory=list, description="Mẫu chỉ dùng được cho dòng đạt mọi điều kiện này."
    )
    blocks: list[PrintBlock] = Field(
        min_length=1, max_length=PRINT_BLOCKS, description="Các khối của văn bản, theo thứ tự."
    )


class Block(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: BlockKind = Field(
        description=(
            "Loại khối: text là đoạn chữ, number là một số liệu, chart là biểu đồ, list là danh "
            "sách ngắn."
        )
    )
    title: Title | None = Field(None, description="Tên của khối. Ví dụ: Đơn chờ duyệt.")
    text: Annotated[str, Field(max_length=PRINTED_LENGTH)] | None = Field(
        None, description="Nội dung của khối text."
    )
    roles: list[RoleName] = Field(
        default_factory=list,
        description="Các role thấy khối này. Bỏ trống thì ai xem được dữ liệu đều thấy.",
    )
    table: TableName | None = Field(None, description="Thực thể có dữ liệu. Ví dụ: don_nghi.")
    view: FieldName | None = Field(
        None,
        description=(
            "Màn hình mở ra khi bấm vào khối. Khối list lấy cột, bộ lọc và cách sắp xếp của màn "
            "hình này."
        ),
    )
    where: Conditions = Field(
        default_factory=list,
        description="Chỉ tính các dòng đạt mọi điều kiện này, viết như where của views.",
    )
    take: Take = Field("count", description="Cách tính của number và chart, như ở views.")
    field: FieldName | None = Field(
        None, description="Trường số được tính. Cách count không cần trường này."
    )
    by: Side | None = Field(None, description="Với chart là trường của trục ngang.")
    split: Side | None = Field(
        None, description="Với chart là trường chia mỗi cột hoặc đường thành nhiều màu."
    )
    chart: Chart = Field("bar", description="Kiểu biểu đồ: bar là cột, line là đường, pie là tròn.")
    date: FieldName | None = Field(
        None, description="Với number là trường ngày để tính theo period. Mặc định là created_at."
    )
    period: Period | None = Field(
        None,
        description=(
            "Với number, chỉ tính trong khoảng này và so với khoảng liền trước: today, this_week, "
            "this_month, this_quarter hoặc this_year."
        ),
    )
    rows: int = Field(SHOWN_ROWS, strict=True, ge=1, le=ROWS, description="Số dòng của khối list.")

    @model_validator(mode="after")
    def parts_fit_kind(self) -> Self:
        check_parts(self, self.kind, BLOCK_OPTIONS, BLOCK_NEEDS[self.kind])
        if self.kind in ("number", "chart"):
            check_measure(self.take, self.field)
        if self.date is not None and self.period is None:
            raise PydanticCustomError("screen_option", "Trường date đi kèm period.")
        return self


class MenuItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    show: Place | None = Field(
        None,
        description=(
            "Trang có sẵn: home là trang chủ, waiting là Chờ tôi xử lý, watch là Theo dõi xử lý."
        ),
    )
    table: TableName | None = Field(None, description="Thực thể được mở. Ví dụ: don_nghi.")
    view: FieldName | None = Field(
        None, description="Màn hình của thực thể. Mặc định là màn hình đầu tiên."
    )
    title: Title | None = Field(
        None, description="Chữ trên menu. Mặc định là tên của trang, của màn hình hoặc thực thể."
    )
    icon: Icon | None = Field(None, description="Biểu tượng: " + ", ".join(ICONS) + ".")
    group: Title | None = Field(
        None, description="Tên của một nhóm mới trên menu, bắt đầu từ mục này."
    )

    @model_validator(mode="after")
    def opens_one_page(self) -> Self:
        if (self.show is None) == (self.table is None) or (self.view and not self.table):
            raise PydanticCustomError(
                "screen_option", "Mỗi mục của menu cần đúng một trong show và table."
            )
        return self
