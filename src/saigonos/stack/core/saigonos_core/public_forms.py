# SPDX-License-Identifier: Apache-2.0
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from saigonos_core.patterns import NAME_RULE, TITLE_RULE, FieldName, Title

FIELDS = 40
SENDS = 10
MOST_SENDS = 1000
MOST_FILES = 5
FILE_SIZE = 10
PASSAGE_LENGTH = 1000

Passage = Annotated[str, Field(max_length=PASSAGE_LENGTH)]

PUBLIC_RULES = {
    ("public", "title"): TITLE_RULE,
    ("public", "fields"): NAME_RULE.format(example="noi_dung"),
    ("public", "results"): NAME_RULE.format(example="ket_qua"),
}


class PublicForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title = Field(description="Tên hiện ở đầu trang. Ví dụ: Gửi phản ánh.")
    intro: Passage | None = Field(None, description="Đoạn hướng dẫn hiện dưới tên biểu mẫu.")
    fields: list[FieldName] = Field(
        min_length=1,
        max_length=FIELDS,
        description=(
            "Các trường mà người gửi điền, theo thứ tự trên biểu mẫu. Trường reference, person, "
            "trường do hệ thống tính và trường có editors không dùng được."
        ),
    )
    thanks: Passage | None = Field(None, description="Câu hiện ra khi đã gửi xong.")
    results: list[FieldName] = Field(
        default_factory=list,
        max_length=FIELDS,
        description=(
            "Các trường mà người gửi xem được khi tra cứu bằng mã nhận sau khi gửi. Ngoài các "
            "trường của thực thể còn có state, state_at, due_at, created_at và updated_at. Bỏ "
            "trống thì biểu mẫu không có mã tra cứu."
        ),
    )
    limit: int = Field(
        SENDS,
        strict=True,
        ge=1,
        le=MOST_SENDS,
        description=(
            "Số lần gửi tối đa trong 10 phút từ một địa chỉ mạng. Mỗi ngày tối đa gấp 10 lần số "
            "này."
        ),
    )
