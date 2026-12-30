# SPDX-License-Identifier: Apache-2.0
import hashlib
import os
import re
from pathlib import Path
from typing import Any

from saigonos_core.manifest import LOGO_SIZE
from saigonos_core.ui import open_file, parts_of

KEY = "logo"
STARTS = {"png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff"}
SVG = re.compile(
    rb"(?>\s|\xef\xbb\xbf|<\?xml[^>]*>|<!DOCTYPE[^>]*>|<!--.*?-->)*+<svg[\s>]", re.DOTALL
)


def type_of(content: bytes) -> str | None:
    for kind, start in STARTS.items():
        if content.startswith(start):
            return kind
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    return "svg" if SVG.match(content) else None


# Tên theo nội dung để mỗi bản của bản nháp trỏ đúng file của mình
def name_of(content: bytes) -> str | None:
    kind = type_of(content)
    return kind and f"logo-{hashlib.sha256(content).hexdigest()[:12]}.{kind}"


def installed_logo(folder: Path, app: str, logo: str | None) -> bytes | None:
    parts = parts_of(logo) if logo else None
    opened = open_file(folder, [app, *parts]) if parts else None
    if opened is None:
        return None
    with os.fdopen(opened[0], "rb") as file:
        content = file.read(LOGO_SIZE + 1)
    return content if len(content) <= LOGO_SIZE else None


def with_logo(manifest: dict[str, Any], content: bytes | None) -> dict[str, Any]:
    name = name_of(content) if content else None
    rest = {key: value for key, value in manifest.items() if key != KEY}
    return rest | {KEY: name} if name else rest
