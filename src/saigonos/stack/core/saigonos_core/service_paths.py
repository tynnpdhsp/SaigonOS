# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from saigonos_core.manifest import ExternalService

SEGMENT = re.compile(r"[A-Za-z0-9._~-]+")


def valid_path(path: str) -> bool:
    segments = path[1:].split("/")
    if segments[-1] == "":
        segments.pop()
    return path.startswith("/") and all(
        SEGMENT.fullmatch(segment) and segment not in {".", ".."} for segment in segments
    )


def glob_matches(pattern: str, path: str) -> bool:
    parts = re.split(r"(\*\*|\*)", pattern)
    wildcards = {"**": ".*", "*": "[^/]*"}
    expression = "".join(wildcards.get(part, re.escape(part)) for part in parts)
    return re.fullmatch(expression, path) is not None


def declared_call(service: ExternalService, method: str, path: str) -> bool:
    return valid_path(path) and any(
        call.method == method and glob_matches(call.path, path) for call in service.calls
    )
