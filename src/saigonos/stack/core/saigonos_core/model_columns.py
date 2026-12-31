# SPDX-License-Identifier: Apache-2.0
import unicodedata
from decimal import Decimal

from saigonos_core.conditions import ME, NOW, TODAY
from saigonos_core.entities import (
    FORMATS,
    MOST_FILES,
    MOST_LINKS,
    MOST_PEOPLE,
    SEARCH_FIELD,
    Entity,
    EntityField,
)
from saigonos_core.expressions import BOOLEAN, DATE, DATETIME, NAMED, NUMBER, TEXT, TIME, quote
from saigonos_core.modeling import Model

COLUMN_TYPES = {
    "text": "text",
    "long_text": "text",
    "integer": "bigint",
    "number": "numeric",
    "boolean": "boolean",
    "date": "date",
    "datetime": "timestamptz",
    "time": "time",
    "choice": "text",
    "multi_choice": "text[]",
    "reference": "bigint",
    "person": "text",
    "file": "jsonb",
    "code": "text",
}
RESULT_TYPES = {
    NUMBER: "numeric",
    TEXT: "text",
    DATE: "date",
    DATETIME: "timestamptz",
    TIME: "time",
    BOOLEAN: "boolean",
}
CLOCK = "core.system_timezone()"
VIETNAMESE = 'COLLATE "vi-x-icu"'
BYTES = 'COLLATE "C"'
SEARCHED = ("text", "code")
ACCENTED = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
PLAIN = "".join(unicodedata.normalize("NFD", letter)[0] for letter in ACCENTED).replace("đ", "d")


def quoted(name: str) -> str:
    return f'"{name}"'


def decimal(value: int | float) -> str:
    return format(Decimal(str(value)).normalize(), "f")


def column_type(model: Model, entity: Entity, field: EntityField) -> str:
    if field.rollup is not None and field.rollup.take == "count":
        return "bigint"
    if field.type in ("formula", "rollup"):
        return RESULT_TYPES[model.kind(entity, field)]
    kind = COLUMN_TYPES[field.type]
    return f"{kind}[]" if field.many and field.type in ("person", "reference") else kind


def literal(field: EntityField) -> str | None:
    value = field.default
    if field.rollup is not None:
        return "0" if field.rollup.take in ("count", "sum") else None
    if value is None:
        return None
    if (field.type, value) == ("date", TODAY):
        return f"(now() AT TIME ZONE {CLOCK})::date"
    if (field.type, value) == ("datetime", NOW):
        return "now()"
    if (field.type, value) == ("person", ME):
        mine = "CASE WHEN core.uid() IS NOT NULL THEN ARRAY[core.uid()] END"
        return mine if field.many else "core.uid()"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(int(value)) if field.type == "integer" else decimal(value)
    return f"{quote(str(value))}::{COLUMN_TYPES[field.type]}"


def rule_of(entity: Entity, field: EntityField, kind: str) -> str:
    return quoted(f"{entity.name}_{field.name}_{kind}")


def values_in(field: EntityField) -> str:
    return ", ".join(quote(choice.value) for choice in field.choices or [])


def rules_of(field: EntityField) -> dict[str, str]:
    column = quoted(field.name)
    rules = {}
    if field.type == "text":
        rules["text"] = (
            f"{column} = btrim({column}) AND {column} <> '' AND length({column}) <= {field.longest}"
        )
    elif field.type == "long_text":
        rules["text"] = f"btrim({column}) <> '' AND length({column}) <= {field.longest}"
    elif field.type == "choice":
        rules["choice"] = f"{column} IN ({values_in(field)})"
    elif field.type == "multi_choice":
        rules["choice"] = f"{column} <@ ARRAY[{values_in(field)}] AND cardinality({column}) > 0"
    elif field.type == "file":
        rules["files"] = f"jsonb_array_length({column}) <= {MOST_FILES if field.many else 1}"
    elif field.type == "person" and field.many:
        rules["people"] = f"cardinality({column}) <= {MOST_PEOPLE}"
    elif field.type == "reference" and field.many:
        rules["links"] = f"cardinality({column}) <= {MOST_LINKS}"
    if field.format is not None:
        rules["format"] = f"{column} ~ {quote(FORMATS[field.format])}"
    bounds = [
        f"{column} {sign} {decimal(bound)}"
        for sign, bound in ((">=", field.min), ("<=", field.max))
        if bound is not None
    ]
    if bounds:
        rules["range"] = " AND ".join(bounds)
    if field.type == "number" and field.decimals is not None:
        rules["scale"] = f"{column} = round({column}, {field.decimals})"
    return rules


def unique_index(entity: Entity, field: EntityField) -> str:
    column = quoted(field.name)
    if COLUMN_TYPES[field.type] == "text":
        column += f" {BYTES}"
    name = rule_of(entity, field, "unique")
    return f"CREATE UNIQUE INDEX {name} ON {quoted(entity.name)} ({column})"


def column_of(model: Model, entity: Entity, field: EntityField) -> str:
    parts = [quoted(field.name), column_type(model, entity, field)]
    if field.type in SEARCHED or (field.type == "formula" and parts[1] == "text"):
        parts.append(VIETNAMESE)
    if field.needed:
        parts.append("NOT NULL")
    default = literal(field)
    if default:
        parts.append(f"DEFAULT {default}")
    return " ".join(parts)


def name_column(field: EntityField) -> str:
    return quoted(f"{field.name}{NAMED}")


def columns_of(model: Model, entity: Entity, field: EntityField) -> list[str]:
    own = column_of(model, entity, field)
    return [own, f"{name_column(field)} text {VIETNAMESE}"] if field.type == "person" else [own]


def search_column(entity: Entity) -> str:
    texts = [
        name_column(field) if field.type == "person" else quoted(field.name)
        for field in entity.fields
        if field.type in (*SEARCHED, "person") and not field.viewers
    ]
    folded = "''::text"
    if texts:
        joined = " || ' ' || ".join(f"coalesce({name}, '')" for name in texts)
        folded = f"translate(lower(normalize({joined}, NFC)), {quote(ACCENTED)}, {quote(PLAIN)})"
    return f"{SEARCH_FIELD} text GENERATED ALWAYS AS ({folded}) VIRTUAL"
