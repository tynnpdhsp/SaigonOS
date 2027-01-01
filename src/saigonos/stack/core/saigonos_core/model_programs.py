# SPDX-License-Identifier: Apache-2.0
import json
import re
from collections.abc import Callable, Iterable
from typing import NamedTuple

from saigonos_core.conditions import all_sql, names_in
from saigonos_core.entities import (
    PARENT,
    POSITION,
    SYSTEM_FIELDS,
    VIEW,
    Entity,
    EntityField,
    EntityRule,
    Rollup,
)
from saigonos_core.expressions import DATETIME, NAMED, NUMBER, ZONE, formula_sql, quote
from saigonos_core.model_automations import AutomationPrograms
from saigonos_core.model_columns import CLOCK, literal, name_column, quoted
from saigonos_core.model_rights import condition
from saigonos_core.model_workflow import ACT_TAKES, ACTING, FlowPrograms
from saigonos_core.modeling import Model, source_of
from saigonos_core.workflows import FLOW_COLUMNS, STATE

RECALCULATING = "saigonos.recalculating"
RESTORING = "saigonos.restoring"
MODE = f"coalesce(current_setting('{RECALCULATING}', true), '')"
STOPS = {
    "check": "check_violation",
    "unique": "unique_violation",
    "no_overlap": "exclusion_violation",
}
TAKES = {
    "count": "count(source.id)",
    "sum": "sum({0})",
    "avg": "avg({0})",
    "min": "min({0})",
    "max": "max({0})",
}
MOMENTS = {
    "rollup_insert": "INSERT ON {0} REFERENCING NEW TABLE AS new_rows",
    "rollup_update": "UPDATE ON {0} REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows",
    "rollup_delete": "DELETE ON {0} REFERENCING OLD TABLE AS old_rows",
}
TRIGGERS = {
    "turn": ("turn",),
    "compute": ("compute",),
    "settled": ("settled",),
    "rollup": tuple(MOMENTS),
    "files": ("files",),
    "linked": ("linked",),
}
TAKES_OF = {
    "save": "(bigint, timestamptz, jsonb, jsonb)",
    "seen": "(bigint)",
    "history": "(bigint)",
    "people": "(text, integer)",
    "moves": "(bigint)",
    "doers": "(bigint)",
    "act": f"({ACT_TAKES})",
    "turns": "(bigint)",
    "waiting": "()",
    "waited": "(bigint[])",
    "steps": "(bigint)",
    "pass": "(bigint, text, text)",
    "due": "(jsonb)",
    "go": "(bigint, text)",
    "run": "(bigint, bigint)",
    "rows": "(date)",
    "figures": "(jsonb)",
    "deleted": "()",
    "restore": "(bigint)",
    "import": "(text, jsonb)",
    "send": "(jsonb)",
    "result": "(bigint)",
}
STAGE = re.compile("run[0-9]+")
NOT_EDITOR = "Vai trò của bạn không được nhập hoặc sửa trường {field}."
AFTER_START = "{end} phải sau {start}."
NOT_BEFORE_START = "{end} không được trước {start}."
SENDER = "Người gửi công khai"
NOT_KEPT = "Không tìm thấy dữ liệu đã xóa này. Dữ liệu đã được khôi phục hoặc đã quá 30 ngày."

Column = Callable[[str], str]


class Program(NamedTuple):
    create: tuple[str, ...]
    late: bool = False


def rule_name(entity: str, rule: str) -> str:
    return f"{entity}_{rule}_rule"


def removal(entity: str, name: str) -> list[str]:
    kind, _, rule = name.partition(".")
    table, called = quoted(entity), quoted(rule_name(entity, rule))
    if kind == "waiting_for":
        return [f"DROP FUNCTION IF EXISTS waiting_for({table})"]
    if kind == "automated":
        return [
            f"DROP TRIGGER IF EXISTS then_automate ON {table}",
            f"DROP FUNCTION IF EXISTS {quoted(f'{entity}_automated')}()",
        ]
    if kind in ("forget", "flow", "keep"):
        return [f"DROP TRIGGER IF EXISTS {kind} ON {table}"]
    if kind == "viewers":
        return [f"DROP TRIGGER IF EXISTS {quoted(f'viewers_{rule}')} ON {table}"]
    if kind == "view":
        return [f"DROP VIEW IF EXISTS {quoted(f'{entity}{VIEW}')}"]
    if kind == "entered":
        return [
            f"DROP TRIGGER IF EXISTS started ON {table}",
            f"DROP FUNCTION IF EXISTS {quoted(f'{entity}_started')}()",
            f"DROP FUNCTION IF EXISTS {quoted(f'entered_{entity}')}(bigint, text)",
        ]
    if kind == "unique":
        return [f"DROP INDEX IF EXISTS {called}"]
    if kind == "no_overlap":
        return [f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {called}"]
    if STAGE.fullmatch(kind):
        called = quoted(f"{kind}_{entity}_{rule}")
        return [f"DROP FUNCTION IF EXISTS {called}(bigint, bigint, jsonb)"]
    if kind in TAKES_OF:
        called = quoted("_".join(filter(None, (kind, entity, rule))))
        return [f"DROP FUNCTION IF EXISTS {called}{TAKES_OF[kind]}"]
    statements = [f"DROP TRIGGER IF EXISTS {item} ON {table}" for item in TRIGGERS[kind]]
    if kind != "turn":
        statements.append(f"DROP FUNCTION IF EXISTS {quoted(f'{entity}_{kind}')}()")
    return statements


def reader(prefix: str) -> Column:
    def column(path: str) -> str:
        link, _, inner = path.partition(".")
        return f"{quoted(f'link_{link}')}.{quoted(inner)}" if inner else f"{prefix}.{quoted(link)}"

    return column


def changed(names: Iterable[str]) -> str:
    columns = list(dict.fromkeys(quoted(name.partition(".")[0]) for name in names))
    new, old = (", ".join(f"{row}.{column}" for column in columns) for row in ("NEW", "OLD"))
    return f"TG_OP = 'INSERT' OR ROW({new}) IS DISTINCT FROM ROW({old})"


def indented(text: str) -> str:
    return "".join(f"    {line}" for line in text.splitlines(keepends=True))


def routine(name: str, body: str, declared: list[str]) -> str:
    if ZONE in body:
        declared = [f"{ZONE} text := {CLOCK}", *declared]
    variables = "".join(f"    {line};\n" for line in dict.fromkeys(declared))
    return (
        f"CREATE OR REPLACE FUNCTION {quoted(name)}() RETURNS trigger\n"
        "LANGUAGE plpgsql SECURITY DEFINER\nSET search_path = ''\nAS $program$\n"
        f"#variable_conflict use_variable\nDECLARE\n{variables}BEGIN\n{indented(body)}END\n"
        "$program$"
    )


def key_of(field: EntityField | None, column: str) -> str:
    kind = field.type if field else "text"
    if kind == "date":
        return f"daterange({column}, {column}, '[]')"
    if kind == "boolean":
        return f"int8range({column}::integer, {column}::integer, '[]')"
    if kind in ("reference", "integer"):
        return f"int8range({column}, {column}, '[]')"
    hashed = f"hashtextextended({column}, 0)"
    return f"int8range({hashed}, {hashed}, '[]')"


class Programs:
    mode = MODE
    acting = ACTING

    def __init__(self, schema: str, model: Model) -> None:
        self.schema = schema
        self.model = model

    routine = staticmethod(routine)

    def table(self, entity: Entity) -> str:
        return f"{quoted(self.schema)}.{quoted(entity.name)}"

    def source(self, entity: Entity) -> str:
        return f"{quoted(self.schema)}.{quoted(entity.source)}"

    # Các cột API đọc được: cột lõi tạo sẵn, trường đã khai và họ tên của trường person
    def columns(self, entity: Entity) -> dict[str, EntityField | None]:
        own = [PARENT, POSITION] if entity.part_of is not None else []
        names = [name for name in SYSTEM_FIELDS if name not in (PARENT, POSITION)] + own
        found: dict[str, EntityField | None] = dict.fromkeys(names)
        for field in entity.fields:
            found[quoted(field.name)] = field
            if field.type == "person":
                found[name_column(field)] = field
        return found | dict.fromkeys(FLOW_COLUMNS if entity.workflow is not None else ())

    def reading(self, entity: Entity, row: str = "") -> str | None:
        parent = self.model.entities.get(entity.part_of or "")
        if parent is not None:
            allowed = self.reading(parent, "whole.")
            whole = f"whole.id = {row or f'{quoted(entity.name)}.'}{PARENT}"
            found = f"SELECT FROM {self.table(parent)} AS whole WHERE {whole}"
            return f"EXISTS ({found} AND ({allowed}))" if allowed else None
        allowed = condition(entity, "read", row)
        if entity.workflow is None:
            return allowed
        seeing = FlowPrograms(self, entity, entity.workflow).seeing(row)
        return f"{allowed} OR {seeing}" if allowed else seeing

    # View chạy bằng quyền của role sở hữu bảng nên tự mang điều kiện xem dòng. Người không được xem
    # nhận giá trị trống, kể cả khi lọc, sắp xếp hay tính số liệu theo trường đó
    def view(self, entity: Entity) -> Program | None:
        if not entity.masked:
            return None
        shown = []
        for name, field in self.columns(entity).items():
            if field is None or not field.viewers:
                shown.append(name)
                continue
            roles = " OR ".join(f"(SELECT core.has_role({quote(role)}))" for role in field.viewers)
            shown.append(f"CASE WHEN {roles} THEN {name} END AS {name}")
        name = quoted(entity.source)
        text = (
            f"CREATE VIEW {name} WITH (security_barrier = true) AS\n"
            f"SELECT {', '.join(shown)}\nFROM {self.table(entity)}\n"
            f"WHERE {self.reading(entity) or 'false'}"
        )
        user = quoted(f"{self.schema}_user")
        return Program((text, f"GRANT SELECT ON {name} TO {user}"))

    # Người không được xem thì cũng không ghi đè được, để không dò giá trị bằng cách thử
    def viewing(self, entity: Entity, field: EntityField) -> Program:
        given = [NOT_EDITOR.format(field=field.title), *field.viewers]
        text = (
            f"CREATE TRIGGER {quoted(f'viewers_{field.name}')} "
            f"BEFORE UPDATE OF {quoted(field.name)} ON {quoted(entity.name)} "
            f"FOR EACH ROW EXECUTE FUNCTION core.only_viewers({', '.join(map(quote, given))})"
        )
        return Program((text,))

    def of(self, entity: Entity) -> dict[str, Program]:
        turn = (
            f"CREATE TRIGGER turn BEFORE INSERT OR UPDATE OR DELETE ON {quoted(entity.name)} "
            "FOR EACH STATEMENT EXECUTE FUNCTION core.take_turn()"
        )
        found = {
            "view": self.view(entity),
            "turn": Program((turn,)),
            "compute": self.compute(entity),
            "settled": self.settled(entity),
            "rollup": self.rollup(entity),
            "files": self.files(entity),
            "linked": self.linked_from(entity),
            "save": self.saving(entity),
            "seen": self.seen(entity),
            "figures": self.figures(entity),
            "history": self.history(entity),
            "keep": self.keeping(entity),
            "deleted": self.deleted(entity),
            "restore": self.restore(entity),
            "import": self.importing(entity),
            "send": self.sending(entity),
            "result": self.result(entity),
        }
        if entity.workflow is not None:
            flow = FlowPrograms(self, entity, entity.workflow)
            found |= {name: Program(parts) for name, parts in flow.of().items()}
        automated = AutomationPrograms(self, entity).of()
        found |= {name: Program(parts) for name, parts in automated.items()}
        if entity.workflow is not None or entity.comments or entity.public is not None:
            forget = (
                f"CREATE TRIGGER forget AFTER DELETE ON {quoted(entity.name)} "
                "FOR EACH ROW EXECUTE FUNCTION core.forget_row()"
            )
            found["forget"] = Program((forget,))
        for field in entity.fields:
            if field.type == "person":
                found[f"people.{field.name}"] = self.people(entity, field)
            if field.viewers and not field.computed:
                found[f"viewers.{field.name}"] = self.viewing(entity, field)
        for rule in entity.rules:
            if rule.kind != "check":
                found[f"{rule.kind}.{rule.name}"] = self.guard(entity, rule)
        return {name: program for name, program in found.items() if program is not None}

    def label(self, entity: Entity, row: str) -> str:
        name = entity.label_field
        fallback = f"{quote(f'{entity.title} số ')} || {row}.id"
        if name == "id":
            return f"({fallback})"
        return f"coalesce(nullif(core.plain_line({row}.{quoted(name)}, 120), ''), {fallback})"

    def restoring(self, entity: Entity) -> str:
        kept = f"coalesce(current_setting('{RESTORING}', true), '')"
        return f"TG_OP = 'INSERT' AND strpos({kept}, {quote(f',{entity.name},')}) > 0"

    def linked(self, entity: Entity, names: Iterable[str], row: str) -> tuple[list[str], str]:
        wanted: dict[str, list[str]] = {}
        for name in names:
            link, _, inner = name.partition(".")
            if inner and inner not in wanted.setdefault(link, []):
                wanted[link].append(inner)
        declared, body = [], ""
        for link, inner_names in wanted.items():
            target = self.model.target(entity, link)
            people = [name for name in inner_names if self.names_person(target, name)]
            columns = [*inner_names, *(f"{name}{NAMED}" for name in people)]
            shown = ", ".join(f"target.{quoted(name)}" for name in columns)
            variable = quoted(f"link_{link}")
            declared.append(f"{variable} record")
            body += (
                f"SELECT {shown} INTO {variable} FROM {self.table(target)} AS target "
                f"WHERE target.id = {row}.{quoted(link)};\n"
            )
        return declared, body

    def names_person(self, entity: Entity, name: str) -> bool:
        field = entity.known(name)
        return field is not None and field.type == "person"

    def met(
        self, entity: Entity, rule: EntityRule, column: Column, part: str, unknown: bool = False
    ) -> str:
        conditions = rule.when if part == "when" else rule.check
        return all_sql(
            conditions, lambda name: self.model.subject(entity, name), column, unknown=unknown
        )

    def stop(self, entity: Entity, rule: EntityRule, broken: str, message: str = "") -> str:
        code = STOPS["check" if message else rule.kind]
        return (
            f"IF {broken} THEN\n"
            f"    RAISE EXCEPTION USING ERRCODE = '{code}', "
            f"MESSAGE = {quote(message or rule.message)}, "
            f"CONSTRAINT = {quote(rule_name(entity.name, rule.name))}, "
            f"TABLE = {quote(entity.name)}, SCHEMA = {quote(self.schema)};\n"
            "END IF;\n"
        )

    def timed(self, entity: Entity, rule: EntityRule) -> bool:
        field = entity.field(rule.start or "")
        return field is not None and self.model.kind(entity, field) == DATETIME

    def span(self, entity: Entity, rule: EntityRule, column: Column) -> str:
        kind, bounds = ("tstzrange", "[)") if self.timed(entity, rule) else ("daterange", "[]")
        made = f"{kind}({column(rule.start or '')}, {column(rule.end or '')}, '{bounds}')"
        return f"(CASE WHEN NOT {self.reversed(entity, rule, column)} THEN {made} END)"

    def keys(self, entity: Entity, rule: EntityRule, column: Column) -> list[str]:
        if rule.kind == "no_overlap":
            return [key_of(entity.known(name), column(name)) for name in rule.fields]
        texts = {field.name for field in entity.fields if field.type == "text"}
        return [f"md5({column(name)})" if name in texts else column(name) for name in rule.fields]

    def scope(self, entity: Entity, rule: EntityRule, column: Column) -> str:
        needed = [*rule.fields, *(name for name in (rule.start, rule.end) if name)]
        parts = [self.met(entity, rule, column, "when")] if rule.when else []
        return " AND ".join([*parts, *(f"{column(name)} IS NOT NULL" for name in needed)])

    def reversed(self, entity: Entity, rule: EntityRule, column: Column) -> str:
        sign = "<=" if self.timed(entity, rule) else "<"
        return f"({column(rule.end or '')} {sign} {column(rule.start or '')})"

    def twin(self, entity: Entity, rule: EntityRule, row: str) -> str:
        mine, other = reader(row), reader("other")
        same = [f"other.id <> {row}.id", self.scope(entity, rule, other)]
        pairs = zip(self.keys(entity, rule, other), self.keys(entity, rule, mine), strict=True)
        same += [f"{first} = {second}" for first, second in pairs]
        if rule.kind == "no_overlap":
            same.append(f"{self.span(entity, rule, other)} && {self.span(entity, rule, mine)}")
        return f"EXISTS (SELECT FROM {self.table(entity)} AS other WHERE {' AND '.join(same)})"

    def names(self, rule: EntityRule) -> list[str]:
        ends = [name for name in (rule.start, rule.end) if name]
        return [*names_in([*rule.when, *rule.check]), *rule.fields, *ends]

    def broken(self, entity: Entity, rule: EntityRule, row: str) -> str:
        def column(path: str) -> str:
            link, _, inner = path.partition(".")
            if not inner:
                return f"{row}.{quoted(link)}"
            target = self.table(self.model.target(entity, link))
            return (
                f"(SELECT target.{quoted(inner)} FROM {target} AS target "
                f"WHERE target.id = {row}.{quoted(link)})"
            )

        if rule.kind == "check":
            right = self.met(entity, rule, column, "check", unknown=True)
            return f"{self.met(entity, rule, column, 'when')} AND NOT ({right})"
        broken = f"{self.scope(entity, rule, column)} AND {self.twin(entity, rule, row)}"
        if rule.kind == "unique":
            return broken
        return f"({self.reversed(entity, rule, column)} OR {broken})"

    def checked(self, entity: Entity, rule: EntityRule, row: str) -> tuple[list[str], str]:
        column = reader(row)
        names = self.names(rule)
        declared, body = self.linked(entity, names, row)
        if rule.kind == "check":
            right = self.met(entity, rule, column, "check", unknown=True)
            when = f"{self.met(entity, rule, column, 'when')} AND " if rule.when else ""
            body += self.stop(entity, rule, f"{when}NOT ({right})")
        else:
            if rule.kind == "no_overlap":
                titles = {field.name: field.title for field in entity.fields}
                text = AFTER_START if self.timed(entity, rule) else NOT_BEFORE_START
                text = text.format(start=titles[rule.start or ""], end=titles[rule.end or ""])
                body += self.stop(entity, rule, self.reversed(entity, rule, column), text)
            broken = f"{self.scope(entity, rule, column)} AND {self.twin(entity, rule, row)}"
            body += self.stop(entity, rule, broken)
        return declared, f"IF {changed(names)} THEN\n{indented(body)}END IF;\n"

    def hiding(self, entity: Entity, field: EntityField) -> str:
        column = reader("NEW")
        shown = all_sql(field.show_when, lambda name: self.model.subject(entity, name), column)
        target = column(field.name)
        body = f"IF NOT ({shown}) THEN\n    {target} := NULL;\n"
        if field.required:
            text = f'null value in column "{field.name}" of relation "{entity.name}" violates'
            body += (
                f"ELSIF {target} IS NULL THEN\n"
                "    RAISE EXCEPTION USING ERRCODE = 'not_null_violation', "
                f"MESSAGE = {quote(f'{text} not-null constraint')}, "
                f"COLUMN = {quote(field.name)}, TABLE = {quote(entity.name)}, "
                f"SCHEMA = {quote(self.schema)};\n"
            )
        names = [*names_in(field.show_when), field.name]
        return f"IF {changed(names)} THEN\n{indented(body)}    END IF;\nEND IF;\n"

    def coding(self, entity: Entity, field: EntityField, returning: bool = False) -> str:
        target = f"NEW.{quoted(field.name)}"
        counter = quote(f"{entity.name}.{field.name}")
        due = "" if field.at is None else f" AND NEW.{STATE} = {quote(field.at)}"
        moment = "NEW.created_at" if field.at is None else "now()"
        old = f"{target} := CASE WHEN TG_OP = 'UPDATE' THEN OLD.{quoted(field.name)} END;\n"
        kept = "" if returning else old
        numbered = (
            f"    {target} := core.next_code({counter}, {quote(field.pattern or '')}, {moment});\n"
        )
        if field.yearly:
            return f"{kept}IF {target} IS NULL{due} THEN\n{numbered}END IF;\n"
        return (
            f"{kept}WHILE {target} IS NULL{due} LOOP\n{numbered}"
            f"    IF EXISTS (SELECT FROM {self.table(entity)} AS other "
            f"WHERE other.{quoted(field.name)} = {target}) THEN\n"
            f"        {target} := NULL;\n"
            "    END IF;\n"
            "END LOOP;\n"
        )

    def editing(self, entity: Entity, field: EntityField) -> str:
        target = quoted(field.name)
        allowed = " OR ".join(f"core.has_role({quote(role)})" for role in field.editors)
        fresh = literal(field) or "NULL"
        before = f"(CASE WHEN TG_OP = 'UPDATE' THEN OLD.{target} ELSE {fresh} END)"
        return (
            f"IF NEW.{target} IS DISTINCT FROM {before}\n"
            f"    AND coalesce(current_setting('{ACTING}', true), '') = ''\n"
            f"    AND core.uid() IS NOT NULL AND NOT ({allowed}) THEN\n"
            "    RAISE EXCEPTION USING ERRCODE = 'insufficient_privilege', "
            f"MESSAGE = {quote(NOT_EDITOR.format(field=field.title))}, "
            f"COLUMN = {quote(field.name)}, TABLE = {quote(entity.name)};\n"
            "END IF;\n"
        )

    def choosing(self, entity: Entity, field: EntityField) -> str:
        target, name = quoted(field.name), name_column(field)
        role = "NULL" if field.role is None else quote(field.role)
        rule = f"{entity.name}_{field.name}_ref"
        text = f'insert or update on table "{entity.name}" violates foreign key constraint "{rule}"'
        one_each = (
            f"    NEW.{target} := nullif(ARRAY(SELECT list.id FROM unnest(NEW.{target}) "
            "WITH ORDINALITY AS list (id, place) GROUP BY list.id ORDER BY min(list.place)), "
            "'{}');\n"
        )
        named = "people_names" if field.many else "person_name"
        return (
            f"IF {changed([field.name])} THEN\n{one_each if field.many else ''}"
            f"    NEW.{name} := core.{named}(NEW.{target}, {role});\n"
            f"    IF NEW.{target} IS NOT NULL AND NEW.{name} IS NULL THEN\n"
            "        RAISE EXCEPTION USING ERRCODE = 'foreign_key_violation', "
            f"MESSAGE = {quote(text)}, CONSTRAINT = {quote(rule)}, TABLE = {quote(entity.name)};\n"
            "    END IF;\nEND IF;\n"
        )

    def linking(self, entity: Entity, field: EntityField) -> str:
        target, kept = quoted(field.name), self.table(self.model.target(entity, field.name))
        rule = f"{entity.name}_{field.name}_ref"
        text = f'insert or update on table "{entity.name}" violates foreign key constraint "{rule}"'
        return (
            f"IF {changed([field.name])} THEN\n"
            f"    NEW.{target} := nullif(ARRAY(SELECT list.id FROM unnest(NEW.{target}) "
            "WITH ORDINALITY AS list (id, place) GROUP BY list.id ORDER BY min(list.place)), "
            "'{}');\n"
            f"    IF EXISTS (SELECT FROM unnest(NEW.{target}) AS list (id) WHERE NOT EXISTS ("
            f"SELECT FROM {kept} AS target WHERE target.id = list.id)) THEN\n"
            "        RAISE EXCEPTION USING ERRCODE = 'foreign_key_violation', "
            f"MESSAGE = {quote(text)}, CONSTRAINT = {quote(rule)}, TABLE = {quote(entity.name)};\n"
            "    END IF;\nEND IF;\n"
        )

    def linked_from(self, entity: Entity) -> Program | None:
        body = ""
        for source in self.model.entities.values():
            for field in source.fields:
                if field.type != "reference" or not field.many or field.entity != entity.name:
                    continue
                rule = f"{source.name}_{field.name}_ref"
                text = (
                    f'update or delete on table "{entity.name}" violates foreign key constraint '
                    f'"{rule}" on table "{source.name}"'
                )
                body += (
                    f"IF EXISTS (SELECT FROM {self.table(source)} AS source "
                    f"WHERE source.{quoted(field.name)} @> ARRAY[OLD.id]) THEN\n"
                    "    RAISE EXCEPTION USING ERRCODE = 'foreign_key_violation', "
                    f"MESSAGE = {quote(text)}, CONSTRAINT = {quote(rule)}, "
                    f"TABLE = {quote(source.name)};\nEND IF;\n"
                )
        if not body:
            return None
        name = f"{entity.name}_linked"
        made = (
            f"CREATE TRIGGER linked AFTER DELETE ON {quoted(entity.name)} "
            f"FOR EACH ROW EXECUTE FUNCTION {quoted(name)}()"
        )
        return Program((routine(name, f"{body}RETURN NULL;\n", []), made))

    def attaching(self, field: EntityField) -> str:
        target = quoted(field.name)
        kept = f"CASE WHEN TG_OP = 'UPDATE' THEN OLD.{target} END"
        return (
            f"IF {changed([field.name])} THEN\n"
            f"    NEW.{target} := core.attached(NEW.{target}, {kept});\nEND IF;\n"
        )

    def counting(self, entity: Entity, field: EntityField, rollup: Rollup) -> str:
        source = self.table(self.model.entities[rollup.table])
        found = f"SELECT {self.taken(entity, field)} FROM {source} AS source"
        return (
            f"IF {changed(pair.field for pair in rollup.match)} THEN\n"
            f"    NEW.{quoted(field.name)} := ({found} WHERE {self.joined(entity, rollup, 'NEW')});"
            "\nEND IF;\n"
        )

    def joined(self, entity: Entity, rollup: Rollup, goal: str) -> str:
        if rollup.match:
            pairs = [(quoted(pair.to), quoted(pair.field)) for pair in rollup.match]
            return " AND ".join(f"source.{to} = {goal}.{field}" for to, field in pairs)
        link = source_of(self.model, entity, rollup)[1]
        source = self.model.entities[rollup.table]
        return self.pointed(source, link, f"{goal}.id")

    def pointed(self, source: Entity, link: str, goal: str) -> str:
        field = source.field(link)
        if field is not None and field.many:
            return f"source.{quoted(link)} @> ARRAY[{goal}]"
        return f"source.{quoted(link)} = {goal}"

    def formula(self, entity: Entity, field: EntityField) -> str:
        return formula_sql(self.model.formula(entity, field), reader("NEW"), field.scale)

    def computing(
        self, entity: Entity, field: EntityField, returning: bool = False
    ) -> tuple[list[str], str]:
        target = quoted(field.name)
        names = self.model.formula(entity, field).names
        declared, links = self.linked(entity, names, "NEW")
        body = f"NEW.{target} := {self.formula(entity, field)};\n"
        if not links:
            return [], body
        asked = f"strpos({MODE}, {quote(f',{entity.name}.{field.name},')}) > 0"
        if returning:
            return declared, f"IF {asked} THEN\n{indented(links + body)}END IF;\n"
        kept = f"ELSE\n    NEW.{target} := OLD.{target};\nEND IF;\n"
        return declared, f"IF {changed(names)} OR {asked} THEN\n{indented(links + body)}{kept}"

    # Dòng được khôi phục giữ mã và các giá trị đã lấy từ dòng liên kết, không chạy lại quy tắc
    def returning(self, entity: Entity) -> str:
        body = ""
        for field in entity.fields:
            if field.type == "code":
                body += self.coding(entity, field, returning=True)
            elif field.type == "reference" and field.many:
                body += self.linking(entity, field)
        for field in self.model.order(entity):
            body += self.computing(entity, field, returning=True)[1]
        return f"IF {self.restoring(entity)} THEN\n{indented(body)}    RETURN NEW;\nEND IF;\n"

    def compute(self, entity: Entity) -> Program | None:
        rules = [rule for rule in entity.rules if not self.model.settled(entity, rule)]
        declared, body, checks = [], "", ""
        if entity.workflow is not None:
            body += FlowPrograms(self, entity, entity.workflow).timing()
        for field in entity.fields:
            if field.type == "code":
                body += self.coding(entity, field)
        guarded = "".join(self.editing(entity, field) for field in entity.fields if field.editors)
        guarded += "".join(self.hiding(entity, field) for field in entity.fields if field.show_when)
        if guarded:
            body += f"IF {MODE} = '' THEN\n{indented(guarded)}END IF;\n"
        for field in entity.fields:
            if field.type == "person":
                body += self.choosing(entity, field)
            elif field.type == "reference" and field.many:
                body += self.linking(entity, field)
            elif field.type == "file":
                body += self.attaching(field)
            elif field.rollup is not None and field.rollup.match:
                body += self.counting(entity, field, field.rollup)
        for field in self.model.order(entity):
            variables, text = self.computing(entity, field)
            declared += variables
            body += text
        for rule in rules:
            variables, text = self.checked(entity, rule, "NEW")
            declared += variables
            checks += text
        if checks:
            body += f"IF {MODE} = '' THEN\n{indented(checks)}END IF;\n"
        if not body:
            return None
        body = f"{self.returning(entity)}{body}"
        name = f"{entity.name}_compute"
        made = (
            f"CREATE TRIGGER compute BEFORE INSERT OR UPDATE ON {quoted(entity.name)} "
            f"FOR EACH ROW EXECUTE FUNCTION {quoted(name)}()"
        )
        return Program((routine(name, f"{body}RETURN NEW;\n", declared), made))

    def settled(self, entity: Entity) -> Program | None:
        rules = [rule for rule in entity.rules if self.model.settled(entity, rule)]
        if not rules:
            return None
        body = (
            f"IF {MODE} <> '' OR {self.restoring(entity)} THEN\n    RETURN NULL;\nEND IF;\n"
            f"SELECT * INTO item FROM {self.table(entity)} AS target WHERE target.id = NEW.id;\n"
            "IF NOT FOUND THEN\n    RETURN NULL;\nEND IF;\n"
        )
        declared = [f"item {self.table(entity)}"]
        for rule in rules:
            variables, text = self.checked(entity, rule, "item")
            declared += variables
            body += text
        name = f"{entity.name}_settled"
        made = (
            f"CREATE CONSTRAINT TRIGGER settled AFTER INSERT OR UPDATE ON {quoted(entity.name)} "
            f"DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {quoted(name)}()"
        )
        return Program((routine(name, f"{body}RETURN NULL;\n", declared), made))

    def taken(self, entity: Entity, field: EntityField) -> str:
        rollup = field.rollup
        if rollup is None:
            raise ValueError(field.name)
        source, column = self.model.entities[rollup.table], reader("source")
        value = TAKES[rollup.take].format(column(rollup.field) if rollup.field else "")
        if rollup.where:
            where = all_sql(rollup.where, lambda name: self.model.subject(source, name), column)
            value += f" FILTER (WHERE {where})"
        if field.scale is not None and self.model.kind(entity, field) == NUMBER:
            value = f"round({value}, {field.scale})"
        return f"coalesce({value}, 0)" if rollup.take == "sum" else value

    def places(self, source: Entity) -> dict[tuple[str, tuple[str, ...]], list[EntityField]]:
        found: dict[tuple[str, tuple[str, ...]], list[EntityField]] = {}
        if source.part_of is not None:
            found[source.part_of, (PARENT,)] = []
        for target in self.model.entities.values():
            for field in target.fields:
                rollup = field.rollup
                if rollup is not None and rollup.table == source.name:
                    pairs = tuple(name for pair in rollup.match for name in (pair.to, pair.field))
                    link = (source_of(self.model, target, rollup)[1],)
                    found.setdefault((target.name, pairs or link), []).append(field)
        return found

    def touched(self, source: Entity, keys: tuple[str, ...]) -> tuple[str, str, str]:
        if len(keys) == 1:
            column, field = f"row.{quoted(keys[0])}", source.field(keys[0])
            column = f"unnest({column})" if field is not None and field.many else column
            return "wanted", f"ARRAY(SELECT {column} FROM {{0}} AS row)", "'{}'"
        columns = ", ".join(f"row.{quoted(name)}" for name in keys[::2])
        found = f"SELECT jsonb_agg(DISTINCT jsonb_build_array({columns})) FROM {{0}} AS row"
        return "matched", f"coalesce(({found}), '[]')", "'[]'"

    def rollup(self, source: Entity) -> Program | None:
        places = self.places(source)
        if not places:
            return None
        body = ""
        for (name, keys), fields in places.items():
            target = self.model.entities[name]
            values = {quoted(field.name): self.taken(target, field) for field in fields}
            wanted = {item: f"fresh.{item}" for item in values}
            if keys == (PARENT,):
                wanted["updated_at"] = "now()"
            new = f"ROW({', '.join(wanted.values())})"
            old = f"ROW({', '.join(f'target.{item}' for item in wanted)})"
            taken = "".join(f", {value} AS {item}" for item, value in values.items())
            variable, read, nothing = self.touched(source, keys)
            if len(keys) == 1:
                goals = "(SELECT DISTINCT unnest(wanted) AS id) AS goal"
                joined, limits = self.pointed(source, keys[0], "goal.id"), ""
            else:
                goals = f"{self.table(target)} AS goal"
                pairs = list(zip(keys[::2], keys[1::2], strict=True))
                joined = " AND ".join(
                    f"source.{quoted(to)} = goal.{quoted(own)}" for to, own in pairs
                )
                columns = ", ".join(f"goal.{quoted(own)}" for _, own in pairs)
                limits = (
                    f"    WHERE jsonb_build_array({columns}) IN "
                    "(SELECT value FROM jsonb_array_elements(matched))\n"
                )
            body += (
                f"{variable} := {nothing};\n"
                f"IF TG_OP <> 'INSERT' THEN\n    {variable} := {read.format('old_rows')};\n"
                "END IF;\n"
                f"IF TG_OP <> 'DELETE' THEN\n"
                f"    {variable} := {variable} || {read.format('new_rows')};\nEND IF;\n"
                f"UPDATE {self.table(target)} AS target SET ({', '.join(wanted)}) = {new}\n"
                f"FROM (\n    SELECT goal.id{taken}\n    FROM {goals}\n"
                f"    LEFT JOIN {self.table(source)} AS source ON {joined}\n{limits}"
                "    GROUP BY goal.id\n) AS fresh\n"
                f"WHERE target.id = fresh.id AND {old} IS DISTINCT FROM {new};\n"
            )
        name = f"{source.name}_rollup"
        made = [
            f"CREATE TRIGGER {called} AFTER {moment.format(quoted(source.name))} "
            f"FOR EACH STATEMENT EXECUTE FUNCTION {quoted(name)}()"
            for called, moment in MOMENTS.items()
        ]
        variables = ["wanted bigint[]", "matched jsonb"]
        return Program((routine(name, f"{body}RETURN NULL;\n", variables), *made))

    def files(self, entity: Entity) -> Program | None:
        names = [field.name for field in entity.fields if field.type == "file"]
        if not names:
            return None
        body = "".join(
            f"PERFORM core.link_files({quote(entity.name)}, coalesce(NEW.id, OLD.id), "
            f"{quote(name)}, NEW.{quoted(name)});\n"
            for name in names
        )
        name = f"{entity.name}_files"
        made = (
            f"CREATE TRIGGER files AFTER INSERT OR UPDATE OR DELETE ON {quoted(entity.name)} "
            f"FOR EACH ROW EXECUTE FUNCTION {quoted(name)}()"
        )
        return Program((routine(name, f"{body}RETURN NULL;\n", []), made))

    def asked(self, kind: str, called: str, takes: str, returns: str, query: str) -> Program:
        name = quoted(f"{kind}_{called}")
        text = (
            f"CREATE FUNCTION {name}({takes}) RETURNS {returns}\nLANGUAGE sql STABLE\n"
            f"SET search_path = ''\nAS $program$\n    {query.format(name)};\n$program$"
        )
        if kind == "seen":
            return Program((text,))
        user = quoted(f"{self.schema}_user")
        return Program((text, f"GRANT EXECUTE ON FUNCTION {name}{TAKES_OF[kind]} TO {user}"))

    def seen(self, entity: Entity) -> Program:
        row = f"SELECT FROM {self.table(entity)} AS target WHERE target.id = {{0}}.item"
        query = f"SELECT EXISTS ({row})"
        return self.asked("seen", entity.name, "item bigint", "boolean", query)

    def figures(self, entity: Entity) -> Program:
        query = f"SELECT core.figures({quote(self.source(entity))}, {{0}}.ask)"
        return self.asked("figures", entity.name, "ask jsonb", "jsonb", query)

    def history(self, entity: Entity) -> Program | None:
        if entity.part_of is not None:
            return None
        groups: dict[tuple[str, ...], list[str]] = {(): []}
        for field in entity.fields:
            name = quote(f"{field.name}{NAMED}" if field.type == "person" else field.name)
            groups.setdefault(tuple(field.viewers), []).append(name)
        names = f"ARRAY[{', '.join(groups.pop(()))}]::text[]"
        for viewers, hidden in groups.items():
            roles = " OR ".join(f"core.has_role({quote(role)})" for role in viewers)
            names += f" || CASE WHEN {roles} THEN ARRAY[{', '.join(hidden)}] END"
        query = f"SELECT * FROM core.row_history({quote(entity.name)}, {{0}}.item, {names})"
        columns = "TABLE (at timestamptz, actor text, operation text, changes jsonb)"
        return self.asked("history", entity.name, "item bigint", columns, query)

    def keeping(self, entity: Entity) -> Program | None:
        if self.deleted(entity) is None:
            return None
        parts = ", ".join(quote(part.name) for part in self.model.parts(entity))
        text = (
            f"CREATE TRIGGER keep BEFORE DELETE ON {quoted(entity.name)} "
            f"FOR EACH ROW EXECUTE FUNCTION core.keep_row({parts})"
        )
        return Program((text,))

    def deleted(self, entity: Entity) -> Program | None:
        allowed = condition(entity, "delete", "row.")
        if entity.part_of is not None or allowed is None:
            return None
        query = (
            f"SELECT kept.row_id, {self.label(entity, 'row')}, row.owner_name, kept.deleted_at, "
            f"kept.deleted_by_name\n    FROM core.deleted_of({quote(entity.name)}) AS kept\n"
            f"    CROSS JOIN LATERAL jsonb_populate_record(NULL::{self.table(entity)}, "
            f"core.fitted(kept.content, {quote(self.table(entity))})) AS row\n"
            f"    WHERE {allowed}\n"
            "    ORDER BY kept.deleted_at DESC, kept.row_id DESC"
        )
        columns = (
            "TABLE (item bigint, title text, owner_name text, deleted_at timestamptz, "
            "deleted_name text)"
        )
        return self.asked("deleted", entity.name, "", columns, query)

    def moved_values(self, entity: Entity) -> dict[str, dict[str, str]]:
        found = {
            field.name: {old: choice.value for choice in field.choices for old in choice.replaces}
            for field in entity.fields
            if field.choices
        }
        states = entity.workflow.states if entity.workflow else []
        found[STATE] = {old: state.name for state in states for old in state.replaces}
        return {name: moved for name, moved in found.items() if moved}

    def recounted(self, entity: Entity, where: str) -> str:
        values = [
            f"{quoted(field.name)} = (SELECT {self.taken(entity, field)} "
            f"FROM {self.table(self.model.entities[field.rollup.table])} AS source "
            f"WHERE {self.joined(entity, field.rollup, 'target')})"
            for field in entity.fields
            if field.rollup is not None and field.rollup.match
        ]
        if not values:
            return ""
        return f"UPDATE {self.table(entity)} AS target SET {', '.join(values)} WHERE {where};\n"

    def restore(self, entity: Entity) -> Program | None:
        if self.deleted(entity) is None:
            return None
        whole = [entity, *self.model.parts(entity)]
        moved = {item.name: self.moved_values(item) for item in whole}
        computed = {
            item.name: [field.name for field in item.fields if field.type == "formula"]
            for item in whole
        }
        given = ", ".join(quote(json.dumps(item)) for item in (moved, computed))
        name = quoted(f"restore_{entity.name}")
        key, listed = quote(entity.name), quoted(f"deleted_{entity.name}")
        flag = quote(f",{','.join(item.name for item in whole)},")
        counted = self.recounted(entity, "target.id = item")
        counted += "".join(self.recounted(part, "target.parent = item") for part in whole[1:])
        body = (
            "PERFORM core.wait_turn();\n"
            f"IF NOT EXISTS (SELECT FROM {quoted(self.schema)}.{listed}() AS found "
            "WHERE found.item = item) THEN\n"
            f"    RAISE EXCEPTION '%', {quote(NOT_KEPT)} USING ERRCODE = 'PT404';\nEND IF;\n"
            f"SET LOCAL {RESTORING} = {flag};\n"
            f"PERFORM core.put_back({key}, item, {given});\n{counted}"
            "SET CONSTRAINTS ALL IMMEDIATE;\n"
            f"SET LOCAL {RESTORING} = '';\n"
            f"PERFORM core.drop_kept({key}, item);\nRETURN item;\n"
        )
        text = (
            f"CREATE FUNCTION {name}(item bigint) RETURNS bigint\n"
            "LANGUAGE plpgsql SECURITY DEFINER\nSET search_path = ''\nAS $program$\n"
            f"#variable_conflict use_variable\nBEGIN\n{indented(body)}END\n$program$"
        )
        user = quoted(f"{self.schema}_user")
        return Program((text, f"GRANT EXECUTE ON FUNCTION {name}(bigint) TO {user}"))

    def people(self, entity: Entity, field: EntityField) -> Program:
        role = "NULL" if field.role is None else quote(field.role)
        query = f"SELECT * FROM core.app_people({{0}}.q, {role}, {{0}}.most)"
        columns = "TABLE (id text, full_name text, unit text)"
        takes = "q text, most integer DEFAULT 20"
        return self.asked("people", f"{entity.name}_{field.name}", takes, columns, query)

    def saving(self, entity: Entity) -> Program | None:
        parts = ", ".join(quote(part.name) for part in self.model.parts(entity))
        if not parts:
            return None
        name = quoted(f"save_{entity.name}")
        text = (
            f"CREATE FUNCTION {name}(id bigint, seen timestamptz, data jsonb, lines jsonb) "
            "RETURNS bigint\nLANGUAGE sql\nSET search_path = ''\nAS $program$\n"
            f"    SELECT core.save_row({quote(self.table(entity))}, ARRAY[{parts}], "
            f"id, seen, data, lines{self.masked_parts(entity)});\n$program$"
        )
        user = quoted(f"{self.schema}_user")
        return Program((text, f"GRANT EXECUTE ON FUNCTION {name}{TAKES_OF['save']} TO {user}"))

    def masked_parts(self, entity: Entity) -> str:
        parts = self.model.parts(entity)
        sources = ", ".join(quote(part.source) for part in parts)
        return f", ARRAY[{sources}]" if any(part.masked for part in parts) else ""

    def importing(self, entity: Entity) -> Program | None:
        if entity.part_of is not None:
            return None
        parts = ", ".join(quote(part.name) for part in self.model.parts(entity))
        sources = ", ".join(quote(part.source) for part in self.model.parts(entity))
        keys = ", ".join(quote(field.name) for field in entity.fields if field.single)
        name = quoted(f"import_{entity.name}")
        text = (
            f"CREATE FUNCTION {name}(key text, items jsonb) RETURNS jsonb\nLANGUAGE sql\n"
            "SET search_path = ''\nAS $program$\n"
            f"    SELECT core.import_rows({quote(self.table(entity))}, "
            f"{quote(self.source(entity))}, ARRAY[{parts}]::text[], ARRAY[{sources}]::text[], "
            f"ARRAY[{keys}]::text[], key, items);\n$program$"
        )
        user = quoted(f"{self.schema}_user")
        return Program((text, f"GRANT EXECUTE ON FUNCTION {name}{TAKES_OF['import']} TO {user}"))

    # Hai hàm của biểu mẫu công khai chỉ service core gọi được. Lần gửi chỉ điền các cột đã khai
    def sending(self, entity: Entity) -> Program | None:
        if entity.public is None:
            return None
        fields = [entity.field(name) for name in entity.public.fields]
        values = {}
        for field in filter(None, fields):
            column, default = quoted(field.name), literal(field)
            told = f"CASE WHEN data ? {quote(field.name)} THEN given.{column} ELSE {default} END"
            values[column] = told if default else f"given.{column}"
        table, given = self.table(entity), ", ".join(values.values())
        text = (
            f"CREATE FUNCTION {quoted(f'send_{entity.name}')}(data jsonb) RETURNS bigint\n"
            "LANGUAGE sql SECURITY DEFINER\nSET search_path = ''\nAS $program$\n"
            f"    INSERT INTO {table} AS row ({', '.join(values)}, owner_name)\n"
            f"    SELECT {given}, {quote(SENDER)}\n"
            f"    FROM pg_catalog.jsonb_populate_record(NULL::{table}, data) AS given\n"
            "    RETURNING row.id;\n$program$"
        )
        return Program((text,))

    def result(self, entity: Entity) -> Program | None:
        if entity.public is None or not entity.public.results:
            return None
        shown = ", ".join(
            f"{quote(name)}, row.{quoted(name)}"
            for name in dict.fromkeys([*entity.public.results, "created_at"])
        )
        text = (
            f"CREATE FUNCTION {quoted(f'result_{entity.name}')}(item bigint) RETURNS jsonb\n"
            "LANGUAGE sql STABLE SECURITY DEFINER\nSET search_path = ''\nAS $program$\n"
            f"    SELECT pg_catalog.jsonb_build_object({shown})\n"
            f"    FROM {self.table(entity)} AS row WHERE row.id = item;\n$program$"
        )
        return Program((text,))

    def guard(self, entity: Entity, rule: EntityRule) -> Program:
        table, name = quoted(entity.name), quoted(rule_name(entity.name, rule.name))
        keys, scope = self.keys(entity, rule, quoted), self.scope(entity, rule, quoted)
        if rule.kind == "unique":
            text = f"CREATE UNIQUE INDEX {name} ON {table} ({', '.join(keys)}) WHERE {scope}"
            return Program((text,), late=True)
        parts = [f"{key} WITH =" for key in keys]
        parts.append(f"{self.span(entity, rule, quoted)} WITH &&")
        text = (
            f"ALTER TABLE {table} ADD CONSTRAINT {name} "
            f"EXCLUDE USING gist ({', '.join(parts)}) WHERE ({scope})"
        )
        return Program((text,), late=True)

    def refreshed(self, entity: Entity, fields: list[EntityField]) -> str:
        values = [
            f"{quoted(field.name)} = (SELECT {self.taken(entity, field)} "
            f"FROM {quoted(field.rollup.table)} AS source "
            f"WHERE {self.joined(entity, field.rollup, 'target')})"
            for field in fields
            if field.rollup is not None
        ]
        return f"UPDATE {quoted(entity.name)} AS target SET {', '.join(values)}"
