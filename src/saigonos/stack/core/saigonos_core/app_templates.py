# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

FOLDER = Path(__file__).with_name("templates")


class Template(BaseModel):
    title: str
    description: str
    manifest: dict[str, Any]
    samples: dict[str, list[dict[str, Any]]]


TEMPLATES = {
    path.stem: Template.model_validate(json.loads(path.read_text(encoding="utf-8")))
    for path in sorted(FOLDER.glob("*.json"))
}
