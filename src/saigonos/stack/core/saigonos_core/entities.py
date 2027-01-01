# SPDX-License-Identifier: Apache-2.0
import math
import re
from datetime import date, datetime, time
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from pydantic_core import PydanticCustomError

from saigonos_core.automations import AUTOMATIONS, Automation
from saigonos_core.conditions import ME, NOW, OPERATORS, TODAY, Condition
from saigonos_core.expressions import LONGEST as LONGEST_FORMULA
from saigonos_core.patterns import (
    NAME_RULE,
    PATH_RULE,
    ROLE_RULE,
    SQL_NAME_PATTERN,
    TEXT_PATTERN,
    TITLE_RULE,
    Color,
    FieldName,
    RoleName,
    Take,
    Title,
)
from saigonos_core.public_forms import PUBLIC_RULES, PublicForm
from saigonos_core.screen_rules import SCREEN_LITERALS, SCREEN_RULES, TAKE_LITERAL
from saigonos_core.screens import PRINTS, TABS, VIEWS, Print, Tab, View
from saigonos_core.workflows import DUE_AT, STATE, STATE_AT, Workflow

ENTITIES = 40
FIELDS = 60
CHOICES = 100
ENTITY_LENGTH = 28
HINT_LENGTH = 200
TEXT_LENGTH = 200
LONG_TEXT_LENGTH = 5000
LONGEST_TEXT = 100_000
LONGEST_UNIQUE = 500
RULES = 20
CONDITIONS = 10
MESSAGE_LENGTH = 200
UNIT_LENGTH = 20
DECIMALS = 6
MONEY_DECIMALS = 2
MOST_FILES = 20
MOST_PEOPLE = 50
MOST_LINKS = 50
SEARCH_FIELD = "search_text"
VIEW = "_view"
PARENT = "parent"
POSITION = "position"
OWNER = "owner"
UNIT = "owner_unit"
SYSTEM_FIELDS = (
    "id",
    OWNER,
    "owner_name",
    UNIT,
    "created_at",
    "updated_at",
    SEARCH_FIELD,
    PARENT,
    POSITION,
)
QUERY_WORDS = (
    "select",
    "order",
    "limit",
    "offset",
    "columns",
    "on_conflict",
    "and",
    "or",
    "not",
)
TYPES = {
    "text": "một dòng chữ",
    "long_text": "đoạn văn bản",
    "integer": "số nguyên",
    "number": "số",
    "boolean": "có hoặc không",
    "date": "ngày",
    "datetime": "ngày và giờ",
    "time": "giờ trong ngày",
    "choice": "một trong các lựa chọn",
    "multi_choice": "một hoặc nhiều lựa chọn",
    "reference": "một dòng của thực thể khác",
    "person": "một hoặc nhiều người dùng của ứng dụng",
    "file": "file đính kèm",
    "code": "mã tự tăng",
    "formula": "kết quả của công thức",
    "rollup": "số liệu tính từ các dòng của thực thể khác",
}
COMPUTED = ("code", "formula", "rollup")
FORMATS = {
    "email": "^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+([.][A-Za-z0-9-]+)+$",
    "phone": "^[+]?[0-9][0-9 .()-]{5,18}[0-9]$",
    "url": "^https?://[^[:space:]]+$",
}
CODE_PART = re.compile(r"\{(?:(year|month)|number:([1-9])(:year)?)\}")
CODE_TEXT = re.compile(r"[A-Za-z0-9./_-]*")
YEARLY = ":year}"
CODE_LENGTH = 40
TYPED = ("text", "long_text", "integer", "number", "boolean", "date", "datetime", "time")
CHOSEN = ("choice", "multi_choice", "reference", "person", "file")
OPTIONS = {
    "required": (*TYPED, *CHOSEN),
    "max_length": ("text", "long_text"),
    "format": ("text",),
    "min": ("integer", "number"),
    "max": ("integer", "number"),
    "unit": ("integer", "number", "formula", "rollup"),
    "decimals": ("number", "formula", "rollup"),
    "plain": ("integer", "formula", "rollup"),
    "choices": ("choice", "multi_choice"),
    "entity": ("reference",),
    "unique": (
        *("text", "integer", "number", "date", "datetime", "time"),
        *("choice", "reference", "person"),
    ),
    "default": (*TYPED, "choice", "person"),
    "role": ("person",),
    "many": ("file", "person", "reference"),
    "editors": (*TYPED, *CHOSEN),
    "viewers": (*TYPED, *CHOSEN, *COMPUTED),
    "pattern": ("code",),
    "at": ("code",),
    "formula": ("formula",),
    "rollup": ("rollup",),
    "show_when": (*TYPED, *CHOSEN),
}
NEEDED = {
    "choice": "choices",
    "multi_choice": "choices",
    "reference": "entity",
    "code": "pattern",
    "formula": "formula",
    "rollup": "rollup",
}
LABELS = ("text", "code", "long_text")
LARGEST_WHOLE = 2**63 - 1

SERVICE_RULE = "Hãy chọn một service đã khai báo trong services. Ví dụ: ai."
CALL_RULE = (
    'Đường dẫn bắt đầu bằng dấu "/", không có khoảng trắng và dấu "#". '
    "Ví dụ: /cong-ty/{ma_so_thue}."
)
RESULT_RULE = (
    "Vị trí của kết quả gồm các tên cách nhau bằng dấu chấm. Ví dụ: choices.0.message.content."
)
ENTITY_RULES = {
    ("entities", "name"): NAME_RULE.format(example="thiet_bi"),
    ("entities", "title"): TITLE_RULE,
    ("entities", "label"): NAME_RULE.format(example="ten"),
    ("entities", "fields", "name"): NAME_RULE.format(example="ngay_mua"),
    ("entities", "fields", "title"): TITLE_RULE,
    ("entities", "fields", "hint"): TITLE_RULE,
    ("entities", "fields", "entity"): NAME_RULE.format(example="phong"),
    ("entities", "fields", "choices", "value"): NAME_RULE.format(example="dang_dung"),
    ("entities", "fields", "choices", "title"): TITLE_RULE,
    ("entities", "fields", "choices", "replaces"): NAME_RULE.format(example="con_dung"),
    ("entities", "fields", "group"): TITLE_RULE,
    ("entities", "fields", "role"): ROLE_RULE,
    ("entities", "fields", "editors"): ROLE_RULE,
    ("entities", "fields", "viewers"): ROLE_RULE,
    ("entities", "fields", "rollup", "match", "field"): NAME_RULE.format(example="nguoi"),
    ("entities", "fields", "rollup", "match", "to"): NAME_RULE.format(example="owner"),
    ("entities", "fields", "unit"): TITLE_RULE,
    ("entities", "fields", "formula"): TITLE_RULE,
    ("entities", "fields", "pattern"): TITLE_RULE,
    ("entities", "fields", "rollup", "table"): NAME_RULE.format(example="dong_hang"),
    ("entities", "fields", "rollup", "link"): NAME_RULE.format(example="de_nghi"),
    ("entities", "fields", "rollup", "field"): NAME_RULE.format(example="thanh_tien"),
    ("entities", "fields", "rollup", "where", "field"): PATH_RULE,
    ("entities", "fields", "rollup", "where", "other"): PATH_RULE,
    ("entities", "fields", "show_when", "field"): PATH_RULE,
    ("entities", "fields", "show_when", "other"): PATH_RULE,
    ("entities", "part_of"): NAME_RULE.format(example="de_nghi"),
    ("entities", "rules", "name"): NAME_RULE.format(example="ngay_hop_le"),
    ("entities", "rules", "message"): TITLE_RULE,
    ("entities", "rules", "fields"): NAME_RULE.format(example="phong"),
    ("entities", "rules", "start"): NAME_RULE.format(example="bat_dau"),
    ("entities", "rules", "end"): NAME_RULE.format(example="ket_thuc"),
    ("entities", "rules", "when", "field"): PATH_RULE,
    ("entities", "rules", "when", "other"): PATH_RULE,
    ("entities", "rules", "check", "field"): PATH_RULE,
    ("entities", "rules", "check", "other"): PATH_RULE,
    ("entities", "access", "roles"): ROLE_RULE,
    ("entities", "access", "person"): NAME_RULE.format(example="nguoi_xu_ly"),
    ("entities", "fields", "at"): NAME_RULE.format(example="da_ky"),
    **{
        ("entities", "workflow", *place): NAME_RULE.format(example=example)
        for place, example in (
            (("states", "name"), "cho_duyet"),
            (("states", "replaces"), "cho_xu_ly"),
            (("states", "deadline", "field"), "han_xu_ly"),
            (("states", "deadline", "then"), "tu_dong_y"),
            (("actions", "name"), "gui"),
            (("actions", "from"), "soan"),
            (("actions", "to"), "cho_duyet"),
            (("actions", "fields"), "ly_do_tu_choi"),
            (("actions", "optional"), "ghi_chu"),
            (("actions", "by", "person"), "nguoi_duyet"),
            (("existing",), "dong_y"),
        )
    },
    **{
        ("entities", "automations", *place): NAME_RULE.format(example=example)
        for place, example in (
            (("name",), "bao_quan_ly"),
            (("on", "fields"), "trang_thai"),
            (("on", "states"), "cho_duyet"),
            (("on", "field"), "han_tra"),
            (("do", "to", "person"), "nguoi_xu_ly"),
            (("do", "to", "email"), "email_lien_he"),
            (("do", "link"), "thiet_bi"),
            (("do", "table"), "nhat_ky"),
            (("do", "action"), "tu_dong_y"),
            (("do", "values", "field"), "trang_thai"),
            (("do", "results", "field"), "tom_tat"),
        )
    },
    ("entities", "automations", "title"): TITLE_RULE,
    ("entities", "automations", "do", "title"): TITLE_RULE,
    ("entities", "automations", "do", "service"): SERVICE_RULE,
    ("entities", "automations", "do", "path"): CALL_RULE,
    ("entities", "automations", "do", "results", "path"): RESULT_RULE,
    ("entities", "automations", "do", "to", "roles"): ROLE_RULE,
    ("entities", "automations", "do", "values", "copy"): PATH_RULE,
    ("entities", "automations", "do", "values", "formula"): TITLE_RULE,
    ("entities", "automations", "on", "at"): "Giờ chạy có dạng 08:00.",
    ("entities", "automations", "when", "field"): PATH_RULE,
    ("entities", "automations", "when", "other"): PATH_RULE,
    ("entities", "workflow", "states", "title"): TITLE_RULE,
    ("entities", "workflow", "actions", "title"): TITLE_RULE,
    ("entities", "workflow", "actions", "by", "roles"): ROLE_RULE,
    ("entities", "workflow", "actions", "when", "field"): PATH_RULE,
    ("entities", "workflow", "actions", "when", "other"): PATH_RULE,
    **{("entities", *place): rule for place, rule in (SCREEN_RULES | PUBLIC_RULES).items()},
}
ENTITY_LITERALS = {
    ("entities", "fields", "type"): f"Kiểu của trường phải là {', '.join(TYPES)}.",
    ("entities", "fields", "choices", "color"): (
        "Màu của lựa chọn phải là gray, blue, green, gold hoặc red."
    ),
    ("entities", "access", "allow"): "Quyền phải là read, create, update hoặc delete.",
    ("entities", "fields", "format"): "Dạng của trường chữ phải là email, phone hoặc url.",
    ("entities", "fields", "rollup", "take"): TAKE_LITERAL,
    ("entities", "rules", "kind"): "Loại quy tắc phải là check, unique hoặc no_overlap.",
    ("entities", "automations", "on", "event"): (
        "Lúc chạy phải là create, change, state, late, day hoặc schedule."
    ),
    ("entities", "automations", "on", "every"): "Lịch phải là day, week hoặc month.",
    ("entities", "automations", "do", "kind"): (
        "Việc cần làm phải là notify, set, add, act hoặc call."
    ),
    ("entities", "automations", "do", "method"): (
        "Phương thức phải là GET, POST, PUT, PATCH hoặc DELETE."
    ),
    ("entities", "workflow", "states", "color"): (
        "Màu của trạng thái phải là gray, blue, green, gold hoặc red."
    ),
    ("entities", "workflow", "states", "deadline", "unit"): (
        "Đơn vị của hạn xử lý phải là hours, days hoặc workdays."
    ),
    ("entities", "workflow", "actions", "note"): (
        "Ý kiến của người bấm phải là none, optional hoặc required."
    ),
    ("entities", "workflow", "actions", "style"): (
        "Kiểu nút phải là primary, secondary hoặc danger."
    ),
    ("entities", "workflow", "actions", "votes"): (
        "Số người phải cùng bấm là all hoặc một số từ 2 đến 20."
    ),
    **{
        ("entities", *place, "op"): f"Phép so sánh phải là {', '.join(OPERATORS)}."
        for place in (
            ("fields", "show_when"),
            ("fields", "rollup", "where"),
            ("rules", "when"),
            ("rules", "check"),
            ("workflow", "actions", "when"),
            ("automations", "when"),
            ("views", "where"),
            ("prints", "when"),
        )
    },
    **{("entities", *place): text for place, text in SCREEN_LITERALS.items()},
}
ENTITY_ERRORS = frozenset(
    {
        "field_option",
        "field_option_missing",
        "field_default",
        "field_range",
        "field_reserved",
        "field_query_word",
        "field_unique_length",
        "duplicate_field",
        "duplicate_choice",
        "duplicate_entity",
        "entity_label",
        "entity_missing",
        "entity_itself",
        "entity_role",
        "entity_access",
        "entity_scope",
        "entity_part",
        "field_decimals",
        "field_pattern",
        "field_formula",
        "field_rollup",
        "field_viewers",
        "duplicate_group",
        "choice_replaced",
        "condition_sides",
        "condition",
        "rule_parts",
        "duplicate_rule",
        "automation",
        "automation_part",
        "automation_receiver",
        "automation_value",
        "workflow",
        "workflow_deadline",
        "workflow_doer",
        "screen",
        "screen_option",
        "public_form",
    }
)

FieldType = Literal[
    "text",
    "long_text",
    "integer",
    "number",
    "boolean",
    "date",
    "datetime",
    "time",
    "choice",
    "multi_choice",
    "reference",
    "person",
    "file",
    "code",
    "formula",
    "rollup",
]
TextFormat = Literal["email", "phone", "url"]
RuleKind = Literal["check", "unique", "no_overlap"]
Right = Literal["read", "create", "update", "delete"]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
EntityName = Annotated[str, Field(pattern=SQL_NAME_PATTERN, max_length=ENTITY_LENGTH)]
Conditions = Annotated[list[Condition], Field(max_length=CONDITIONS)]


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: FieldName = Field(description="Giá trị được lưu. Ví dụ: dang_dung.")
    title: Title = Field(description="Chữ hiện trên màn hình. Ví dụ: Đang dùng.")
    color: Color = Field(
        "gray", description="Màu của nhãn trên màn hình: gray, blue, green, gold hoặc red."
    )
    replaces: list[FieldName] = Field(
        default_factory=list,
        max_length=CHOICES,
        description=(
            "Các giá trị cũ đã bỏ. Khi cài đặt, các dòng đang có giá trị cũ được chuyển sang "
            "lựa chọn này."
        ),
    )


class Match(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: FieldName = Field(description="Trường của thực thể này. Ví dụ: nguoi.")
    to: FieldName = Field(
        description=(
            "Trường của thực thể được tính, có cùng giá trị với field. Với kiểu person, owner là "
            "người tạo dòng."
        )
    )


class Rollup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: EntityName = Field(description="Tên thực thể có các dòng cần tính. Ví dụ: dong_hang.")
    link: FieldName | None = Field(
        None,
        description=(
            "Trường reference của thực thể đó trỏ về thực thể này. Bỏ qua khi thực thể đó là "
            "bảng con hoặc khi dùng match."
        ),
    )
    match: list[Match] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Các cặp trường có cùng giá trị, dùng khi hai thực thể không liên kết với nhau. "
            "Ví dụ: cùng người và cùng năm."
        ),
    )
    take: Take = Field(
        description=(
            "Cách tính: count là đếm dòng, sum là cộng, avg là trung bình, min là nhỏ nhất, "
            "max là lớn nhất."
        )
    )
    field: FieldName | None = Field(
        None, description="Trường được tính. Cách count không cần trường này."
    )
    where: Conditions = Field(
        default_factory=list, description="Chỉ tính các dòng đạt mọi điều kiện này."
    )


EXAMPLES = {"date": "2026-12-30", "datetime": "2026-12-30T08:00:00+07:00", "time": "08:30"}


def default_problem(field: "EntityField") -> str | None:
    value = field.default
    kind = field.type
    if kind == "boolean":
        return None if isinstance(value, bool) else "Giá trị mặc định phải là true hoặc false."
    if kind in ("integer", "number"):
        if isinstance(value, bool) or not isinstance(value, int | float):
            return "Giá trị mặc định phải là một số."
        if not math.isfinite(value):
            return "Giá trị mặc định phải là một số."
        if kind == "integer" and (value != int(value) or abs(value) > LARGEST_WHOLE):
            return "Giá trị mặc định phải là một số nguyên."
        if (field.min is not None and value < field.min) or (
            field.max is not None and value > field.max
        ):
            return "Giá trị mặc định nằm ngoài khoảng từ min đến max."
        return None
    if kind == "person":
        return None if value == ME else "Giá trị mặc định của kiểu person phải là me."
    if not isinstance(value, str) or value != value.strip() or not value:
        return "Giá trị mặc định phải là một chuỗi không trống, không có khoảng trắng ở hai đầu."
    if kind == "choice" and value not in {choice.value for choice in field.choices or []}:
        return "Giá trị mặc định phải là một trong các lựa chọn."
    if kind in ("text", "long_text") and len(value) > field.longest:
        return f"Giá trị mặc định dài tối đa {field.longest} ký tự."
    if (kind, value) in (("date", TODAY), ("datetime", NOW)):
        return None
    if kind in EXAMPLES:
        try:
            if kind == "date":
                date.fromisoformat(value)
            elif kind == "time":
                time.fromisoformat(value)
            elif datetime.fromisoformat(value).tzinfo is None:
                raise ValueError
        except ValueError:
            return f"Giá trị mặc định phải có dạng {EXAMPLES[kind]}."
    return None


def pattern_problem(pattern: str) -> str | None:
    rest = CODE_PART.sub("", pattern)
    numbers = [found[2] for found in CODE_PART.finditer(pattern) if found[2]]
    if not CODE_TEXT.fullmatch(rest):
        return (
            "Mẫu mã gồm chữ cái không dấu, chữ số, các dấu . / _ - và các phần {year}, {month}, "
            "{number:4}."
        )
    if len(numbers) != 1:
        return "Mẫu mã phải có đúng một phần số thứ tự, ví dụ {number:4}."
    if YEARLY in pattern and "{year}" in pattern:
        return "Mẫu mã đã có {year} nên phần số thứ tự không cần thêm :year."
    if "{month}" in pattern and "{year}" not in pattern:
        return "Mẫu mã có {month} thì phải có cả {year}, để mã không trùng giữa các năm."
    return None


class EntityField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: FieldName = Field(description="Tên cột. Ví dụ: ngay_mua.")
    title: Title = Field(description="Tên hiện trên màn hình. Ví dụ: Ngày mua.")
    type: FieldType = Field(
        "text",
        description="Kiểu của trường: "
        + ", ".join(f"{name} là {text}" for name, text in TYPES.items())
        + ".",
    )
    required: StrictBool = Field(False, description="Trường bắt buộc phải có giá trị.")
    unique: StrictBool = Field(False, description="Hai dòng không được có cùng giá trị.")
    hint: Annotated[str, Field(pattern=TEXT_PATTERN, max_length=HINT_LENGTH)] | None = Field(
        None, description="Câu hướng dẫn hiện dưới ô nhập."
    )
    max_length: int | None = Field(
        None,
        ge=1,
        le=LONGEST_TEXT,
        description=(
            f"Số ký tự tối đa. Mặc định là {TEXT_LENGTH} với text và "
            f"{LONG_TEXT_LENGTH} với long_text."
        ),
    )
    min: Number | None = Field(None, description="Giá trị nhỏ nhất của integer, number.")
    max: Number | None = Field(None, description="Giá trị lớn nhất của integer, number.")
    format: TextFormat | None = Field(
        None, description="Dạng của trường text: email, phone là số điện thoại, url là đường dẫn."
    )
    unit: Annotated[str, Field(pattern=TEXT_PATTERN, max_length=UNIT_LENGTH)] | None = Field(
        None, description="Đơn vị hiện sau số. Ví dụ: đồng, %, kg."
    )
    decimals: int | None = Field(
        None,
        ge=0,
        le=DECIMALS,
        description=(
            "Số chữ số thập phân. Kết quả của công thức và của cách tính avg mặc định có "
            f"{MONEY_DECIMALS} chữ số."
        ),
    )
    plain: StrictBool = Field(
        False, description="Hiện số liền, không tách hàng nghìn. Dùng cho năm hoặc mã số."
    )
    choices: list[Choice] | None = Field(
        None,
        min_length=1,
        max_length=CHOICES,
        description="Các lựa chọn của kiểu choice và multi_choice.",
    )
    entity: EntityName | None = Field(
        None, description="Tên thực thể mà kiểu reference trỏ tới. Ví dụ: phong."
    )
    default: StrictBool | int | float | str | None = Field(
        None,
        description=(
            "Giá trị mặc định. Trường bắt buộc thêm vào thực thể đã có phải khai giá trị này, "
            "để các dòng cũ có giá trị. Với date, today là ngày nhập. Với datetime, now là thời "
            "điểm nhập. Với person, me là người nhập."
        ),
    )
    role: RoleName | None = Field(
        None, description="Role mà người được chọn ở kiểu person phải có. Ví dụ: don-tu.duyet."
    )
    many: StrictBool = Field(
        False,
        description=(
            f"Kiểu file nhận nhiều file, tối đa {MOST_FILES} file. Kiểu person chọn được nhiều "
            f"người, tối đa {MOST_PEOPLE} người. Kiểu reference chọn được nhiều dòng, tối đa "
            f"{MOST_LINKS} dòng."
        ),
    )
    editors: list[RoleName] = Field(
        default_factory=list,
        description=(
            "Các role được nhập và sửa trường này. Bỏ trống thì ai sửa được dòng đều sửa được."
        ),
    )
    viewers: list[RoleName] = Field(
        default_factory=list,
        description=(
            "Các role được xem trường này, ví dụ lương hoặc số căn cước. Bỏ trống thì ai xem được "
            "dòng đều xem được. Người khác nhận giá trị trống ở mọi lời gọi API."
        ),
    )
    pattern: Annotated[str, Field(pattern=TEXT_PATTERN, max_length=CODE_LENGTH)] | None = Field(
        None,
        description=(
            "Mẫu của kiểu code. Phần {number:4} là số thứ tự có 4 chữ số, {year} là năm và "
            "{month} là tháng tạo dòng. Có năm hoặc tháng thì số thứ tự đếm lại từ 1 ở mỗi năm "
            "hoặc mỗi tháng. Phần {number:2:year} cũng đếm lại mỗi năm mà không cần ghi năm trong "
            "mã. Ví dụ: DN-{year}-{number:4}."
        ),
    )
    at: FieldName | None = Field(
        None,
        description=(
            "Trạng thái của workflow mà khi tới, kiểu code mới được cấp mã. Mặc định là cấp mã khi "
            "thêm dòng. Ví dụ: da_ky."
        ),
    )
    formula: Annotated[str, Field(pattern=TEXT_PATTERN, max_length=LONGEST_FORMULA)] | None = Field(
        None,
        description=(
            "Công thức của kiểu formula, dùng tên trường và các phép tính như Excel. "
            "Ví dụ: so_luong * don_gia."
        ),
    )
    rollup: Rollup | None = Field(None, description="Cách tính của kiểu rollup.")
    show_when: Conditions = Field(
        default_factory=list,
        description=(
            "Trường chỉ hiện khi dòng đạt mọi điều kiện này. Khi không hiện, trường để trống và "
            "không bắt buộc."
        ),
    )
    group: Title | None = Field(
        None, description="Tên của một nhóm mới trên form, bắt đầu từ trường này."
    )
    wide: StrictBool = Field(False, description="Ô nhập rộng cả dòng của form.")

    @property
    def computed(self) -> bool:
        return self.type in COMPUTED

    @property
    def needed(self) -> bool:
        return self.required and not self.show_when

    @property
    def yearly(self) -> bool:
        return self.type == "code" and YEARLY in (self.pattern or "")

    @property
    def single(self) -> bool:
        return self.unique or (self.type == "code" and not self.yearly)

    @property
    def scale(self) -> int | None:
        averaged = self.rollup is not None and self.rollup.take == "avg"
        return (
            MONEY_DECIMALS
            if self.decimals is None and (self.formula or averaged)
            else self.decimals
        )

    @property
    def longest(self) -> int:
        fallback = TEXT_LENGTH if self.type == "text" else LONG_TEXT_LENGTH
        return self.max_length or fallback

    @model_validator(mode="after")
    def options_fit_type(self) -> Self:
        if self.name in SYSTEM_FIELDS:
            raise PydanticCustomError(
                "field_reserved",
                'Lõi đã tạo sẵn trường "{name}". Hãy đặt tên khác.',
                {"name": self.name},
            )
        if self.name in QUERY_WORDS:
            raise PydanticCustomError(
                "field_query_word",
                'Tên "{name}" trùng tham số của API. Hãy đặt tên khác.',
                {"name": self.name},
            )
        for option, types in OPTIONS.items():
            value = getattr(self, option)
            if value not in (None, False, []) and self.type not in types:
                raise PydanticCustomError(
                    "field_option",
                    "Kiểu {type} không dùng được {option}.",
                    {"type": self.type, "option": option},
                )
        needed = NEEDED.get(self.type)
        if needed is not None and getattr(self, needed) is None:
            raise PydanticCustomError(
                "field_option_missing",
                "Kiểu {type} cần có {option}.",
                {"type": self.type, "option": needed},
            )
        if self.unique and self.many:
            raise PydanticCustomError(
                "field_option",
                "Kiểu {type} không dùng được {option}.",
                {"type": f"{self.type} có many", "option": "unique"},
            )
        if self.unique and self.type == "text" and self.longest > LONGEST_UNIQUE:
            raise PydanticCustomError(
                "field_unique_length",
                "Trường unique có max_length tối đa {longest}.",
                {"longest": LONGEST_UNIQUE},
            )
        if self.min is not None and self.max is not None and self.min > self.max:
            raise PydanticCustomError("field_range", "Giá trị min phải nhỏ hơn hoặc bằng max.")
        values = [choice.value for choice in self.choices or []]
        for index, value in enumerate(values):
            if value in values[:index]:
                raise PydanticCustomError(
                    "duplicate_choice",
                    'Lựa chọn "{value}" được khai báo hai lần.',
                    {"value": value},
                )
        replaced = [value for choice in self.choices or [] for value in choice.replaces]
        if len(set(replaced)) < len(replaced) or set(replaced) & set(values):
            raise PydanticCustomError(
                "choice_replaced",
                "Mỗi giá trị cũ chỉ được thay bằng một lựa chọn và không được trùng một lựa chọn "
                "đang dùng.",
            )
        if self.pattern is not None:
            problem = pattern_problem(self.pattern)
            if problem is not None:
                raise PydanticCustomError("field_pattern", "{problem}", {"problem": problem})
        if self.default is not None:
            problem = default_problem(self)
            if problem is not None:
                raise PydanticCustomError("field_default", "{problem}", {"problem": problem})
        return self


class EntityAccess(BaseModel):
    model_config = ConfigDict(extra="forbid")

    roles: list[RoleName] = Field(min_length=1, description="Các role có quyền.")
    allow: list[Right] = Field(
        min_length=1,
        description=(
            "Các quyền: read là xem, create là thêm, update là sửa, delete là xóa. "
            "Quyền update và delete gồm cả quyền read."
        ),
    )
    own: StrictBool = Field(False, description="Chỉ áp dụng cho các dòng do chính người đó tạo.")
    unit: StrictBool = Field(
        False, description="Chỉ áp dụng cho các dòng do người cùng đơn vị tạo."
    )
    person: FieldName | None = Field(
        None,
        description=(
            "Chỉ áp dụng cho các dòng ghi chính người đó ở trường person này. Ví dụ: nguoi_xu_ly."
        ),
    )

    @model_validator(mode="after")
    def has_one_scope(self) -> Self:
        if self.own + self.unit + (self.person is not None) > 1:
            raise PydanticCustomError(
                "entity_scope", "Mỗi mục quyền chỉ dùng một trong own, unit và person."
            )
        return self

    @property
    def rights(self) -> frozenset[str]:
        found = set(self.allow)
        return frozenset(found | {"read"} if found & {"update", "delete"} else found)


class EntityRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: FieldName = Field(description="Tên của quy tắc. Ví dụ: ngay_hop_le.")
    kind: RuleKind = Field(
        description=(
            "Loại quy tắc: check là điều kiện mà dòng phải đạt, unique là không có hai dòng "
            "trùng nhau ở mọi trường trong fields, no_overlap là không có hai dòng cùng fields "
            "mà trùng khoảng từ start đến end."
        )
    )
    message: Annotated[str, Field(pattern=TEXT_PATTERN, max_length=MESSAGE_LENGTH)] = Field(
        description="Câu báo cho người nhập khi dòng không đạt quy tắc."
    )
    when: Conditions = Field(
        default_factory=list, description="Quy tắc chỉ áp dụng cho dòng đạt mọi điều kiện này."
    )
    check: Conditions = Field(
        default_factory=list, description="Các điều kiện mà dòng phải đạt, với loại check."
    )
    fields: list[FieldName] = Field(
        default_factory=list,
        max_length=5,
        description="Các trường cần xét, với loại unique và no_overlap.",
    )
    start: FieldName | None = Field(
        None, description="Trường ngày hoặc ngày giờ bắt đầu, với loại no_overlap."
    )
    end: FieldName | None = Field(
        None, description="Trường ngày hoặc ngày giờ kết thúc, với loại no_overlap."
    )

    @model_validator(mode="after")
    def parts_fit_kind(self) -> Self:
        ranged = self.start is not None and self.end is not None
        fits = {
            "check": self.check and not self.fields and self.start is self.end is None,
            "unique": self.fields and not self.check and self.start is self.end is None,
            "no_overlap": self.fields and ranged and not self.check,
        }
        if not fits[self.kind]:
            raise PydanticCustomError(
                "rule_parts",
                "Quy tắc check cần check. Quy tắc unique cần fields. Quy tắc no_overlap cần "
                "fields, start và end.",
            )
        return self


class Entity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: EntityName = Field(description="Tên bảng trong schema của ứng dụng. Ví dụ: thiet_bi.")
    title: Title = Field(description="Tên hiện trên màn hình. Ví dụ: Thiết bị.")
    label: FieldName | None = Field(
        None,
        description=(
            "Trường kiểu text, code, long_text hoặc công thức cho ra chữ, dùng làm tên của mỗi "
            "dòng. "
            "Mặc định là trường text đầu tiên không có format và không giới hạn người xem, sau đó "
            "tới code và long_text."
        ),
    )
    fields: list[EntityField] = Field(
        min_length=1, max_length=FIELDS, description="Các trường của thực thể."
    )
    part_of: EntityName | None = Field(
        None,
        description=(
            "Tên thực thể cha. Thực thể này là bảng con: các dòng được nhập trong form của dòng "
            "cha và có quyền theo dòng cha. Ví dụ: de_nghi."
        ),
    )
    access: list[EntityAccess] = Field(
        default_factory=list,
        description="Quyền của các role trên thực thể. Bảng con không khai mục này.",
    )
    rules: list[EntityRule] = Field(
        default_factory=list, max_length=RULES, description="Các quy tắc mà mỗi dòng phải đạt."
    )
    workflow: Workflow | None = Field(
        None,
        description=(
            "Quy trình của mỗi dòng: các trạng thái, các hành động và người được thực hiện. Lõi "
            "thêm trường state là trạng thái, state_at là lúc tới trạng thái và due_at là hạn xử "
            "lý. Điều kiện và công thức dùng được trường state."
        ),
    )

    automations: list[Automation] = Field(
        default_factory=list,
        max_length=AUTOMATIONS,
        description="Các việc hệ thống tự làm khi dòng thay đổi, tới một ngày hoặc theo lịch.",
    )
    comments: StrictBool = Field(
        False,
        description=(
            "Trang của mỗi dòng có phần trao đổi. Ai xem được dòng thì viết được, nhắc tên người "
            "khác và đính kèm file."
        ),
    )

    views: list[View] = Field(
        default_factory=list,
        max_length=VIEWS,
        description=(
            "Các màn hình của thực thể: danh sách, bảng Kanban, lịch, lưới ảnh và báo cáo. Không "
            "khai thì có một danh sách mọi dòng."
        ),
    )
    tabs: list[Tab] = Field(
        default_factory=list,
        max_length=TABS,
        description=(
            "Các thẻ của trang chi tiết và thứ tự các phần. Phần không có trong thẻ nào thì không "
            "hiện. Không khai thì mọi phần nằm trên một trang."
        ),
    )
    prints: list[Print] = Field(
        default_factory=list,
        max_length=PRINTS,
        description="Các mẫu in của mỗi dòng, in ra giấy A4 hoặc tải về file Word.",
    )
    public: PublicForm | None = Field(
        None,
        description=(
            "Biểu mẫu để người chưa đăng nhập gửi dữ liệu vào bảng, tại đường dẫn "
            "/apps/<ứng dụng>/gui/<thực thể>."
        ),
    )

    @property
    def label_field(self) -> str:
        named = [field for field in self.fields if field.format is None and not field.viewers]
        texts = [field.name for kind in LABELS for field in named if field.type == kind]
        return self.label or next(iter(texts), "id")

    @property
    def sections(self) -> list[str]:
        return [field.group for field in self.fields if field.group is not None]

    @property
    def masked(self) -> list[EntityField]:
        return [field for field in self.fields if field.viewers]

    # Bảng có trường giới hạn người xem được đọc qua một view che các trường đó
    @property
    def source(self) -> str:
        return f"{self.name}{VIEW}" if self.masked else self.name

    def field(self, name: str) -> EntityField | None:
        return next((field for field in self.fields if field.name == name), None)

    @property
    def state_field(self) -> EntityField | None:
        if self.workflow is None:
            return None
        choices = [
            Choice(value=state.name, title=state.title, color=state.color)
            for state in self.workflow.states
        ]
        return EntityField.model_construct(
            name=STATE, title="Trạng thái", type="choice", choices=choices
        )

    def known(self, name: str) -> EntityField | None:
        if name == OWNER:
            return MAKER
        return self.field(name) or (self.state_field if name == STATE else None)

    # Màn hình hiện, lọc và gom nhóm được theo cả các cột do lõi tạo
    def shown(self, name: str) -> EntityField | None:
        if self.workflow is None and name in (STATE_AT, DUE_AT):
            return self.field(name)
        return self.known(name) or MADE_COLUMNS.get(name)


MAKER = EntityField.model_construct(name=OWNER, title="Người tạo", type="person")
MADE_COLUMNS = {
    name: EntityField.model_construct(name=name, title=title, type=kind)
    for name, title, kind in (
        ("id", "Số", "integer"),
        (UNIT, "Đơn vị", "text"),
        ("created_at", "Lúc tạo", "datetime"),
        ("updated_at", "Lúc sửa", "datetime"),
        (STATE_AT, "Lúc tới trạng thái", "datetime"),
        (DUE_AT, "Hạn xử lý", "datetime"),
    )
}
