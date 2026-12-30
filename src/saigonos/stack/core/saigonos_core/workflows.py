# SPDX-License-Identifier: Apache-2.0
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator
from pydantic_core import PydanticCustomError

from saigonos_core.conditions import Condition
from saigonos_core.patterns import Color, FieldName, RoleName, Title

STATES = 20
ACTIONS = 40
LONGEST_DEADLINE = 1000
MOST_VOTES = 20
ACTION_FIELDS = 10
STATE = "state"
STATE_AT = "state_at"
DUE_AT = "due_at"
WAITING_FOR = "waiting_for"
FLOW_COLUMNS = (STATE, STATE_AT, DUE_AT)
FLOW_NAMES = (*FLOW_COLUMNS, WAITING_FOR)
ALL = "all"
SYSTEM = "system"

DeadlineUnit = Literal["hours", "days", "workdays"]
Style = Literal["primary", "secondary", "danger"]
Note = Literal["none", "optional", "required"]


class Deadline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    after: int | None = Field(
        None,
        ge=1,
        le=LONGEST_DEADLINE,
        description="Số giờ, ngày hoặc ngày làm việc kể từ lúc dòng tới trạng thái này.",
    )
    unit: DeadlineUnit = Field(
        "workdays",
        description=(
            "Đơn vị của after: hours là giờ, days là ngày, workdays là ngày làm việc. Ngày nghỉ do "
            "quản trị viên nhập ở trang Hệ thống của console."
        ),
    )
    field: FieldName | None = Field(
        None,
        description=(
            "Trường kiểu date hoặc datetime chứa hạn xử lý, dùng thay cho after. "
            "Hạn theo ngày tính tới hết ngày đó."
        ),
    )
    remind: int | None = Field(
        None, ge=1, le=LONGEST_DEADLINE, description="Nhắc người xử lý trước hạn bao nhiêu giờ."
    )
    then: FieldName | None = Field(
        None, description="Hành động mà hệ thống tự thực hiện khi quá hạn. Ví dụ: tu_dong_y."
    )

    @model_validator(mode="after")
    def has_one_source(self) -> Self:
        if (self.after is None) == (self.field is None):
            raise PydanticCustomError(
                "workflow_deadline", "Hạn xử lý cần đúng một trong after và field."
            )
        return self


class State(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: FieldName = Field(description="Giá trị được lưu. Ví dụ: cho_duyet.")
    title: Title = Field(description="Tên hiện trên màn hình. Ví dụ: Chờ duyệt.")
    color: Color = Field(
        "gray", description="Màu của nhãn trên màn hình: gray, blue, green, gold hoặc red."
    )
    editable: StrictBool = Field(
        False,
        description=(
            "Người có quyền sửa, xóa vẫn sửa, xóa được dòng ở trạng thái này. Mặc định là không."
        ),
    )
    handover: StrictBool = Field(
        False, description="Người đang phải xử lý được chuyển dòng cho người khác xử lý thay."
    )
    deadline: Deadline | None = Field(None, description="Hạn xử lý ở trạng thái này.")
    replaces: list[FieldName] = Field(
        default_factory=list,
        max_length=STATES,
        description=(
            "Các trạng thái cũ đã bỏ. Khi cài đặt, các dòng đang ở trạng thái cũ được chuyển sang "
            "trạng thái này."
        ),
    )


class Doer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    own: StrictBool = Field(False, description="Người tạo dòng.")
    roles: list[RoleName] = Field(default_factory=list, description="Người có một trong các role.")
    unit: StrictBool = Field(
        False, description="Chỉ người có role và cùng đơn vị với người tạo dòng."
    )
    person: FieldName | None = Field(
        None, description="Người ghi ở trường person này của dòng. Ví dụ: nguoi_duyet."
    )

    @model_validator(mode="after")
    def is_one_kind(self) -> Self:
        kinds = self.own + bool(self.roles) + (self.person is not None)
        if kinds != 1 or (self.unit and not self.roles):
            raise PydanticCustomError(
                "workflow_doer",
                "Mỗi mục trong by dùng đúng một trong own, roles và person. Thuộc tính unit đi "
                "kèm roles.",
            )
        return self


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    name: FieldName = Field(description="Tên của hành động. Ví dụ: gui.")
    title: Title = Field(description="Chữ trên nút. Ví dụ: Gửi duyệt.")
    start: list[FieldName] = Field(
        alias="from", min_length=1, max_length=STATES, description="Các trạng thái có nút này."
    )
    to: FieldName = Field(description="Trạng thái của dòng sau khi bấm.")
    by: list[Doer] = Field(
        default_factory=list,
        max_length=10,
        description=(
            "Những người được bấm. Bỏ trống thì chỉ hệ thống thực hiện, dùng cho hành động khi quá "
            "hạn. Người có quyền bấm cũng xem được dòng."
        ),
    )
    owner_too: StrictBool = Field(
        False,
        description=(
            "Người tạo dòng cũng bấm được khi đạt mục roles hoặc person của by. Mặc định là không, "
            "để không ai tự duyệt dòng của mình."
        ),
    )
    when: Annotated[list[Condition], Field(max_length=10)] = Field(
        default_factory=list, description="Nút chỉ dùng được khi dòng đạt mọi điều kiện này."
    )
    fields: list[FieldName] = Field(
        default_factory=list,
        max_length=ACTION_FIELDS,
        description="Các trường phải điền khi bấm. Ví dụ: ly_do_tu_choi.",
    )
    optional: list[FieldName] = Field(
        default_factory=list,
        max_length=ACTION_FIELDS,
        description=(
            "Các trường được hỏi thêm khi bấm, để trống cũng được. Ví dụ: nguoi_phoi_hop."
        ),
    )
    note: Note = Field(
        "optional",
        description=(
            "Ý kiến của người bấm, lưu trong quá trình xử lý: none là không hỏi, optional là "
            "không bắt buộc, required là bắt buộc."
        ),
    )
    votes: Literal["all"] | Annotated[StrictInt, Field(ge=2, le=MOST_VOTES)] | None = Field(
        None,
        description=(
            "Số người phải cùng bấm thì dòng mới chuyển trạng thái. Giá trị all là mọi người "
            "trong by. Mặc định là một người."
        ),
    )
    side: StrictBool = Field(
        False,
        description=(
            "Hành động phụ như Thu hồi hoặc Hủy. Dòng không được tính là đang chờ người có nút này."
        ),
    )
    style: Style | None = Field(
        None,
        description=(
            "Kiểu nút: primary, secondary hoặc danger. Mặc định là primary, hành động phụ là "
            "secondary."
        ),
    )

    @property
    def asked(self) -> list[str]:
        return [*self.fields, *self.optional]

    @property
    def shown_style(self) -> str:
        return self.style or ("secondary" if self.side else "primary")


class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    states: list[State] = Field(
        min_length=2,
        max_length=STATES,
        description="Các trạng thái. Dòng mới ở trạng thái đầu tiên của danh sách.",
    )
    actions: list[Action] = Field(
        min_length=1, max_length=ACTIONS, description="Các hành động chuyển trạng thái."
    )
    existing: FieldName | None = Field(
        None,
        description=(
            "Trạng thái của các dòng đã có trước khi bảng có quy trình. Mặc định là trạng thái "
            "đầu tiên."
        ),
    )

    @property
    def first(self) -> State:
        return self.states[0]

    def state(self, name: str) -> State | None:
        return next((state for state in self.states if state.name == name), None)

    def action(self, name: str) -> Action | None:
        return next((action for action in self.actions if action.name == name), None)

    # Trạng thái chỉ còn hành động phụ, ví dụ Mở lại, cũng là điểm kết thúc
    def ends(self, state: State) -> bool:
        return all(
            item.side or state.name not in item.start or item.to == state.name
            for item in self.actions
        )
