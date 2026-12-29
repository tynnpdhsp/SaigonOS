# SPDX-License-Identifier: Apache-2.0
import math
from collections.abc import Iterable
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from pydantic_core import InitErrorDetails, PydanticCustomError

from saigonos_core.patterns import SQL_NAME_PATTERN, TEXT_PATTERN, TITLE_LENGTH, RoleName

ENTITIES = 40
FIELDS = 60
CHOICES = 100
ENTITY_LENGTH = 28
FIELD_LENGTH = 26
HINT_LENGTH = 200
TEXT_LENGTH = 200
LONG_TEXT_LENGTH = 5000
LONGEST_TEXT = 100_000
LONGEST_UNIQUE = 500
SEARCH_FIELD = "search_text"
SYSTEM_FIELDS = ("id", "owner", "owner_name", "created_at", "updated_at", SEARCH_FIELD)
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
    "choice": "một trong các lựa chọn",
    "reference": "một dòng của thực thể khác",
}
OPTIONS = {
    "max_length": ("text", "long_text"),
    "min": ("integer", "number"),
    "max": ("integer", "number"),
    "choices": ("choice",),
    "entity": ("reference",),
    "unique": ("text", "integer", "number", "date", "datetime", "choice", "reference"),
    "default": (
        "text",
        "long_text",
        "integer",
        "number",
        "boolean",
        "date",
        "datetime",
        "choice",
    ),
}
NEEDED = {"choice": "choices", "reference": "entity"}
LABELS = ("text", "long_text")
LARGEST_WHOLE = 2**63 - 1

NAME_RULE = (
    "Tên gồm chữ thường không dấu, chữ số và dấu gạch dưới, bắt đầu bằng chữ cái "
    "hoặc dấu gạch dưới. Ví dụ: {example}."
)
TITLE_RULE = (
    "Giá trị không được để trống, không có khoảng trắng ở đầu hoặc cuối "
    "và không chứa ký tự điều khiển."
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
    ("entities", "access", "roles"): (
        "Tên role có dạng <tên ứng dụng>.<vai trò>. Ví dụ: thiet-bi.quan-ly."
    ),
}
ENTITY_LITERALS = {
    ("entities", "fields", "type"): f"Kiểu của trường phải là {', '.join(TYPES)}.",
    ("entities", "fields", "choices", "color"): (
        "Màu của lựa chọn phải là gray, blue, green, gold hoặc red."
    ),
    ("entities", "access", "allow"): "Quyền phải là read, create, update hoặc delete.",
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
    "choice",
    "reference",
]
Right = Literal["read", "create", "update", "delete"]
Color = Literal["gray", "blue", "green", "gold", "red"]
Title = Annotated[str, Field(pattern=TEXT_PATTERN, max_length=TITLE_LENGTH)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
EntityName = Annotated[str, Field(pattern=SQL_NAME_PATTERN, max_length=ENTITY_LENGTH)]
FieldName = Annotated[str, Field(pattern=SQL_NAME_PATTERN, max_length=FIELD_LENGTH)]


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: FieldName = Field(description="Giá trị được lưu. Ví dụ: dang_dung.")
    title: Title = Field(description="Chữ hiện trên màn hình. Ví dụ: Đang dùng.")
    color: Color = Field(
        "gray", description="Màu của nhãn trên màn hình: gray, blue, green, gold hoặc red."
    )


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
    if not isinstance(value, str) or value != value.strip() or not value:
        return "Giá trị mặc định phải là một chuỗi không trống, không có khoảng trắng ở hai đầu."
    if kind == "choice" and value not in {choice.value for choice in field.choices or []}:
        return "Giá trị mặc định phải là một trong các lựa chọn."
    if kind in ("text", "long_text") and len(value) > field.longest:
        return f"Giá trị mặc định dài tối đa {field.longest} ký tự."
    if kind in ("date", "datetime"):
        try:
            if kind == "date":
                date.fromisoformat(value)
            elif datetime.fromisoformat(value).tzinfo is None:
                raise ValueError
        except ValueError:
            example = "2026-12-30" if kind == "date" else "2026-12-30T08:00:00+07:00"
            return f"Giá trị mặc định phải có dạng {example}."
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
    choices: list[Choice] | None = Field(
        None, min_length=1, max_length=CHOICES, description="Các lựa chọn của kiểu choice."
    )
    entity: EntityName | None = Field(
        None, description="Tên thực thể mà kiểu reference trỏ tới. Ví dụ: phong."
    )
    default: StrictBool | int | float | str | None = Field(
        None,
        description=(
            "Giá trị mặc định. Trường bắt buộc thêm vào thực thể đã có phải khai giá trị này, "
            "để các dòng cũ có giá trị."
        ),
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
            if value is not None and value is not False and self.type not in types:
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

    @property
    def rights(self) -> frozenset[str]:
        found = set(self.allow)
        return frozenset(found | {"read"} if found & {"update", "delete"} else found)


class Entity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: EntityName = Field(description="Tên bảng trong schema của ứng dụng. Ví dụ: thiet_bi.")
    title: Title = Field(description="Tên hiện trên màn hình. Ví dụ: Thiết bị.")
    label: FieldName | None = Field(
        None,
        description=(
            "Trường kiểu text hoặc long_text dùng làm tên của mỗi dòng. "
            "Mặc định là trường text đầu tiên, sau đó tới long_text."
        ),
    )
    fields: list[EntityField] = Field(
        min_length=1, max_length=FIELDS, description="Các trường của thực thể."
    )
    access: list[EntityAccess] = Field(
        min_length=1, description="Quyền của các role trên thực thể."
    )

    @property
    def label_field(self) -> str:
        texts = [field.name for kind in LABELS for field in self.fields if field.type == kind]
        return self.label or next(iter(texts), "id")

    def described(self) -> dict[str, Any]:
        fields = [
            field.model_dump(exclude_none=True)
            | ({"max_length": field.longest} if field.type in OPTIONS["max_length"] else {})
            for field in self.fields
        ]
        access = [
            {"roles": rule.roles, "allow": sorted(rule.rights), "own": rule.own}
            for rule in self.access
        ]
        names = {"name": self.name, "title": self.title, "label": self.label_field}
        return names | {"fields": fields, "access": access}


def problem(
    kind: str, text: str, loc: tuple[str | int, ...], value: Any, **context: Any
) -> InitErrorDetails:
    return InitErrorDetails(type=PydanticCustomError(kind, text, context), loc=loc, input=value)


def repeated(names: Iterable[str]) -> list[tuple[int, str]]:
    seen: set[str] = set()
    found = []
    for index, name in enumerate(names):
        if name in seen:
            found.append((index, name))
        seen.add(name)
    return found


def entity_errors(entities: list[Entity], roles: set[str] | None) -> list[InitErrorDetails]:
    names = [entity.name for entity in entities]
    errors = [
        problem(
            "duplicate_entity",
            'Thực thể "{name}" được khai báo hai lần.',
            (index, "name"),
            name,
            name=name,
        )
        for index, name in repeated(names)
    ]
    for index, entity in enumerate(entities):
        fields = [field.name for field in entity.fields]
        labels = [field.name for field in entity.fields if field.type in LABELS]
        errors += [
            problem(
                "duplicate_field",
                'Trường "{name}" được khai báo hai lần.',
                (index, "fields", place, "name"),
                name,
                name=name,
            )
            for place, name in repeated(fields)
        ]
        if entity.label is not None and entity.label not in labels:
            errors.append(
                problem(
                    "entity_label",
                    'Thực thể không có trường "{name}" kiểu text hoặc long_text.',
                    (index, "label"),
                    entity.label,
                    name=entity.label,
                )
            )
        errors += [
            problem(
                "entity_missing",
                'Không có thực thể "{name}" trong entities.',
                (index, "fields", place, "entity"),
                field.entity,
                name=field.entity,
            )
            for place, field in enumerate(entity.fields)
            if field.entity is not None and field.entity not in names
        ]
        errors += [
            problem(
                "entity_itself",
                "Trường trỏ tới chính thực thể của nó phải có tên khác tên thực thể. "
                "Ví dụ: cap_tren.",
                (index, "fields", place, "name"),
                field.name,
            )
            for place, field in enumerate(entity.fields)
            if field.entity == entity.name == field.name
        ]
        errors += [
            problem(
                "entity_role",
                'Role "{role}" chưa được khai báo trong roles của ứng dụng.',
                (index, "access", place, "roles", position),
                role,
                role=role,
            )
            for place, rule in enumerate(entity.access)
            for position, role in enumerate(rule.roles)
            if roles is not None and role not in roles
        ]
    return errors
