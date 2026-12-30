# SPDX-License-Identifier: Apache-2.0
import json
from collections.abc import Collection
from pathlib import Path
from typing import Any, NamedTuple

from saigonos_core.entities import Entity, EntityField
from saigonos_core.model_columns import literal

MOST_ROWS = 5000
LARGEST = 20 * 1024 * 1024
NOT_GIVEN = ("reference", "person", "file")
NO_TABLE = "Không có bảng {name} trong entities để nhận dữ liệu."
PART_TABLE = "Bảng con không nhận dữ liệu có sẵn."
NOT_ROWS = "File phải là một mảng JSON gồm các dòng, mỗi dòng là một đối tượng."
TOO_MANY = "Mỗi bảng nhận tối đa 5.000 dòng có sẵn."
TOO_LARGE = "File dữ liệu có tối đa 20 MB."
NOT_FIELD = "Dòng {number} có trường {field} không nhận dữ liệu có sẵn."
MISSING = "Dòng {number} chưa có giá trị của trường {title}."
REPEATED = "Trường {title} không được trùng nhưng dòng {number} và dòng {first} có cùng giá trị."
ADDED = "Thêm {count} dòng có sẵn vào bảng {title}."


class Start(NamedTuple):
    entity: Entity
    rows: list[dict[str, Any]]

    @property
    def line(self) -> str:
        return ADDED.format(count=f"{len(self.rows):,}".replace(",", "."), title=self.entity.title)

    @property
    def query(self) -> str:
        given = {name for row in self.rows for name in row}
        fields = [field for field in self.entity.fields if field.name in given]
        names = ", ".join(f'"{field.name}"' for field in fields)
        table = f'"{self.entity.name}"'
        return (
            f"INSERT INTO {table} ({names}) "  # noqa: S608
            f"SELECT {', '.join(map(value_of, fields))} "
            "FROM jsonb_array_elements($1::jsonb) WITH ORDINALITY AS list (given, place) "
            f"CROSS JOIN LATERAL jsonb_populate_record(NULL::{table}, given) AS made ORDER BY place"
        )

    def name_of(self, row: dict[str, Any]) -> str:
        name = row.get(self.entity.label_field)
        return f" ({name})" if isinstance(name, str) else ""


def value_of(field: EntityField) -> str:
    value, fallback = f'made."{field.name}"', literal(field)
    if fallback is None:
        return value
    return f"CASE WHEN given ? '{field.name}' THEN {value} ELSE {fallback} END"


def repeated(rows: list[dict[str, Any]], field: EntityField) -> str | None:
    seen: dict[Any, int] = {}
    for number, row in enumerate(rows, 1):
        value = row.get(field.name)
        if value is None:
            continue
        if value in seen:
            return REPEATED.format(number=number, first=seen[value], title=field.title)
        seen[value] = number
    return None


def rows_problem(entity: Entity, rows: Any) -> str | None:
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        return NOT_ROWS
    if len(rows) > MOST_ROWS:
        return TOO_MANY
    fields = {
        field.name for field in entity.fields if not field.computed and field.type not in NOT_GIVEN
    }
    needed = [field for field in entity.fields if field.needed and not field.computed]
    for number, row in enumerate(rows, 1):
        for name in row:
            if name not in fields:
                return NOT_FIELD.format(number=number, field=name)
        for field in needed:
            if row.get(field.name, field.default) is None:
                return MISSING.format(number=number, title=field.title)
    doubled = (repeated(rows, field) for field in entity.fields if field.unique)
    return next(filter(None, doubled), None)


def start_in(file: Path, entity: Entity | None) -> Start | str:
    if entity is None:
        return NO_TABLE.format(name=file.stem)
    if entity.part_of is not None:
        return PART_TABLE
    if file.stat().st_size > LARGEST:
        return TOO_LARGE
    try:
        rows = json.loads(file.read_bytes())
    except ValueError:
        return NOT_ROWS
    return rows_problem(entity, rows) or Start(entity, rows)


def starts_in(folder: Path, entities: list[Entity]) -> dict[str, Start | str]:
    known = {entity.name: entity for entity in entities}
    return {
        file.name: start_in(file, known.get(file.stem)) for file in sorted(folder.glob("*.json"))
    }


def fresh_starts(
    folder: Path, data: str | None, entities: list[Entity], known: Collection[str]
) -> list[Start]:
    found = starts_in(folder / data, entities).values() if data else ()
    return [item for item in found if isinstance(item, Start) and item.entity.name not in known]
