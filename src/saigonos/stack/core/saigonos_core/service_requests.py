# SPDX-License-Identifier: Apache-2.0
import json
import re
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

from saigonos_core.automations import PLACE, Doing
from saigonos_core.entities import Entity, EntityField

SAFE_IN_QUERY = "-_.~"
VIETNAMESE_DAY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
YES = frozenset({"true", "1", "có", "yes"})
NO = frozenset({"false", "0", "không", "no"})
NOT_JSON = "Service không trả về JSON nên không lấy được kết quả"
NO_VALUE = "Nội dung trả về không có {path}"
WRONG_VALUE = "Giá trị {value} ở {path} không đưa vào trường {title} được"
SHOWN = 80


class RequestError(Exception):
    pass


def text_of(name: str, given: dict[str, Any]) -> str:
    return (given.get(name) or {}).get("text") or ""


def filled(text: str, given: dict[str, Any], change: Callable[[str], str] = str) -> str:
    return PLACE.sub(lambda found: change(text_of(found[1], given)), text)


def part_of_path(text: str) -> str:
    return quote(text.strip(), safe="")


def target_path(doing: Doing, given: dict[str, Any]) -> tuple[str, str]:
    path, _, query = (doing.path or "").partition("?")
    for name in PLACE.findall(path):
        if not text_of(name, given).strip():
            raise RequestError(f"Trường {name} đang trống nên không gọi được service")
    return (
        filled(path, given, part_of_path),
        filled(query, given, lambda text: quote(text, safe=SAFE_IN_QUERY)),
    )


# Chuỗi chỉ có tên một trường nhận giá trị gốc, ví dụ số 12 thay vì chữ "12 cái"
def body_of(value: Any, given: dict[str, Any]) -> Any:
    if isinstance(value, dict):
        return {name: body_of(item, given) for name, item in value.items()}
    if isinstance(value, list):
        return [body_of(item, given) for item in value]
    if not isinstance(value, str):
        return value
    alone = PLACE.fullmatch(value)
    if alone is not None:
        return (given.get(alone[1]) or {}).get("value")
    return filled(value, given)


def payload_of(doing: Doing, given: dict[str, Any]) -> bytes:
    if doing.body_json is None:
        return b""
    return json.dumps(body_of(doing.body_json, given), ensure_ascii=False).encode()


def found_at(content: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(content, dict) and part in content:
            content = content[part]
        elif isinstance(content, list) and part.isdigit() and int(part) < len(content):
            content = content[int(part)]
        else:
            raise RequestError(NO_VALUE.format(path=path))
    return content


def words_of(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return json.dumps(value, ensure_ascii=False)


def number_in(value: Any, field: EntityField) -> str:
    number = Decimal(words_of(value))
    if not number.is_finite():
        raise ValueError
    if field.type == "integer" and number != number.to_integral_value():
        raise ValueError
    return format(number, "f")


def boolean_in(value: Any) -> str:
    word = words_of(value).lower()
    if word not in YES | NO:
        raise ValueError
    return "true" if word in YES else "false"


def date_in(value: Any) -> str:
    words = words_of(value)
    local = VIETNAMESE_DAY.fullmatch(words)
    if local is not None:
        return date(int(local[3]), int(local[2]), int(local[1])).isoformat()
    return date.fromisoformat(words[:10]).isoformat()


def moment_in(value: Any) -> str:
    moment = datetime.fromisoformat(words_of(value))
    return (moment if moment.tzinfo else moment.astimezone()).isoformat()


def choice_in(value: Any, field: EntityField) -> str:
    word = words_of(value).casefold().rstrip(".")
    for choice in field.choices or []:
        if word in (choice.value.casefold(), choice.title.casefold()):
            return choice.value
    raise ValueError


def converted(value: Any, field: EntityField) -> str | None:
    if value is None or words_of(value) == "":
        return None
    if field.type in ("integer", "number"):
        return number_in(value, field)
    if field.type == "boolean":
        return boolean_in(value)
    if field.type == "date":
        return date_in(value)
    if field.type == "datetime":
        return moment_in(value)
    if field.type == "choice":
        return choice_in(value, field)
    words = words_of(value)
    words = words if field.type == "long_text" else " ".join(words.split())
    return words[: field.longest]


def answer_of(doing: Doing, entity: Entity, content: bytes) -> dict[str, str | None]:
    if not doing.results:
        return {}
    try:
        data = json.loads(content)
    except ValueError:
        raise RequestError(NOT_JSON) from None
    answer = {}
    for result in doing.results:
        field = entity.field(result.field)
        if field is None:
            continue
        value = found_at(data, result.path)
        try:
            answer[field.name] = converted(value, field)
        except (ValueError, InvalidOperation):
            shown = words_of(value)[:SHOWN]
            text = WRONG_VALUE.format(value=f'"{shown}"', path=result.path, title=field.title)
            raise RequestError(text) from None
    return answer
