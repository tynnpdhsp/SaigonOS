# SPDX-License-Identifier: Apache-2.0
import unicodedata
from decimal import Decimal
from typing import NamedTuple

from pydantic import BaseModel, TypeAdapter

from saigonos_core.entities import SEARCH_FIELD, SYSTEM_FIELDS, Entity, EntityField

COLUMN_TYPES = {
    "text": "text",
    "long_text": "text",
    "integer": "bigint",
    "number": "numeric",
    "boolean": "boolean",
    "date": "date",
    "datetime": "timestamptz",
    "choice": "text",
    "reference": "bigint",
}
WIDER = {("text", "long_text"), ("integer", "number")}
VIETNAMESE = 'COLLATE "vi-x-icu"'
BYTES = 'COLLATE "C"'
RIGHTS = ("read", "create", "update", "delete")
ACCENTED = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
PLAIN = "".join(unicodedata.normalize("NFD", letter)[0] for letter in ACCENTED).replace("đ", "d")
TYPE_FIXED = (
    "Trường {field} của bảng {table} đang có kiểu {old}, không đổi được sang {new}. "
    "Hãy thêm một trường mới."
)
TARGET_FIXED = (
    "Trường {field} của bảng {table} đang trỏ tới bảng {old}, không đổi được sang {new}. "
    "Hãy thêm một trường mới."
)
NEEDS_DEFAULT = (
    "Trường {field} là bắt buộc nhưng bảng {table} đã có từ trước. "
    "Hãy đặt giá trị mặc định cho trường này để các dòng cũ có giá trị."
)
TABLE_ADDED = "Thêm bảng {table} có {count} trường."
TABLE_HIDDEN = "Bỏ bảng {table}, dữ liệu đã nhập được giữ lại."
TABLE_SHOWN = "Dùng lại bảng {table} cùng dữ liệu cũ."
FIELD_ADDED = "Thêm trường {field} vào bảng {table}."
FIELD_HIDDEN = "Bỏ trường {field} khỏi bảng {table}, dữ liệu đã nhập được giữ lại."
FIELD_SHOWN = "Dùng lại trường {field} của bảng {table} cùng dữ liệu cũ."
FIELD_CHANGED = "Đổi quy tắc của trường {field} trong bảng {table}."
TEXT_CHANGED = "Đổi chữ hiển thị của bảng {table}."
ACCESS_CHANGED = "Đổi quyền của bảng {table}."


def called(item: Entity | EntityField) -> str:
    return f"{item.title} ({item.name})"


class Stored(BaseModel):
    entity: Entity
    hidden: bool = False
    hidden_fields: list[EntityField] = []


STORED = TypeAdapter(list[Stored])


class Change(NamedTuple):
    state: list[Stored]
    statements: list[str]
    lines: list[str]
    problems: list[str]


def quoted(name: str) -> str:
    return f'"{name}"'


def text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def decimal(value: int | float) -> str:
    return format(Decimal(str(value)).normalize(), "f")


def literal(field: EntityField) -> str | None:
    value = field.default
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(int(value)) if field.type == "integer" else decimal(value)
    return f"{text(str(value))}::{COLUMN_TYPES[field.type]}"


def named(entity: Entity, field: EntityField, kind: str) -> str:
    return quoted(f"{entity.name}_{field.name}_{kind}")


def rules_of(field: EntityField) -> dict[str, str]:
    column = quoted(field.name)
    rules = {}
    if field.type == "text":
        rules["text"] = (
            f"CHECK ({column} = btrim({column}) AND {column} <> '' "
            f"AND length({column}) <= {field.longest})"
        )
    elif field.type == "long_text":
        rules["text"] = f"CHECK (btrim({column}) <> '' AND length({column}) <= {field.longest})"
    elif field.type == "choice":
        values = ", ".join(text(choice.value) for choice in field.choices or [])
        rules["choice"] = f"CHECK ({column} IN ({values}))"
    bounds = [
        f"{column} {sign} {decimal(bound)}"
        for sign, bound in ((">=", field.min), ("<=", field.max))
        if bound is not None
    ]
    if bounds:
        rules["range"] = f"CHECK ({' AND '.join(bounds)})"
    return rules


def unique_index(entity: Entity, field: EntityField) -> str:
    column = quoted(field.name)
    if COLUMN_TYPES[field.type] == "text":
        column += f" {BYTES}"
    return (
        f"CREATE UNIQUE INDEX {named(entity, field, 'unique')} ON {quoted(entity.name)} ({column})"
    )


def column_of(field: EntityField) -> str:
    parts = [quoted(field.name), COLUMN_TYPES[field.type]]
    if field.type == "text":
        parts.append(VIETNAMESE)
    if field.required:
        parts.append("NOT NULL")
    default = literal(field)
    if default:
        parts.append(f"DEFAULT {default}")
    return " ".join(parts)


def search_column(entity: Entity) -> str:
    texts = [quoted(field.name) for field in entity.fields if field.type == "text"]
    folded = "''::text"
    if texts:
        joined = " || ' ' || ".join(f"coalesce({name}, '')" for name in texts)
        folded = f"translate(lower(normalize({joined}, NFC)), {text(ACCENTED)}, {text(PLAIN)})"
    return f"{SEARCH_FIELD} text GENERATED ALWAYS AS ({folded}) VIRTUAL"


def condition(entity: Entity, right: str) -> str | None:
    found = []
    for rule in entity.access:
        if right not in rule.rights:
            continue
        roles = " OR ".join(f"(SELECT core.has_role({text(role)}))" for role in rule.roles)
        if len(rule.roles) > 1:
            roles = f"({roles})"
        found.append(f"({roles} AND owner = (SELECT core.uid()))" if rule.own else roles)
    return " OR ".join(found) or None


class Builder:
    def __init__(self, user: str) -> None:
        self.user = quoted(user)
        self.tables: list[str] = []
        self.columns: list[str] = []
        self.links: list[str] = []
        self.rights: list[str] = []
        self.lines: list[str] = []
        self.problems: list[str] = []

    def create(self, entity: Entity) -> Stored:
        table = quoted(entity.name)
        parts = ["id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY"]
        parts += [column_of(field) for field in entity.fields]
        parts += [
            "owner text DEFAULT core.uid()",
            "owner_name text DEFAULT core.full_name()",
            "created_at timestamptz NOT NULL DEFAULT now()",
            "updated_at timestamptz NOT NULL DEFAULT now()",
            search_column(entity),
        ]
        parts += [
            f"CONSTRAINT {named(entity, field, kind)} {rule}"
            for field in entity.fields
            for kind, rule in rules_of(field).items()
        ]
        self.tables += [
            f"CREATE TABLE {table} (\n    " + ",\n    ".join(parts) + "\n)",
            f"CREATE INDEX {quoted(f'{entity.name}_owner')} ON {table} (owner)",
            f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
            f"CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION core.audit()",
            f"CREATE TRIGGER touch BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION core.touch_row()",
        ]
        self.tables += [unique_index(entity, field) for field in entity.fields if field.unique]
        for field in entity.fields:
            self.link(entity, field)
        self.grant(entity, [])
        self.lines.append(TABLE_ADDED.format(table=called(entity), count=len(entity.fields)))
        return Stored(entity=entity)

    def link(self, entity: Entity, field: EntityField) -> None:
        if field.entity is None:
            return
        table, column = quoted(entity.name), quoted(field.name)
        self.links += [
            f"ALTER TABLE {table} ADD CONSTRAINT {named(entity, field, 'ref')} "
            f"FOREIGN KEY ({column}) REFERENCES {quoted(field.entity)} (id)",
            f"CREATE INDEX {named(entity, field, 'idx')} ON {table} ({column})",
        ]

    def grant(self, entity: Entity, hidden: list[EntityField]) -> None:
        table = quoted(entity.name)
        fields = ", ".join(quoted(field.name) for field in entity.fields)
        shown = f" ({', '.join(SYSTEM_FIELDS)}, {fields})" if hidden else ""
        granted = {
            "read": f"SELECT{shown}",
            "create": f"INSERT ({fields})",
            "update": f"UPDATE ({fields})",
            "delete": "DELETE",
        }
        clauses = {
            "read": "FOR SELECT USING ({0})",
            "create": "FOR INSERT WITH CHECK ({0})",
            "update": "FOR UPDATE USING ({0}) WITH CHECK ({0})",
            "delete": "FOR DELETE USING ({0})",
        }
        self.revoke(entity)
        for right in RIGHTS:
            allowed = condition(entity, right)
            if allowed is None:
                continue
            self.rights += [
                f"CREATE POLICY model_{right} ON {table} {clauses[right].format(allowed)}",
                f"GRANT {granted[right]} ON {table} TO {self.user}",
            ]

    def revoke(self, entity: Entity) -> None:
        table = quoted(entity.name)
        self.rights += [f"DROP POLICY IF EXISTS model_{right} ON {table}" for right in RIGHTS]
        self.rights.append(f"REVOKE ALL ON {table} FROM {self.user}")

    def add(self, entity: Entity, field: EntityField) -> None:
        if field.required and field.default is None:
            self.problems.append(NEEDS_DEFAULT.format(field=field.title, table=entity.title))
            return
        table = quoted(entity.name)
        self.columns.append(f"ALTER TABLE {table} ADD COLUMN {column_of(field)}")
        self.columns += [
            f"ALTER TABLE {table} ADD CONSTRAINT {named(entity, field, kind)} {rule}"
            for kind, rule in rules_of(field).items()
        ]
        if field.unique:
            self.columns.append(unique_index(entity, field))
        self.link(entity, field)
        self.lines.append(FIELD_ADDED.format(field=called(field), table=entity.title))

    def alter(self, entity: Entity, old: EntityField, new: EntityField) -> bool:
        names = {"field": new.title, "table": entity.title}
        if old.type != new.type and (old.type, new.type) not in WIDER:
            self.problems.append(TYPE_FIXED.format(old=old.type, new=new.type, **names))
            return False
        if old.entity != new.entity:
            self.problems.append(TARGET_FIXED.format(old=old.entity, new=new.entity, **names))
            return False
        prefix = f"ALTER TABLE {quoted(entity.name)}"
        column = f"{prefix} ALTER COLUMN {quoted(new.name)}"
        before, after = rules_of(old), rules_of(new)
        changed = [kind for kind in {**before, **after} if before.get(kind) != after.get(kind)]
        statements = [
            f"{prefix} DROP CONSTRAINT {named(entity, old, kind)}"
            for kind in changed
            if kind in before
        ]
        if COLUMN_TYPES[old.type] != COLUMN_TYPES[new.type]:
            statements.append(f"{column} TYPE {COLUMN_TYPES[new.type]}")
        default = literal(new)
        if default != literal(old):
            statements.append(
                f"{column} SET DEFAULT {default}" if default else f"{column} DROP DEFAULT"
            )
        if new.required and not old.required:
            if default is None:
                self.problems.append(NEEDS_DEFAULT.format(**names))
                return False
            statements += [
                f"UPDATE {quoted(entity.name)} SET {quoted(new.name)} = {default} "
                f"WHERE {quoted(new.name)} IS NULL",
                f"{column} SET NOT NULL",
            ]
        if old.required and not new.required:
            statements.append(f"{column} DROP NOT NULL")
        statements += [
            f"{prefix} ADD CONSTRAINT {named(entity, new, kind)} {after[kind]}"
            for kind in changed
            if kind in after
        ]
        if old.unique and not new.unique:
            statements.append(f"DROP INDEX {named(entity, old, 'unique')}")
        if new.unique and not old.unique:
            statements.append(unique_index(entity, new))
        self.columns += statements
        return bool(statements)

    def change(self, old: Stored, entity: Entity) -> Stored:
        if old.hidden:
            self.lines.append(TABLE_SHOWN.format(table=called(entity)))
        fields = {field.name: field for field in old.entity.fields}
        hidden = {field.name: field for field in old.hidden_fields}
        moved = False
        reworded = (old.entity.title, old.entity.label) != (entity.title, entity.label)
        for field in entity.fields:
            names = {"field": called(field), "table": entity.title}
            if field.name in fields:
                before = fields.pop(field.name)
                if self.alter(entity, before, field):
                    self.lines.append(FIELD_CHANGED.format(**names))
                else:
                    reworded = reworded or before != field
                continue
            moved = True
            if field.name in hidden:
                optional = hidden.pop(field.name).model_copy(update={"required": False})
                self.alter(entity, optional, field)
                self.lines.append(FIELD_SHOWN.format(**names))
            else:
                self.add(entity, field)
        for field in fields.values():
            moved = True
            hidden[field.name] = field
            if field.required:
                column = f"ALTER COLUMN {quoted(field.name)} DROP NOT NULL"
                self.columns.append(f"ALTER TABLE {quoted(entity.name)} {column}")
            self.lines.append(FIELD_HIDDEN.format(field=called(field), table=entity.title))
        if search_column(old.entity) != search_column(entity):
            moved = True
            self.columns += [
                f"ALTER TABLE {quoted(entity.name)} DROP COLUMN {SEARCH_FIELD}",
                f"ALTER TABLE {quoted(entity.name)} ADD COLUMN {search_column(entity)}",
            ]
        if reworded and not self.problems:
            self.lines.append(TEXT_CHANGED.format(table=entity.title))
        if old.entity.access != entity.access:
            self.lines.append(ACCESS_CHANGED.format(table=entity.title))
        if old.hidden or moved or old.entity.access != entity.access:
            self.grant(entity, list(hidden.values()))
        return Stored(entity=entity, hidden_fields=list(hidden.values()))

    def hide(self, old: Stored) -> Stored:
        if old.hidden:
            return old
        self.revoke(old.entity)
        self.lines.append(TABLE_HIDDEN.format(table=called(old.entity)))
        return old.model_copy(update={"hidden": True})


def model_change(user: str, stored: list[Stored], entities: list[Entity]) -> Change:
    builder = Builder(user)
    before = {item.entity.name: item for item in stored}
    state = []
    for entity in entities:
        old = before.pop(entity.name, None)
        state.append(builder.create(entity) if old is None else builder.change(old, entity))
    state += [builder.hide(old) for old in before.values()]
    statements = [*builder.tables, *builder.columns, *builder.links, *builder.rights]
    return Change(state, statements, builder.lines, builder.problems)
