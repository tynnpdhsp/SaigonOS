# SPDX-License-Identifier: Apache-2.0
import re
import unicodedata
from collections.abc import Collection
from typing import Any

from saigonos_core.manifest import NAME_LENGTH, RESERVED_NAMES, RESERVED_PREFIX, key_prefix

FALLBACK = "ung-dung"


def slug(text: str) -> str:
    letters = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    plain = "".join(letter for letter in letters if not unicodedata.combining(letter))
    return re.sub("[^a-z0-9]+", "-", plain).strip("-")


def shortened(name: str, length: int) -> str:
    if len(name) <= length:
        return name
    whole, _, _ = name[: length + 1].rpartition("-")
    return (whole or name[:length]).strip("-")


def app_name(title: str, taken: Collection[str]) -> str:
    name = slug(title)
    if not name[:1].isalpha() or name.startswith(RESERVED_PREFIX):
        name = f"{FALLBACK}-{name}".strip("-")
    base = shortened(name, NAME_LENGTH)
    used = RESERVED_NAMES.union(taken)
    number, found = 1, base
    while found in used:
        number += 1
        found = f"{shortened(base, NAME_LENGTH - len(str(number)) - 1)}-{number}"
    return found


def renamed(manifest: dict[str, Any], name: str) -> dict[str, Any]:
    old = manifest["name"]
    names = [role["name"] for role in manifest.get("roles", [])]
    roles = {role: f"{name}.{role.partition('.')[2]}" for role in names}

    def changed(value: Any) -> Any:
        if isinstance(value, str):
            return roles.get(value, value)
        if isinstance(value, list):
            return [changed(item) for item in value]
        if isinstance(value, dict):
            return {key: changed(item) for key, item in value.items()}
        return value

    fresh = changed(manifest) | {"name": name}
    for service in fresh.get("services", []):
        if service.get("key", "").startswith(key_prefix(old)):
            service["key"] = key_prefix(name) + service["key"].removeprefix(key_prefix(old))
    return fresh
