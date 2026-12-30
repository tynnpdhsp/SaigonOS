# SPDX-License-Identifier: Apache-2.0
import re
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from pydantic_core import PydanticCustomError

from saigonos_core.conditions import Condition, FieldPath
from saigonos_core.expressions import LONGEST as LONGEST_FORMULA
from saigonos_core.patterns import SQL_NAME_PATTERN, TEXT_PATTERN, FieldName, RoleName, Title

AUTOMATIONS = 20
DOINGS = 10
VALUES = 30
RECEIVERS = 10
MOST_DAYS = 365
LAST_DAY = 31
SUBJECT_LENGTH = 200
BODY_LENGTH = 2000
CLOCK_PATTERN = "^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
PLACE = re.compile(r"\{([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?)\}")

Event = Literal["create", "change", "state", "late", "day", "schedule"]
Cycle = Literal["day", "week", "month"]
Kind = Literal["notify", "set", "add", "act"]
Clock = Annotated[str, Field(pattern=CLOCK_PATTERN)]
EVENT_PARTS = {
    "create": (),
    "change": ("fields",),
    "state": ("states",),
    "late": ("states",),
    "day": ("field", "days", "at"),
    "schedule": ("every", "on_day", "at", "once"),
}
DOING_PARTS = {
    "notify": ("to", "title", "body", "email", "group"),
    "set": ("link", "values"),
    "add": ("table", "values"),
    "act": ("action",),
}
NEEDED = {
    "state": "states",
    "late": "states",
    "day": "field",
    "schedule": "every",
    "set": "values",
    "add": "table",
    "act": "action",
    "notify": "title",
}


def fitting(
    item: BaseModel, kind: str, parts: dict[str, tuple[str, ...]], always: set[str]
) -> None:
    given = {name for name in item.model_fields_set if getattr(item, name) not in (None, [], False)}
    extra = sorted(given - always - set(parts[kind]))
    if extra:
        raise PydanticCustomError(
            "automation_part",
            "Loại {kind} không dùng {name}.",
            {"kind": kind, "name": ", ".join(extra)},
        )
    needed = NEEDED.get(kind)
    if needed is not None and needed not in given:
        raise PydanticCustomError(
            "automation_part", "Loại {kind} cần có {name}.", {"kind": kind, "name": needed}
        )


class Moment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: Event = Field(
        description=(
            "Lúc chạy: create là khi thêm dòng, change là khi một trường đổi, state là khi dòng "
            "tới một trạng thái, late là khi quá hạn xử lý, day là trước hoặc sau một ngày ghi ở "
            "dòng, schedule là theo lịch."
        )
    )
    fields: list[FieldName] = Field(
        default_factory=list,
        max_length=20,
        description="Với change: chạy khi một trong các trường này đổi. Bỏ trống là mọi trường.",
    )
    states: list[FieldName] = Field(
        default_factory=list, max_length=20, description="Với state và late: các trạng thái."
    )
    field: FieldName | None = Field(
        None, description="Với day: trường ngày hoặc ngày giờ. Ví dụ: han_tra."
    )
    days: int = Field(
        0,
        ge=-MOST_DAYS,
        le=MOST_DAYS,
        description="Với day: số ngày tính từ ngày đó, số âm là trước. Ví dụ: -1.",
    )
    at: Clock = Field("08:00", description="Với day và schedule: giờ chạy, ví dụ 08:00.")
    every: Cycle | None = Field(
        None,
        description="Với schedule: chạy mỗi ngày (day), mỗi tuần (week) hoặc mỗi tháng (month).",
    )
    on_day: int | None = Field(
        None,
        ge=1,
        le=LAST_DAY,
        description=(
            "Với schedule mỗi tuần: 1 là thứ Hai, 7 là Chủ nhật. Mỗi tháng: ngày trong tháng, "
            "31 là ngày cuối tháng."
        ),
    )
    once: StrictBool = Field(
        False,
        description=(
            "Với schedule: chạy một lần, không theo từng dòng. Mặc định là chạy cho mỗi dòng đạt "
            "điều kiện."
        ),
    )

    @model_validator(mode="after")
    def parts_fit_event(self) -> Self:
        fitting(self, self.event, EVENT_PARTS, {"event"})
        if self.every == "week" and (self.on_day or 0) not in range(1, 8):
            raise PydanticCustomError(
                "automation_part", "Lịch mỗi tuần cần on_day từ 1 đến 7, với 1 là thứ Hai."
            )
        if self.every == "month" and self.on_day is None:
            raise PydanticCustomError(
                "automation_part", "Lịch mỗi tháng cần on_day là ngày trong tháng."
            )
        return self


class Receiver(BaseModel):
    model_config = ConfigDict(extra="forbid")

    own: StrictBool = Field(False, description="Người tạo dòng.")
    roles: list[RoleName] = Field(default_factory=list, description="Người có một trong các role.")
    unit: StrictBool = Field(
        False, description="Chỉ người có role và cùng đơn vị với người tạo dòng."
    )
    person: FieldName | None = Field(None, description="Người ghi ở trường person này.")
    email: FieldName | None = Field(
        None, description="Địa chỉ email ghi ở trường text này, chỉ nhận qua email."
    )

    @model_validator(mode="after")
    def is_one_kind(self) -> Self:
        named = (self.person is not None) + (self.email is not None)
        if self.own + bool(self.roles) + named != 1 or (self.unit and not self.roles):
            raise PydanticCustomError(
                "automation_receiver",
                "Mỗi người nhận dùng đúng một trong own, roles, person và email. Thuộc tính unit "
                "đi kèm roles.",
            )
        return self


class Given(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    field: FieldName = Field(description="Trường nhận giá trị.")
    value: StrictBool | int | float | Annotated[str, Field(max_length=5000)] | None = Field(
        None,
        description=(
            "Giá trị cố định. Với date, today là hôm nay. Với datetime, now là lúc chạy. Với "
            "person, me là người đang thao tác."
        ),
    )
    copied: FieldPath | None = Field(
        None,
        alias="copy",
        description="Lấy giá trị của trường này ở dòng đang chạy. Ví dụ: nguoi_muon.",
    )
    formula: Annotated[str, Field(pattern=TEXT_PATTERN, max_length=LONGEST_FORMULA)] | None = Field(
        None, description="Công thức tính từ dòng đang chạy. Ví dụ: so_luong * 2."
    )
    row: StrictBool = Field(False, description="Liên kết về chính dòng đang chạy.")
    clear: StrictBool = Field(False, description="Để trống trường này.")

    @model_validator(mode="after")
    def has_one_source(self) -> Self:
        given = [self.value is not None, self.copied is not None, self.formula is not None]
        if sum([*given, self.row, self.clear]) != 1:
            raise PydanticCustomError(
                "automation_value",
                "Mỗi trường nhận giá trị từ đúng một trong value, copy, formula, row và clear.",
            )
        return self


class Doing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Kind = Field(
        description=(
            "Việc cần làm: notify là gửi thông báo, set là đổi giá trị trường, add là thêm dòng "
            "vào một bảng, act là thực hiện một hành động của quy trình."
        )
    )
    to: list[Receiver] = Field(
        default_factory=list, max_length=RECEIVERS, description="Với notify: những người nhận."
    )
    title: Annotated[str, Field(pattern=TEXT_PATTERN, max_length=SUBJECT_LENGTH)] | None = Field(
        None,
        description=(
            "Với notify: tiêu đề. Tên trường trong ngoặc nhọn được thay bằng giá trị của dòng. "
            "Ví dụ: Thiết bị {ten} đang hỏng."
        ),
    )
    body: Annotated[str, Field(max_length=BODY_LENGTH)] | None = Field(
        None, description="Với notify: nội dung, viết như title."
    )
    email: StrictBool = Field(False, description="Với notify: gửi cả qua email của người nhận.")
    group: StrictBool = Field(
        False, description="Với notify: gửi cả vào nhóm Telegram đã cấu hình cho hệ thống."
    )
    link: FieldName | None = Field(
        None, description="Với set: đổi dòng đang liên kết ở trường reference này."
    )
    table: Annotated[str, Field(pattern=SQL_NAME_PATTERN, max_length=28)] | None = Field(
        None, description="Với add: tên thực thể nhận dòng mới."
    )
    values: list[Given] = Field(
        default_factory=list, max_length=VALUES, description="Với set và add: giá trị các trường."
    )
    action: FieldName | None = Field(None, description="Với act: tên hành động của quy trình.")

    @model_validator(mode="after")
    def parts_fit_kind(self) -> Self:
        fitting(self, self.kind, DOING_PARTS, {"kind"})
        if self.kind == "notify" and not self.to and not self.group:
            raise PydanticCustomError("automation_part", "Hãy chọn người nhận thông báo.")
        return self


class Automation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: FieldName = Field(description="Tên của việc tự động. Ví dụ: bao_quan_ly.")
    title: Title = Field(description="Tên hiện trên console. Ví dụ: Báo quản lý khi thiết bị hỏng.")
    on: Moment = Field(description="Lúc chạy.")
    when: Annotated[list[Condition], Field(max_length=10)] = Field(
        default_factory=list, description="Chỉ chạy với dòng đạt mọi điều kiện này."
    )
    do: list[Doing] = Field(min_length=1, max_length=DOINGS, description="Các việc cần làm.")

    @property
    def timed(self) -> bool:
        return self.on.event in ("day", "schedule")
