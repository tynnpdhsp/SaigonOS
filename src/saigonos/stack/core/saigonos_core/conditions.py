# SPDX-License-Identifier: Apache-2.0
from collections.abc import Callable
from datetime import date, datetime, time
from typing import Annotated, Any, Literal, NamedTuple, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from pydantic_core import PydanticCustomError

from saigonos_core.expressions import (
    BOOLEAN,
    DATE,
    DATETIME,
    NUMBER,
    PEOPLE,
    PERSON,
    TEXT,
    TIME,
    ZONE,
    quote,
)
from saigonos_core.patterns import SQL_NAME_PATTERN

VALUE_LENGTH = 500
TODAY = "today"
NOW = "now"
ME = "me"
LIST = "list"
LINK = "link"
LINKS = "links"
FILE = "file"
MOVING = ((DATE, TODAY), (DATETIME, NOW), (PERSON, ME), (PEOPLE, ME))
PERIODS = (
    TODAY,
    *(f"{side}_{part}" for part in ("week", "month") for side in ("this", "last", "next")),
    *(f"{side}_{part}" for part in ("quarter", "year") for side in ("this", "last")),
)
OPERATORS = ("=", "!=", "<", "<=", ">", ">=", "filled", "empty")
ORDERED = (NUMBER, DATE, DATETIME, TIME)
UNARY = ("filled", "empty")
SQL_TYPES = {DATE: "date", DATETIME: "timestamptz", TIME: "time"}

Operator = Literal["=", "!=", "<", "<=", ">", ">=", "filled", "empty"]
FieldPath = Annotated[
    str, Field(pattern=f"{SQL_NAME_PATTERN[:-1]}(?:\\.[a-z_][a-z0-9_]*)?$", max_length=60)
]


Text = Annotated[str, Field(max_length=VALUE_LENGTH)]


class Subject(NamedTuple):
    kind: str
    title: str
    choices: tuple[str, ...] = ()
    entity: str | None = None


Subjects = Callable[[str], Subject | None]


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: FieldPath = Field(
        description=(
            "Tên trường cần xét. Trường của dòng đang liên kết viết theo dạng "
            "<trường liên kết>.<trường>. Ví dụ: phong.suc_chua."
        )
    )
    op: Operator = Field(
        "=",
        description="Phép so sánh: =, !=, <, <=, >, >=, filled là có giá trị, empty là để trống.",
    )
    value: StrictBool | int | float | Text | list[Text] | None = Field(
        None,
        description=(
            "Giá trị để so sánh. Với ngày, today là ngày hiện tại. Với ngày giờ, now là "
            "thời điểm hiện tại. Với người, me là người đang thao tác. Với trường có các lựa chọn "
            "và phép = hoặc !=, một mảng nghĩa là một trong các giá trị."
        ),
    )
    other: FieldPath | None = Field(
        None, description="Tên trường khác để so sánh, dùng thay cho value."
    )

    @model_validator(mode="after")
    def has_one_side(self) -> Self:
        given = (self.value is not None) + (self.other is not None)
        if given != (0 if self.op in UNARY else 1):
            raise PydanticCustomError(
                "condition_sides",
                "Điều kiện filled, empty không cần giá trị. Các phép so sánh khác cần value "
                "hoặc other.",
            )
        return self


def value_problem(condition: Condition, subject: Subject, periods: bool) -> str | None:
    value, kind = condition.value, subject.kind
    if isinstance(value, list):
        good = subject.choices and value and set(value) <= set(subject.choices)
        return None if good and len(set(value)) == len(value) else "các lựa chọn của trường"
    if periods and kind in (DATE, DATETIME) and (condition.op == "=" and value in PERIODS):
        return None
    if kind == NUMBER:
        good = isinstance(value, int | float) and not isinstance(value, bool)
        return None if good else "một số"
    if kind == BOOLEAN:
        return None if isinstance(value, bool) else "true hoặc false"
    if kind in (PERSON, PEOPLE):
        return None if value == ME else "người đang thao tác"
    if not isinstance(value, str):
        return "một chuỗi"
    if subject.choices:
        return None if value in subject.choices else "một trong các lựa chọn của trường"
    try:
        if kind == DATE and value != TODAY:
            date.fromisoformat(value)
        if kind == TIME:
            time.fromisoformat(value)
        if kind == DATETIME and value != NOW and datetime.fromisoformat(value).tzinfo is None:
            return "ngày giờ có múi giờ"
    except ValueError:
        return {DATE: "một ngày, ví dụ 2026-12-30", TIME: "giờ, ví dụ 08:30"}.get(
            kind, "ngày giờ có múi giờ"
        )
    return None


def condition_problem(
    condition: Condition, subjects: Subjects, periods: bool = False
) -> str | None:
    subject = subjects(condition.field)
    if subject is None:
        return f"Không có trường {condition.field} để xét điều kiện."
    if condition.op in UNARY:
        return None
    if condition.op not in ("=", "!=") and subject.kind not in ORDERED:
        return f"Trường {subject.title} chỉ xét được bằng hoặc khác, có giá trị hoặc để trống."
    if condition.other is None:
        if subject.kind in (LINK, LINKS, FILE):
            return f"Trường {subject.title} chỉ xét được có giá trị hoặc để trống."
        wanted = value_problem(condition, subject, periods)
        return wanted and f"Giá trị so sánh với trường {subject.title} phải là {wanted}."
    other = subjects(condition.other)
    if other is None:
        return f"Không có trường {condition.other} để xét điều kiện."
    alike = (other.kind, other.entity) == (subject.kind, subject.entity)
    if subject.kind == PEOPLE:
        alike = other.kind == PERSON
    if subject.kind == LINKS:
        alike = (other.kind, other.entity) == (LINK, subject.entity)
    if not alike or subject.kind in (LIST, FILE):
        return f"Không so sánh được trường {subject.title} với trường {other.title}."
    return None


def literal(condition: Condition, kind: str) -> str:
    value = condition.value
    if kind == DATE and value == TODAY:
        return f"(now() AT TIME ZONE {ZONE})::date"
    if kind == DATETIME and value == NOW:
        return "now()"
    if kind in (PERSON, PEOPLE):
        return "(SELECT core.uid())"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    text = quote(str(value))
    return f"{text}::{SQL_TYPES[kind]}" if kind in SQL_TYPES else text


def any_sql(first: str, condition: Condition, kind: str, unknown: bool) -> str:
    values = f"ARRAY[{', '.join(quote(value) for value in condition.value or [])}]"
    if kind == LIST:
        found = f"coalesce({first} && {values}, false)"
        return found if condition.op == "=" else f"NOT {found}"
    if condition.op == "=":
        return f"coalesce({first} = ANY ({values}), {'true' if unknown else 'false'})"
    return f"coalesce({first} <> ALL ({values}), true)"


def condition_sql(
    condition: Condition, subjects: Subjects, column: Callable[[str], str], unknown: bool
) -> str:
    subject = subjects(condition.field)
    kind = subject.kind if subject else TEXT
    first = column(condition.field)
    if condition.op in UNARY:
        return f"{first} IS {'NOT ' if condition.op == 'filled' else ''}NULL"
    if isinstance(condition.value, list):
        return any_sql(first, condition, kind, unknown)
    second = column(condition.other) if condition.other else literal(condition, kind)
    if kind in (LIST, PEOPLE, LINKS):
        found = f"coalesce({second} = ANY ({first}), false)"
        return found if condition.op == "=" else f"NOT {found}"
    if not unknown and condition.op == "!=":
        return f"{first} IS DISTINCT FROM {second}"
    sign = "<>" if condition.op == "!=" else condition.op
    return f"coalesce({first} {sign} {second}, {'true' if unknown else 'false'})"


def all_sql(
    conditions: list[Condition],
    subjects: Subjects,
    column: Callable[[str], str],
    unknown: bool = False,
) -> str:
    parts = [condition_sql(item, subjects, column, unknown) for item in conditions]
    return " AND ".join(parts) or "true"


def names_in(conditions: list[Condition]) -> list[str]:
    return [
        name
        for condition in conditions
        for name in (condition.field, condition.other)
        if name is not None
    ]


def described(conditions: list[Condition]) -> list[dict[str, Any]]:
    return [condition.model_dump(exclude_none=True) for condition in conditions]
