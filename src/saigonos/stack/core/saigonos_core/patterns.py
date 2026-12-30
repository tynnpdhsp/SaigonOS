# SPDX-License-Identifier: Apache-2.0
from typing import Annotated, Literal

from pydantic import Field

WORD = "[a-z][a-z0-9]*(?:-[a-z0-9]+)*"
NAME_PATTERN = f"^{WORD}$"
ROLE_PATTERN = rf"^{WORD}\.{WORD}$"
ROLE_LENGTH = 64
TITLE_LENGTH = 100
CONTROL = r"\x00-\x1f\x7f-\x9f"
TEXT_PATTERN = rf"^[^\s{CONTROL}](?:[^{CONTROL}]*[^\s{CONTROL}])?$"
SQL_NAME_PATTERN = "^[a-z_][a-z0-9_]*$"
FIELD_LENGTH = 26

RoleName = Annotated[str, Field(pattern=ROLE_PATTERN, max_length=ROLE_LENGTH)]
FieldName = Annotated[str, Field(pattern=SQL_NAME_PATTERN, max_length=FIELD_LENGTH)]
Title = Annotated[str, Field(pattern=TEXT_PATTERN, max_length=TITLE_LENGTH)]
Color = Literal["gray", "blue", "green", "gold", "red"]
