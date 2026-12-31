# SPDX-License-Identifier: Apache-2.0
import hashlib
from collections.abc import Iterator
from itertools import groupby
from typing import Literal, NamedTuple

from pydantic import BaseModel, TypeAdapter

from saigonos_core.entities import (
    OPTIONS,
    PARENT,
    POSITION,
    SEARCH_FIELD,
    UNIT,
    Choice,
    Entity,
    EntityField,
    EntityRule,
)
from saigonos_core.expressions import ZONE, quote
from saigonos_core.model_columns import (
    CLOCK,
    column_of,
    column_type,
    columns_of,
    literal,
    quoted,
    rule_of,
    rules_of,
    search_column,
    unique_index,
)
from saigonos_core.model_programs import RECALCULATING, Program, Programs, removal
from saigonos_core.model_rights import condition
from saigonos_core.modeling import Key, Model
from saigonos_core.workflows import DUE_AT, STATE, STATE_AT, Workflow

WIDER = {("text", "long_text"), ("integer", "number")}
RIGHTS = ("read", "create", "update", "delete")
DERIVED = ("formula", "rollup")
LISTED = ("people", "links")
TYPE_FIXED = (
    "Trường {field} của bảng {table} đang có kiểu {old}, không đổi được sang {new}. "
    "Hãy thêm một trường mới."
)
TARGET_FIXED = (
    "Trường {field} của bảng {table} đang trỏ tới bảng {old}, không đổi được sang {new}. "
    "Hãy thêm một trường mới."
)
PEOPLE_FIXED = (
    "Trường {field} của bảng {table} đang chọn nhiều người nên không đổi lại được thành một người."
)
LINKS_FIXED = (
    "Trường {field} của bảng {table} đang chọn nhiều dòng nên không đổi lại được thành một dòng."
)
PART_FIXED = "Bảng {table} đã được cài đặt nên không đổi được bảng cha. Hãy thêm một bảng mới."
TABLE_ADDED = "Thêm bảng {table} có {count} trường."
PART_ADDED = "Thêm bảng con {table} của bảng {parent}, có {count} trường."
TABLE_HIDDEN = "Bỏ bảng {table}, dữ liệu đã nhập được giữ lại."
TABLE_SHOWN = "Dùng lại bảng {table} cùng dữ liệu cũ."
FIELD_ADDED = "Thêm trường {field} vào bảng {table}."
FIELD_HIDDEN = "Bỏ trường {field} khỏi bảng {table}, dữ liệu đã nhập được giữ lại."
FIELD_DROPPED = "Bỏ trường {field} khỏi bảng {table}."
FIELD_SHOWN = "Dùng lại trường {field} của bảng {table} cùng dữ liệu cũ."
FIELD_CHANGED = "Đổi quy tắc của trường {field} trong bảng {table}."
FORMULA_CHANGED = "Đổi cách tính trường {field} của bảng {table}."
AUTOMATIONS_SET = "Đặt {count} việc tự động cho bảng {table}."
AUTOMATIONS_GONE = "Bỏ mọi việc tự động của bảng {table}."
COMMENTS_ON = "Mở phần trao đổi ở mỗi dòng của bảng {table}."
COMMENTS_OFF = "Tắt phần trao đổi của bảng {table}, các trao đổi đã viết được giữ lại."
FLOW_ADDED = "Thêm quy trình {count} trạng thái cho bảng {table}."
FLOW_CHANGED = "Đổi quy trình của bảng {table}."
FLOW_DROPPED = "Bỏ quy trình của bảng {table}, trạng thái của các dòng được giữ lại."
LOOK_CHANGED = "Đổi cách hiển thị của bảng {table}."
RULES_CHANGED = "Đổi quy tắc của bảng {table}."
ACCESS_CHANGED = "Đổi quyền của bảng {table}."
PUBLIC_ON = "Mở biểu mẫu công khai của bảng {table} tại {place}."
PUBLIC_CHANGED = "Đổi biểu mẫu công khai của bảng {table}."
PUBLIC_OFF = "Đóng biểu mẫu công khai của bảng {table}."
SCREENS_CHANGED = "Đổi các màn hình và mẫu in của bảng {table}."

NEEDS_DEFAULT = (
    "Trường {field} là bắt buộc nhưng bảng {table} có {count} dòng chưa có giá trị. "
    "Hãy đặt giá trị mặc định cho trường này."
)
NEEDS_VALUES = (
    "Trường {field} là bắt buộc nhưng bảng {table} có {count} dòng chưa có giá trị. "
    "Hãy bỏ bắt buộc, cài đặt, điền đủ các dòng này rồi mới đặt bắt buộc."
)
RULE_BROKEN = (
    "Trường {field} của bảng {table} có {count} dòng không đạt quy tắc mới. "
    "Hãy sửa các dòng này trước."
)
CHOICE_IN_USE = (
    "Trường {field} của bảng {table} có {count} dòng đang chọn giá trị đã bỏ. "
    "Hãy chọn giá trị thay thế."
)
STATE_IN_USE = "Bảng {table} có {count} dòng đang ở trạng thái đã bỏ. Hãy chọn trạng thái thay thế."
STATE_GIVEN = "Đặt trạng thái {state} cho {count} dòng đang có của bảng {table}."
STATE_MOVED = "Chuyển {count} dòng của bảng {table} sang trạng thái {state}."
REPEATED = (
    "Trường {field} của bảng {table} có {count} dòng trùng giá trị với nhau. "
    "Hãy sửa các dòng này trước."
)
ROWS_BROKEN = (
    "Bảng {table} có {count} dòng không đạt quy tắc sau. Hãy sửa các dòng này trước. {message}"
)
ROWS_KEPT = "Bảng {table} có {count} dòng cũ không đạt quy tắc sau và được giữ nguyên. {message}"
CHOICE_MOVED = "Chuyển {count} dòng của bảng {table} sang lựa chọn {choice} ở trường {field}."
FILLED = "Điền giá trị mặc định vào trường {field} cho {count} dòng của bảng {table}."
RECALCULATED = "Tính lại trường {field} cho {count} dòng của bảng {table}."
NUMBERED = "Cấp mã ở trường {field} cho {count} dòng của bảng {table}."


class Stored(BaseModel):
    entity: Entity
    hidden: bool = False
    hidden_fields: list[EntityField] = []
    programs: dict[str, str] = {}
    computed: dict[str, str] = {}
    kept_states: bool = False


class Count(NamedTuple):
    query: str
    text: str
    kind: Literal["line", "warning", "problem"] = "line"


class Change(NamedTuple):
    state: list[Stored]
    statements: list[str]
    lines: list[str]
    problems: list[str]
    counts: list[Count]


STORED = TypeAdapter(list[Stored])


def called(item: Entity | EntityField) -> str:
    return f"{item.title} ({item.name})"


def mark(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def state_rule(entity: Entity, flow: Workflow) -> str:
    known = ", ".join(quote(state.name) for state in flow.states)
    name = quoted(f"{entity.name}_state_known")
    return f"CONSTRAINT {name} CHECK ({STATE} IN ({known}))"


def flow_columns(flow: Workflow) -> list[str]:
    return [
        f"{STATE} text NOT NULL DEFAULT {quote(flow.first.name)}",
        f"{STATE_AT} timestamptz NOT NULL DEFAULT clock_timestamp()",
        f"{DUE_AT} timestamptz",
    ]


def reached(field: EntityField) -> str:
    return "" if field.at is None else f"AND {STATE} = {quote(field.at)} "


def revoked(table: str, user: str) -> list[str]:
    dropped = [f"DROP POLICY IF EXISTS model_{right} ON {quoted(table)}" for right in RIGHTS]
    return [*dropped, f"REVOKE ALL ON {quoted(table)} FROM {user}"]


class Builder:
    def __init__(self, schema: str, entities: list[Entity]) -> None:
        self.model = Model(entities)
        self.programs = Programs(schema, self.model)
        self.user = quoted(f"{schema}_user")
        self.dropped: list[str] = []
        self.tables: list[str] = []
        self.columns: list[str] = []
        self.links: list[str] = []
        self.views: list[str] = []
        self.standing: list[tuple[str, dict[str, Program]]] = []
        self.made: list[str] = []
        self.late: list[str] = []
        self.lines: list[str] = []
        self.problems: list[str] = []
        self.counts: list[Count] = []
        self.known: set[str] = set()
        self.added: set[Key] = set()
        self.moved: set[Key] = set()
        self.fresh_rules: list[tuple[Entity, EntityRule]] = []
        self.unguarded: set[str] = set()

    def create(self, entity: Entity) -> Stored:
        table = quoted(entity.name)
        parts = ["id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY"]
        if entity.part_of is not None:
            parts += [f"{PARENT} bigint NOT NULL", f"{POSITION} integer NOT NULL DEFAULT 0"]
        for field in entity.fields:
            parts += columns_of(self.model, entity, field)
        parts += [
            "owner text DEFAULT core.uid()",
            "owner_name text DEFAULT core.full_name()",
            f"{UNIT} text DEFAULT core.unit()",
            "created_at timestamptz NOT NULL DEFAULT now()",
            "updated_at timestamptz NOT NULL DEFAULT now()",
            search_column(entity),
        ]
        if entity.workflow is not None:
            parts += [*flow_columns(entity.workflow), state_rule(entity, entity.workflow)]
        parts += [
            f"CONSTRAINT {rule_of(entity, field, kind)} CHECK ({rule})"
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
        if entity.workflow is not None:
            self.tables.append(self.state_index(entity))
        self.tables += [unique_index(entity, field) for field in entity.fields if field.single]
        if entity.part_of is not None:
            self.links += [
                f"ALTER TABLE {table} ADD CONSTRAINT {quoted(f'{entity.name}_{PARENT}_ref')} "
                f"FOREIGN KEY ({PARENT}) REFERENCES {quoted(entity.part_of)} (id) "
                "ON DELETE CASCADE",
                f"CREATE INDEX {quoted(f'{entity.name}_{PARENT}_idx')} ON {table} "
                f"({PARENT}, {POSITION})",
            ]
        for field in entity.fields:
            self.link(entity, field)
        text, parent = TABLE_ADDED, self.model.entities.get(entity.part_of or "")
        if parent is not None:
            text = PART_ADDED.replace("{parent}", parent.title)
        self.lines.append(text.format(table=called(entity), count=len(entity.fields)))
        if entity.workflow is not None:
            count = len(entity.workflow.states)
            self.lines.append(FLOW_ADDED.format(table=entity.title, count=count))
        if entity.automations:
            count = len(entity.automations)
            self.lines.append(AUTOMATIONS_SET.format(table=entity.title, count=count))
        self.tell_public(None, entity)
        computed = {field.name: self.made_of(entity, field) for field in self.computed(entity)}
        return Stored(entity=entity, programs=self.renew(entity, {}, []), computed=computed)

    def tell_public(self, old: Entity | None, entity: Entity) -> None:
        before = old.public if old is not None else None
        if before == entity.public:
            return
        place = f"/apps/{self.programs.schema.replace('_', '-')}/gui/{entity.name}"
        text = PUBLIC_OFF if entity.public is None else PUBLIC_CHANGED if before else PUBLIC_ON
        self.lines.append(text.format(table=entity.title, place=place))

    def state_index(self, entity: Entity) -> str:
        return (
            f"CREATE INDEX IF NOT EXISTS {quoted(f'{entity.name}_state')} "
            f"ON {quoted(entity.name)} ({STATE})"
        )

    def states(self, stored: Stored, entity: Entity) -> None:
        flow, before = entity.workflow, stored.entity.workflow
        table, names = f"ALTER TABLE {quoted(entity.name)}", {"table": entity.title}
        rule = quoted(f"{entity.name}_state_known")
        if flow is None:
            if before is not None:
                self.columns.append(f"{table} DROP CONSTRAINT IF EXISTS {rule}")
                self.lines.append(FLOW_DROPPED.format(**names))
            return
        if before == flow:
            return
        titles = {state.name: state.title for state in flow.states}
        known = ", ".join(map(quote, titles))
        self.moved.add((entity.name, STATE))
        if before is None:
            start = flow.existing or flow.first.name
            self.columns += [
                f"{table} ADD COLUMN IF NOT EXISTS {column}" for column in flow_columns(flow)
            ]
            self.columns.append(self.state_index(entity))
            given = f"UPDATE {quoted(entity.name)} SET {STATE} = {quote(start)}"
            if start != flow.first.name:
                self.columns.append(f"{given} WHERE {STATE_AT} >= transaction_timestamp()")
            self.columns.append(f"{given} WHERE {STATE} NOT IN ({known})")
            self.lines.append(FLOW_ADDED.format(count=len(flow.states), **names))
            text = STATE_GIVEN.format(state=titles[start], count="{count}", **names)
            self.count(entity, f"{STATE} NOT IN ({known})" if stored.kept_states else "true", text)
        else:
            self.lines.append(FLOW_CHANGED.format(**names))
        if before is None or {state.name for state in before.states} != set(titles):
            self.columns.append(f"{table} DROP CONSTRAINT IF EXISTS {rule}")
            gone: list[str] = []
            for state in flow.states if before is not None else []:
                if state.replaces:
                    old_names = ", ".join(map(quote, state.replaces))
                    where = f"{STATE} IN ({old_names})"
                    self.columns.append(
                        f"UPDATE {quoted(entity.name)} SET {STATE} = {quote(state.name)} "
                        f"WHERE {where}"
                    )
                    text = STATE_MOVED.format(state=state.title, count="{count}", **names)
                    self.count(entity, where, text)
                    gone += state.replaces
            if before is not None:
                kept = ", ".join(map(quote, [*titles, *gone]))
                text = STATE_IN_USE.format(count="{count}", **names)
                self.count(entity, f"{STATE} NOT IN ({kept})", text, "problem")
            self.columns.append(f"{table} ADD {state_rule(entity, flow)}")
        if before is None or before.first.name != flow.first.name:
            self.columns.append(
                f"{table} ALTER COLUMN {STATE} SET DEFAULT {quote(flow.first.name)}"
            )

    def computed(self, entity: Entity) -> Iterator[EntityField]:
        return (field for field in entity.fields if field.computed)

    def made_of(self, entity: Entity, field: EntityField) -> str:
        kind = column_type(self.model, entity, field)
        if field.type == "formula":
            source = self.programs.formula(entity, field)
        else:
            source = self.programs.refreshed(entity, [field]) if field.rollup else field.type
        return f"{kind}:{mark(source)}"

    def link(self, entity: Entity, field: EntityField) -> None:
        if field.entity is None:
            return
        table, column = quoted(entity.name), quoted(field.name)
        if field.many:
            self.links.append(
                f"CREATE INDEX {rule_of(entity, field, 'idx')} ON {table} USING gin ({column})"
            )
            return
        self.links += [
            f"ALTER TABLE {table} ADD CONSTRAINT {rule_of(entity, field, 'ref')} "
            f"FOREIGN KEY ({column}) REFERENCES {quoted(field.entity)} (id)",
            f"CREATE INDEX {rule_of(entity, field, 'idx')} ON {table} ({column})",
        ]

    def renew(
        self,
        entity: Entity,
        old: dict[str, str],
        hidden: list[EntityField],
        kept_states: bool = False,
    ) -> dict[str, str]:
        wanted = self.programs.of(entity)
        partly = bool(hidden or entity.masked) or kept_states
        wanted["rights"] = Program(tuple(self.rights(entity, partly)), late=True)
        marks = {name: mark(*program.create) for name, program in wanted.items()} | {UNIT: "1"}
        if entity.name in self.known and UNIT not in old:
            self.keep_units(entity)
        if entity.name in self.unguarded:
            old = {name: value for name, value in old.items() if name != "rights"}
        # Hàm waiting trả về kiểu của view nên view đổi thì bỏ hàm trước, tạo lại sau
        remade = {"waiting"} if "view" in old and marks.get("view") != old["view"] else set()
        for name in sorted(old, key=lambda item: item == "view"):
            if name not in ("rights", UNIT) and (marks.get(name) != old[name] or name in remade):
                self.dropped += removal(entity.name, name)
        for name, program in wanted.items():
            if old.get(name) != marks[name] or name in remade:
                place = self.views if name == "view" else self.late if program.late else self.made
                place.extend(program.create)
        if "view" in wanted and old.get("view") == marks["view"]:
            both = {name: wanted[name] for name in ("waiting", "view") if name in wanted}
            kept = {name: item for name, item in both.items() if old.get(name) == marks[name]}
            self.standing.append((entity.name, kept))
        return marks

    # PostgreSQL không cho đổi kiểu hay bỏ cột mà một view đang đọc
    def stand_again(self) -> None:
        for table, programs in self.standing if self.columns else []:
            for name, program in programs.items():
                self.dropped += removal(table, name)
                (self.views if name == "view" else self.made).extend(program.create)

    def keep_units(self, entity: Entity) -> None:
        table = f"ALTER TABLE {quoted(entity.name)}"
        self.columns += [
            f"{table} ADD COLUMN IF NOT EXISTS {UNIT} text DEFAULT core.unit()",
            f"{table} DISABLE TRIGGER USER",
            f"UPDATE {quoted(entity.name)} SET {UNIT} = core.unit_of(owner) WHERE {UNIT} IS NULL",
            f"{table} ENABLE TRIGGER USER",
        ]

    def allowed(self, entity: Entity) -> dict[str, str | None]:
        if entity.part_of is None:
            allowed = {right: condition(entity, right) for right in RIGHTS}
            return allowed | {"read": self.programs.reading(entity)}
        parent = self.model.entities[entity.part_of]
        row = f"whole.id = {quoted(entity.name)}.{PARENT}"
        seen = f"EXISTS (SELECT FROM {quoted(parent.name)} AS whole WHERE {row}"
        creating, updating = (condition(parent, right, "whole.") for right in ("create", "update"))
        changing = [f"({updating})"] if updating else []
        if creating and creating != updating:
            changing.append(f"(({creating}) AND whole.created_at = now())")
        writing = f"{seen} AND ({' OR '.join(changing)}))" if changing else None
        reading = f"{seen})" if condition(parent, "read") else None
        return {"read": reading, "create": writing, "update": writing, "delete": writing}

    def rights(self, entity: Entity, partly: bool) -> list[str]:
        table = quoted(entity.name)
        own = [PARENT, POSITION] if entity.part_of is not None else []
        given = ", ".join(quoted(field.name) for field in entity.fields if not field.computed)
        inserted = ", ".join([*own, given])
        updated = ", ".join([*own[1:], given])
        columns = [
            name
            for name, field in self.programs.columns(entity).items()
            if field is None or not field.viewers
        ]
        granted = {
            "read": f"SELECT ({', '.join(columns)})" if partly else "SELECT",
            "create": f"INSERT ({inserted})",
            "update": f"UPDATE ({updated})",
            "delete": "DELETE",
        }
        clauses = {
            "read": "FOR SELECT USING ({0})",
            "create": "FOR INSERT WITH CHECK ({0})",
            "update": "FOR UPDATE USING ({0}) WITH CHECK ({0})",
            "delete": "FOR DELETE USING ({0})",
        }
        statements = revoked(entity.name, self.user)
        for right, allowed in self.allowed(entity).items():
            if allowed is not None and granted[right] not in ("INSERT ()", "UPDATE ()"):
                statements += [
                    f"CREATE POLICY model_{right} ON {table} {clauses[right].format(allowed)}",
                    f"GRANT {granted[right]} ON {table} TO {self.user}",
                ]
        return statements

    def count(
        self,
        entity: Entity,
        where: str,
        text: str,
        kind: Literal["line", "warning", "problem"] = "line",
    ) -> None:
        source = f"{self.programs.table(entity)} AS item"
        if ZONE in where:
            source += f' CROSS JOIN (SELECT {CLOCK} AS {ZONE}) AS "Clock"'
        self.counts.append(Count(f"SELECT count(*) FROM {source} WHERE {where}", text, kind))

    def add(self, entity: Entity, field: EntityField) -> None:
        names = {"field": field.title, "table": entity.title, "count": "{count}"}
        table = quoted(entity.name)
        self.added.add((entity.name, field.name))
        self.columns += [
            f"ALTER TABLE {table} ADD COLUMN {column}"
            for column in columns_of(self.model, entity, field)
        ]
        self.columns += [
            f"ALTER TABLE {table} ADD CONSTRAINT {rule_of(entity, field, kind)} CHECK ({rule})"
            for kind, rule in rules_of(field).items()
        ]
        if field.single:
            self.columns.append(unique_index(entity, field))
        if field.needed and field.default is None:
            text = NEEDS_DEFAULT if field.type in OPTIONS["default"] else NEEDS_VALUES
            self.count(entity, "true", text.format(**names), "problem")
        self.link(entity, field)
        self.lines.append(FIELD_ADDED.format(field=called(field), table=entity.title))

    def replaced(self, entity: Entity, field: EntityField, names: dict[str, str]) -> list[str]:
        table, column = quoted(entity.name), quoted(field.name)
        statements = []
        for choice in field.choices or []:
            gone = ", ".join(quote(value) for value in choice.replaces)
            if not gone:
                continue
            if field.type == "choice":
                value, where = quote(choice.value), f"{column} IN ({gone})"
            else:
                changed = f"CASE WHEN value IN ({gone}) THEN {quote(choice.value)} ELSE value END"
                value = (
                    f"ARRAY(SELECT DISTINCT {changed} FROM unnest({column}) AS value ORDER BY 1)"
                )
                where = f"{column} && ARRAY[{gone}]"
            statements.append(f"UPDATE {table} SET {column} = {value} WHERE {where}")
            self.moved.add((entity.name, field.name))
            self.count(entity, where, CHOICE_MOVED.format(choice=choice.title, **names))
        return statements

    def indexed(
        self, entity: Entity, old: EntityField, new: EntityField, names: dict[str, str]
    ) -> list[str]:
        if old.single == new.single:
            return []
        if old.single:
            return [f"DROP INDEX {rule_of(entity, old, 'unique')}"]
        cell = quoted(new.name)
        twin = f"other.id <> item.id AND other.{cell} = item.{cell}"
        where = f"EXISTS (SELECT FROM {self.programs.table(entity)} AS other WHERE {twin})"
        self.count(entity, where, REPEATED.format(**names), "problem")
        return [unique_index(entity, new)]

    def alter(self, entity: Entity, old: EntityField, new: EntityField) -> bool:
        names = {"field": new.title, "table": entity.title, "count": "{count}"}
        if old.type != new.type and (old.type, new.type) not in WIDER:
            self.problems.append(TYPE_FIXED.format(old=old.type, new=new.type, **names))
            return False
        if old.entity != new.entity:
            self.problems.append(TARGET_FIXED.format(old=old.entity, new=new.entity, **names))
            return False
        if new.computed:
            self.columns += self.indexed(entity, old, new, names)
            return False
        prefix = f"ALTER TABLE {quoted(entity.name)}"
        cell = quoted(new.name)
        column = f"{prefix} ALTER COLUMN {cell}"
        before, after = rules_of(old), rules_of(new)
        changed = [kind for kind in {**before, **after} if before.get(kind) != after.get(kind)]
        statements = [
            f"{prefix} DROP CONSTRAINT {rule_of(entity, old, kind)}"
            for kind in changed
            if kind in before
        ]
        kinds = [column_type(self.model, entity, field) for field in (old, new)]
        if old.many and not new.many and old.type != "file":
            text = PEOPLE_FIXED if old.type == "person" else LINKS_FIXED
            self.problems.append(text.format(**names))
            return False
        if old.type == "person" and new.many and not old.many:
            self.unguarded.add(entity.name)
            statements += [
                *revoked(entity.name, self.user),
                f"{column} DROP DEFAULT",
                f"{column} TYPE {kinds[1]} "
                f"USING CASE WHEN {cell} IS NOT NULL THEN ARRAY[{cell}] END",
            ]
            old = old.model_copy(update={"default": None})
        elif old.type == "reference" and new.many and not old.many:
            statements += [
                f"{prefix} DROP CONSTRAINT {rule_of(entity, old, 'ref')}",
                f"DROP INDEX {rule_of(entity, old, 'idx')}",
                f"{column} TYPE {kinds[1]} "
                f"USING CASE WHEN {cell} IS NOT NULL THEN ARRAY[{cell}] END",
            ]
            self.link(entity, new)
        elif kinds[0] != kinds[1]:
            statements.append(f"{column} TYPE {kinds[1]}")
        default = literal(new)
        if default != literal(old):
            statements.append(
                f"{column} SET DEFAULT {default}" if default else f"{column} DROP DEFAULT"
            )
        if "choice" in changed:
            statements += self.replaced(entity, new, names)
        if new.needed and not old.needed:
            if default is not None:
                statements.append(
                    f"UPDATE {quoted(entity.name)} SET {cell} = {default} WHERE {cell} IS NULL"
                )
                self.moved.add((entity.name, new.name))
            statements.append(f"{column} SET NOT NULL")
            text = NEEDS_DEFAULT if new.type in OPTIONS["default"] else NEEDS_VALUES
            missing = (FILLED, "line") if default is not None else (text, "problem")
            self.count(entity, f"{cell} IS NULL", missing[0].format(**names), missing[1])
        if old.needed and not new.needed:
            statements.append(f"{column} DROP NOT NULL")
        for kind in changed:
            if kind in after:
                name = rule_of(entity, new, kind)
                statements.append(f"{prefix} ADD CONSTRAINT {name} CHECK ({after[kind]})")
                rule, text = after[kind], RULE_BROKEN
                if kind == "choice":
                    gone = [value for choice in new.choices or [] for value in choice.replaces]
                    fields = [*(new.choices or []), *(Choice(value=v, title=v) for v in gone)]
                    rule = rules_of(new.model_copy(update={"choices": fields}))[kind]
                    text = CHOICE_IN_USE
                if kind not in LISTED:
                    self.count(entity, f"NOT ({rule})", text.format(**names), "problem")
        self.columns += [*statements, *self.indexed(entity, old, new, names)]
        logic = {"show_when", "required", "editors", "viewers", "role", "at"}
        moved = bool(statements) or old.single != new.single
        return moved or old.model_dump(include=logic) != new.model_dump(include=logic)

    def compute(self, old: Stored, entity: Entity) -> dict[str, str]:
        marks = {}
        for field in self.computed(entity):
            made, before = self.made_of(entity, field), old.computed.get(field.name)
            marks[field.name] = made
            if before is not None and before.split(":")[0] != made.split(":")[0]:
                table = f"ALTER TABLE {quoted(entity.name)}"
                column = column_of(self.model, entity, field)
                self.columns += [
                    f"{table} DROP COLUMN {quoted(field.name)}",
                    f"{table} ADD COLUMN {column}",
                ]
            if before != made or old.hidden:
                self.moved.add((entity.name, field.name))
            if before not in (None, made):
                self.lines.append(FORMULA_CHANGED.format(field=called(field), table=entity.title))
        return marks

    def change(self, old: Stored, entity: Entity) -> Stored:
        self.known.add(entity.name)
        if old.hidden:
            self.lines.append(TABLE_SHOWN.format(table=called(entity)))
        if old.entity.part_of != entity.part_of:
            self.problems.append(PART_FIXED.format(table=entity.title))
        fields = {field.name: field for field in old.entity.fields}
        hidden = {field.name: field for field in old.hidden_fields}
        reworded = (old.entity.title, old.entity.label) != (entity.title, entity.label)
        for field in entity.fields:
            names = {"field": called(field), "table": entity.title}
            before = fields.pop(field.name, None)
            if before is not None:
                if self.alter(entity, before, field):
                    self.lines.append(FIELD_CHANGED.format(**names))
                elif not field.computed or before.title != field.title:
                    reworded = reworded or before != field
            elif field.name in hidden:
                optional = hidden.pop(field.name).model_copy(update={"required": False})
                self.alter(entity, optional, field)
                self.moved.add((entity.name, field.name))
                self.lines.append(FIELD_SHOWN.format(**names))
            else:
                self.add(entity, field)
        for field in fields.values():
            self.drop(entity, field, hidden)
        self.states(old, entity)
        if search_column(old.entity) != search_column(entity):
            table = f"ALTER TABLE {quoted(entity.name)}"
            self.columns += [
                f"{table} DROP COLUMN {SEARCH_FIELD}",
                f"{table} ADD COLUMN {search_column(entity)}",
            ]
        computed = self.compute(old, entity)
        if reworded and not self.problems:
            self.lines.append(LOOK_CHANGED.format(table=entity.title))
        if old.entity.rules != entity.rules:
            self.lines.append(RULES_CHANGED.format(table=entity.title))
            fresh = [rule for rule in entity.rules if rule not in old.entity.rules]
            self.fresh_rules += [(entity, rule) for rule in fresh]
        if old.entity.automations != entity.automations:
            count = len(entity.automations)
            text = AUTOMATIONS_SET if count else AUTOMATIONS_GONE
            self.lines.append(text.format(table=entity.title, count=count))
        if old.entity.comments != entity.comments:
            text = COMMENTS_ON if entity.comments else COMMENTS_OFF
            self.lines.append(text.format(table=entity.title))
        if old.entity.access != entity.access:
            self.lines.append(ACCESS_CHANGED.format(table=entity.title))
        self.tell_public(None if old.hidden else old.entity, entity)
        screens = {"views", "tabs", "prints"}
        if old.entity.model_dump(include=screens) != entity.model_dump(include=screens):
            self.lines.append(SCREENS_CHANGED.format(table=entity.title))
        kept = list(hidden.values())
        dropped_flow = old.entity.workflow is not None or old.kept_states
        stored = Stored(entity=entity, hidden_fields=kept, computed=computed)
        stored.kept_states = dropped_flow and entity.workflow is None
        stored.programs = self.renew(entity, old.programs, kept, stored.kept_states)
        return stored

    def drop(self, entity: Entity, field: EntityField, hidden: dict[str, EntityField]) -> None:
        table, column = f"ALTER TABLE {quoted(entity.name)}", quoted(field.name)
        if field.type in DERIVED:
            self.columns.append(f"{table} DROP COLUMN {column}")
        else:
            hidden[field.name] = field
            if field.needed:
                self.columns.append(f"{table} ALTER COLUMN {column} DROP NOT NULL")
        text = FIELD_DROPPED if field.type in DERIVED else FIELD_HIDDEN
        self.lines.append(text.format(field=called(field), table=entity.title))

    def count_rules(self) -> None:
        for entity, rule in self.fresh_rules:
            keys = set()
            for name in self.programs.names(rule):
                link, _, inner = name.partition(".")
                keys.add((entity.name, link))
                if inner:
                    keys.add((self.model.target(entity, link).name, inner))
            if keys & (self.added | self.moved) or not {name for name, _ in keys} <= self.known:
                continue
            kept = rule.kind == "check"
            text = (ROWS_KEPT if kept else ROWS_BROKEN).format(
                table=entity.title, message=rule.message, count="{count}"
            )
            broken = self.programs.broken(entity, rule, "item")
            self.count(entity, broken, text, "warning" if kept else "problem")

    def hide(self, old: Stored) -> Stored:
        if old.hidden:
            return old
        for name in sorted(old.programs, key=lambda item: item == "view"):
            if name not in ("rights", UNIT):
                self.dropped += removal(old.entity.name, name)
        self.late += revoked(old.entity.name, self.user)
        self.lines.append(TABLE_HIDDEN.format(table=called(old.entity)))
        return old.model_copy(update={"hidden": True, "programs": {}})

    def affected(self) -> list[tuple[Entity, EntityField]]:
        done: dict[Key, bool] = {}
        order: list[tuple[Entity, EntityField]] = []

        def visit(key: Key) -> bool:
            if key in done:
                return done[key]
            found = [visit(other) for other in self.model.needs(key)]
            done[key] = key in self.moved or any(found)
            entity = self.model.entities[key[0]]
            field = entity.field(key[1])
            if done[key] and field and field.computed and entity.name in self.known:
                order.append((entity, field))
            return done[key]

        for kinds in (("code",), DERIVED):
            for entity in self.model.entities.values():
                for field in self.computed(entity):
                    if field.type in kinds:
                        visit((entity.name, field.name))
        return order

    def recalculated(self) -> list[str]:
        order = self.affected()
        if not order:
            return []
        for entity, field in order:
            text = NUMBERED if field.type == "code" else RECALCULATED
            kept = field.type == "code" and (entity.name, field.name) not in self.added
            where = f"item.{quoted(field.name)} IS NULL" if kept else "true"
            if field.at is not None:
                where = f"item.{quoted(field.name)} IS NULL AND item.{STATE} = {quote(field.at)}"
            text = text.format(field=field.title, table=entity.title, count="{count}")
            self.count(entity, where, text)
        asked = ",".join(f"{entity.name}.{field.name}" for entity, field in order)
        entities = {entity.name: entity for entity, _ in order}
        steps = [f"SET LOCAL {RECALCULATING} = {quote(f',{asked},')}"]
        for entity in entities.values():
            steps.append(f"ALTER TABLE {quoted(entity.name)} DISABLE TRIGGER USER")
            if "compute" in self.programs.of(entity):
                steps.append(f"ALTER TABLE {quoted(entity.name)} ENABLE TRIGGER compute")
        for (name, kind), items in groupby(order, key=lambda item: (item[0].name, item[1].type)):
            fields = [field for _, field in items]
            table, column = quoted(name), quoted(fields[0].name)
            if kind == "code":
                steps += [
                    "DO $fill$\nDECLARE\n    row bigint;\nBEGIN\n"
                    f"    FOR row IN SELECT id FROM {table} WHERE {quoted(field.name)} IS NULL "
                    f"{reached(field)}ORDER BY id LOOP\n"
                    f"        UPDATE {table} SET {quoted(field.name)} = NULL WHERE id = row;\n"
                    "    END LOOP;\nEND\n$fill$"
                    for field in fields
                ]
            elif kind == "formula":
                steps.append(f"UPDATE {table} SET {column} = {column}")
            else:
                steps.append(self.programs.refreshed(entities[name], fields))
        steps += [f"ALTER TABLE {quoted(name)} ENABLE TRIGGER USER" for name in entities]
        return [*steps, f"SET LOCAL {RECALCULATING} = ','"]

    def statements(self) -> list[str]:
        self.count_rules()
        recalculated = self.recalculated()
        self.stand_again()
        steps = [*self.dropped, *self.tables, *self.columns, *self.links, *self.views, *self.made]
        steps += [*recalculated, *self.late]
        if recalculated or any(item.startswith("UPDATE") for item in self.columns):
            steps = ["SET CONSTRAINTS ALL IMMEDIATE", f"SET LOCAL {RECALCULATING} = ','", *steps]
        return steps


def model_change(schema: str, stored: list[Stored], entities: list[Entity]) -> Change:
    builder = Builder(schema, entities)
    before = {item.entity.name: item for item in stored}
    state = []
    for entity in entities:
        old = before.pop(entity.name, None)
        state.append(builder.create(entity) if old is None else builder.change(old, entity))
    state += [builder.hide(old) for old in before.values()]
    statements = [] if builder.problems else builder.statements()
    return Change(state, statements, builder.lines, builder.problems, builder.counts)
